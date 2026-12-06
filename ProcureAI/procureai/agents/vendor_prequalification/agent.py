"""Vendor Prequalification Agent – evidence-backed scorecards; missing ≠ failed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from procureai.agents.base import BaseAgent
from procureai.config import get_settings
from procureai.schemas.common import EvidenceReference, HumanReviewRequest, SourceType
from procureai.schemas.prequalification import (
    QualificationCriterionResult,
    QualificationStatus,
    VendorDocumentEvidence,
    VendorPrequalInput,
    VendorPrequalOutput,
    VendorScorecard,
)


class VendorPrequalificationAgent(BaseAgent[VendorPrequalInput, VendorPrequalOutput]):
    name = "VendorPrequalificationAgent"
    version = "0.1.0"

    WEIGHTS = {
        "company_registration": 20,
        "relevant_product_category": 20,
        "required_certifications": 20,
        "safety_credentials": 15,
        "financial_capacity": 10,
        "prior_project_experience": 15,
    }

    def run_logic(
        self, payload: VendorPrequalInput
    ) -> tuple[VendorPrequalOutput, list[EvidenceReference], list[str], list[HumanReviewRequest], float]:
        evidence: list[EvidenceReference] = []
        missing: list[str] = []
        reviews: list[HumanReviewRequest] = []
        scorecards: list[VendorScorecard] = []

        local_docs = self._load_qualification_docs()
        self.log_tool("evaluate_vendors", {"count": len(payload.vendors)})

        for vendor in payload.vendors:
            docs_raw = payload.vendor_documents.get(vendor.vendor_id) or local_docs.get(
                vendor.vendor_id, []
            )
            docs = [self._parse_doc(d) for d in docs_raw]
            criteria: list[QualificationCriterionResult] = []
            risk_flags: list[str] = []
            missing_evidence: list[str] = []
            score = 0.0
            hard_fail = False

            for criterion in payload.project_criteria:
                result = self._eval_criterion(criterion, vendor, docs, payload)
                criteria.append(result)
                evidence.extend(result.evidence)
                if result.status == QualificationStatus.FAILED_REQUIREMENT and result.required:
                    hard_fail = True
                    risk_flags.append(f"Failed: {criterion}")
                if result.status == QualificationStatus.MISSING_INFORMATION:
                    missing_evidence.append(criterion)
                    missing.append(f"{vendor.company_name}: missing evidence for {criterion}")
                if result.status == QualificationStatus.NEEDS_HUMAN_REVIEW:
                    reviews.append(
                        HumanReviewRequest(
                            reason=f"{vendor.company_name}: {result.explanation}",
                            fields=[criterion],
                            severity="medium",
                        )
                    )
                score += result.score_contribution

            # Cap score at 100; missing financial does NOT auto-fail
            score = min(100.0, max(0.0, score))

            if hard_fail:
                overall = QualificationStatus.FAILED_REQUIREMENT
                eligible = False
            elif missing_evidence:
                overall = QualificationStatus.MISSING_INFORMATION
                # Eligible only if no hard fails and critical registration present
                reg_ok = any(
                    c.criterion == "company_registration"
                    and c.status == QualificationStatus.VERIFIED
                    for c in criteria
                )
                eligible = reg_ok and "company_registration" not in missing_evidence
                if not eligible:
                    reviews.append(
                        HumanReviewRequest(
                            reason=f"{vendor.company_name} has missing qualification evidence",
                            fields=missing_evidence,
                            severity="high",
                            suggested_action="Request documents before RFQ invitation",
                        )
                    )
            else:
                overall = QualificationStatus.VERIFIED
                eligible = score >= 60

            if score < 60 and not hard_fail:
                overall = QualificationStatus.NEEDS_HUMAN_REVIEW
                eligible = False

            scorecards.append(
                VendorScorecard(
                    vendor_id=vendor.vendor_id,
                    vendor_name=vendor.company_name,
                    overall_status=overall,
                    score=round(score, 1),
                    eligible_to_bid=eligible,
                    criteria=criteria,
                    documents=docs,
                    risk_flags=risk_flags,
                    missing_evidence=missing_evidence,
                )
            )

        eligible_ids = [s.vendor_id for s in scorecards if s.eligible_to_bid]
        verified_ratio = (
            sum(1 for s in scorecards for c in s.criteria if c.status == QualificationStatus.VERIFIED)
            / max(1, sum(len(s.criteria) for s in scorecards))
        )
        conf = 0.5 + 0.5 * verified_ratio

        summary = (
            f"{len(eligible_ids)}/{len(scorecards)} vendors eligible to bid based on evidenced criteria. "
            "Missing financial evidence is flagged, not treated as proven insolvency."
        )
        output = VendorPrequalOutput(
            scorecards=scorecards,
            eligible_vendor_ids=eligible_ids,
            summary=summary,
        )
        return output, evidence, sorted(set(missing)), reviews, conf

    def _load_qualification_docs(self) -> dict[str, list[dict[str, Any]]]:
        path = get_settings().sample_data_dir / "vendors" / "qualifications.json"
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def _parse_doc(self, d: dict[str, Any]) -> VendorDocumentEvidence:
        status_raw = d.get("status", "NOT_VERIFIED")
        try:
            status = QualificationStatus(status_raw)
        except ValueError:
            status = QualificationStatus.NOT_VERIFIED
        ev = None
        if d.get("source_file") or d.get("excerpt"):
            ev = EvidenceReference(
                source_type=SourceType.DOCUMENT,
                file_name=d.get("source_file"),
                page=d.get("page"),
                excerpt=d.get("excerpt"),
                record_id=d.get("doc_id"),
            )
        return VendorDocumentEvidence(
            doc_type=d.get("doc_type", "other"),
            title=d.get("title", "Untitled"),
            issuer=d.get("issuer"),
            valid_until=d.get("valid_until"),
            status=status,
            evidence=ev,
            notes=d.get("notes"),
        )

    def _eval_criterion(
        self,
        criterion: str,
        vendor,
        docs: list[VendorDocumentEvidence],
        payload: VendorPrequalInput,
    ) -> QualificationCriterionResult:
        weight = float(self.WEIGHTS.get(criterion, 10))
        ev: list[EvidenceReference] = []

        def verified_docs(*types: str) -> list[VendorDocumentEvidence]:
            found = [
                d
                for d in docs
                if d.doc_type in types and d.status == QualificationStatus.VERIFIED
            ]
            for d in found:
                if d.evidence:
                    ev.append(d.evidence)
            return found

        if criterion == "company_registration":
            found = verified_docs("registration")
            if found:
                return QualificationCriterionResult(
                    criterion=criterion,
                    status=QualificationStatus.VERIFIED,
                    score_contribution=weight,
                    explanation=f"Registration evidenced: {found[0].title}",
                    evidence=ev,
                )
            # Vendor profile alone is NOT verification
            return QualificationCriterionResult(
                criterion=criterion,
                status=QualificationStatus.MISSING_INFORMATION,
                score_contribution=0,
                explanation="No verified registration document on file",
                evidence=ev,
            )

        if criterion == "relevant_product_category":
            req_cat = (payload.requirement.product_category or payload.requirement.product or "").lower()
            cats = [c.lower() for c in vendor.categories]
            ok = any(req_cat in c or c in req_cat for c in cats) if req_cat else bool(cats)
            if vendor.sources:
                ev.extend(vendor.sources)
            if ok:
                return QualificationCriterionResult(
                    criterion=criterion,
                    status=QualificationStatus.VERIFIED,
                    score_contribution=weight,
                    explanation=f"Category match against catalog: {vendor.categories}",
                    evidence=ev,
                )
            return QualificationCriterionResult(
                criterion=criterion,
                status=QualificationStatus.FAILED_REQUIREMENT,
                score_contribution=0,
                explanation=f"Vendor categories {vendor.categories} do not match {req_cat}",
                evidence=ev,
            )

        if criterion == "required_certifications":
            required = payload.requirement.required_certifications
            if not required:
                return QualificationCriterionResult(
                    criterion=criterion,
                    required=False,
                    status=QualificationStatus.NOT_VERIFIED,
                    score_contribution=weight * 0.5,
                    explanation="No project certifications required",
                    evidence=ev,
                )
            cert_docs = verified_docs("certification")
            vendor_certs = {c.lower() for c in vendor.certifications}
            for d in cert_docs:
                vendor_certs.add(d.title.lower())
            missing_certs = [c for c in required if c.lower() not in vendor_certs and not any(c.lower() in vc for vc in vendor_certs)]
            if not missing_certs:
                return QualificationCriterionResult(
                    criterion=criterion,
                    status=QualificationStatus.VERIFIED,
                    score_contribution=weight,
                    explanation="All required certifications evidenced",
                    evidence=ev,
                )
            if cert_docs or vendor_certs:
                return QualificationCriterionResult(
                    criterion=criterion,
                    status=QualificationStatus.MISSING_INFORMATION,
                    score_contribution=weight * 0.3,
                    explanation=f"Missing certifications: {missing_certs}",
                    evidence=ev,
                )
            return QualificationCriterionResult(
                criterion=criterion,
                status=QualificationStatus.MISSING_INFORMATION,
                score_contribution=0,
                explanation="No certification evidence available",
                evidence=ev,
            )

        if criterion == "safety_credentials":
            found = verified_docs("safety")
            if found:
                return QualificationCriterionResult(
                    criterion=criterion,
                    status=QualificationStatus.VERIFIED,
                    score_contribution=weight,
                    explanation=f"Safety credential: {found[0].title}",
                    evidence=ev,
                )
            return QualificationCriterionResult(
                criterion=criterion,
                status=QualificationStatus.MISSING_INFORMATION,
                score_contribution=0,
                explanation="No verified safety credentials on file (not treated as a safety incident)",
                evidence=ev,
            )

        if criterion == "financial_capacity":
            found = verified_docs("financial")
            if found:
                return QualificationCriterionResult(
                    criterion=criterion,
                    status=QualificationStatus.VERIFIED,
                    score_contribution=weight,
                    explanation=f"Financial evidence: {found[0].title}",
                    evidence=ev,
                )
            return QualificationCriterionResult(
                criterion=criterion,
                status=QualificationStatus.MISSING_INFORMATION,
                score_contribution=0,
                explanation="Financial documents missing — does NOT imply financial unreliability",
                evidence=ev,
            )

        if criterion == "prior_project_experience":
            found = verified_docs("experience")
            if found:
                return QualificationCriterionResult(
                    criterion=criterion,
                    status=QualificationStatus.VERIFIED,
                    score_contribution=weight,
                    explanation=f"Experience record: {found[0].title}",
                    evidence=ev,
                )
            return QualificationCriterionResult(
                criterion=criterion,
                status=QualificationStatus.MISSING_INFORMATION,
                score_contribution=0,
                explanation="No prior project evidence on file",
                evidence=ev,
            )

        return QualificationCriterionResult(
            criterion=criterion,
            status=QualificationStatus.NEEDS_HUMAN_REVIEW,
            score_contribution=0,
            explanation=f"No automated rule for criterion {criterion}",
            evidence=ev,
        )
