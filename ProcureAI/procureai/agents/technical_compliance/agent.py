"""Spec & Submittal Compliance Agent – parameter rules + evidence, never invent values."""

from __future__ import annotations

from typing import Any, Optional

from procureai.agents.base import BaseAgent
from procureai.schemas.common import EvidenceReference, HumanReviewRequest
from procureai.schemas.compliance import (
    ComplianceParameterResult,
    ComplianceStatus,
    SpecComplianceInput,
    SpecComplianceOutput,
    VendorComplianceReport,
)


def _norm_unit(unit: Optional[str]) -> Optional[str]:
    if unit is None:
        return None
    u = unit.strip().lower().replace(" ", "")
    aliases = {
        "amp": "a",
        "amps": "a",
        "ampere": "a",
        "amperes": "a",
        "volt": "v",
        "volts": "v",
        "ka": "ka",
        "kiloamp": "ka",
        "kiloamps": "ka",
        "kw": "kw",
        "hz": "hz",
        "mm": "mm",
        "°c": "c",
        "degc": "c",
        "celsius": "c",
    }
    return aliases.get(u, u)


def _to_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "")
    try:
        return float(text)
    except ValueError:
        # extract leading number
        import re

        m = re.search(r"[-+]?\d*\.?\d+", text)
        return float(m.group(0)) if m else None


def _units_compatible(a: Optional[str], b: Optional[str]) -> bool:
    na, nb = _norm_unit(a), _norm_unit(b)
    if na is None or nb is None:
        return True
    return na == nb


class SpecComplianceAgent(BaseAgent[SpecComplianceInput, SpecComplianceOutput]):
    name = "SpecComplianceAgent"
    version = "0.1.0"

    def run_logic(
        self, payload: SpecComplianceInput
    ) -> tuple[SpecComplianceOutput, list[EvidenceReference], list[str], list[HumanReviewRequest], float]:
        evidence: list[EvidenceReference] = []
        missing: list[str] = []
        reviews: list[HumanReviewRequest] = []
        reports: list[VendorComplianceReport] = []

        specs = payload.requirement.specifications
        self.log_tool("compare_submittals", {"vendors": len(payload.submittals), "params": len(specs)})

        for sub in payload.submittals:
            param_results: list[ComplianceParameterResult] = []
            mandatory_failures: list[str] = []
            missing_params: list[str] = []

            for key, spec in specs.items():
                offered = sub.offered_parameters.get(key) or sub.offered_parameters.get(spec.name)
                req_val = spec.value.value
                req_unit = spec.value.unit
                rule = spec.comparison_rule

                if offered is None or offered.value is None:
                    status = ComplianceStatus.MISSING
                    explanation = f"Parameter '{spec.name}' not found in vendor submittal"
                    missing_params.append(spec.name)
                    missing.append(f"{sub.vendor_name}: missing {spec.name}")
                    off_val = None
                    off_unit = None
                    ev_list = []
                else:
                    off_val = offered.value
                    off_unit = offered.unit
                    ev_list = [offered.evidence] if offered.evidence else []
                    evidence.extend([e for e in ev_list if e])
                    status, explanation = self._compare(
                        req_val, req_unit, off_val, off_unit, rule, spec.tolerance
                    )

                if status == ComplianceStatus.NEEDS_HUMAN_REVIEW:
                    reviews.append(
                        HumanReviewRequest(
                            reason=f"{sub.vendor_name}: {explanation}",
                            fields=[spec.name],
                            severity="high",
                            suggested_action="Engineer review required",
                        )
                    )

                if status == ComplianceStatus.DEVIATION and spec.mandatory:
                    mandatory_failures.append(spec.name)

                if spec.value.evidence:
                    evidence.append(spec.value.evidence)
                    ev_list = list(ev_list) + [spec.value.evidence]

                param_results.append(
                    ComplianceParameterResult(
                        parameter=spec.name,
                        required_value=req_val,
                        required_unit=req_unit,
                        offered_value=off_val,
                        offered_unit=off_unit,
                        comparison_rule=rule,
                        status=status,
                        explanation=explanation,
                        mandatory=spec.mandatory,
                        evidence=[e for e in ev_list if e],
                    )
                )

            # Certification checks
            for cert in payload.requirement.required_certifications:
                has = any(cert.lower() in c.lower() for c in sub.certifications)
                status = ComplianceStatus.COMPLIANT if has else ComplianceStatus.MISSING
                if not has:
                    missing_params.append(f"certification:{cert}")
                    missing.append(f"{sub.vendor_name}: missing certification {cert}")
                    if True:  # certifications treated as mandatory when listed
                        mandatory_failures.append(f"certification:{cert}")
                param_results.append(
                    ComplianceParameterResult(
                        parameter=f"certification:{cert}",
                        required_value=cert,
                        offered_value=cert if has else None,
                        comparison_rule="cert",
                        status=status,
                        explanation="Certification present" if has else "Certification not evidenced",
                        mandatory=True,
                        evidence=list(sub.evidence),
                    )
                )

            if mandatory_failures:
                overall = ComplianceStatus.DEVIATION
                eligible = False
            elif missing_params:
                overall = ComplianceStatus.MISSING
                eligible = False
            elif any(p.status == ComplianceStatus.NEEDS_HUMAN_REVIEW for p in param_results):
                overall = ComplianceStatus.NEEDS_HUMAN_REVIEW
                eligible = False
            else:
                overall = ComplianceStatus.COMPLIANT
                eligible = True

            reports.append(
                VendorComplianceReport(
                    vendor_id=sub.vendor_id,
                    vendor_name=sub.vendor_name,
                    product_model=sub.product_model,
                    overall_status=overall,
                    parameters=param_results,
                    mandatory_failures=mandatory_failures,
                    missing_parameters=missing_params,
                    eligible=eligible,
                )
            )

        eligible_ids = [r.vendor_id for r in reports if r.eligible]
        # Confidence based on fraction of parameters with known offered values
        total = sum(len(r.parameters) for r in reports) or 1
        known = sum(
            1
            for r in reports
            for p in r.parameters
            if p.status not in {ComplianceStatus.MISSING, ComplianceStatus.NEEDS_HUMAN_REVIEW}
        )
        conf = known / total

        summary = (
            f"{len(eligible_ids)}/{len(reports)} vendors fully compliant on evidenced parameters. "
            f"{len(missing)} missing-data findings."
        )
        output = SpecComplianceOutput(
            reports=reports,
            eligible_vendor_ids=eligible_ids,
            summary=summary,
        )
        return output, evidence, sorted(set(missing)), reviews, conf

    def _compare(
        self,
        req: Any,
        req_unit: Optional[str],
        offered: Any,
        off_unit: Optional[str],
        rule: str,
        tolerance: Optional[float],
    ) -> tuple[ComplianceStatus, str]:
        if not _units_compatible(req_unit, off_unit):
            return (
                ComplianceStatus.NEEDS_HUMAN_REVIEW,
                f"Unit mismatch: required {req_unit}, offered {off_unit}",
            )

        if rule == "exact":
            rf, of = _to_float(req), _to_float(offered)
            if rf is not None and of is not None:
                ok = abs(rf - of) < 1e-9 if tolerance is None else abs(rf - of) <= tolerance
                if ok:
                    return ComplianceStatus.COMPLIANT, "Exact numeric match"
                return ComplianceStatus.DEVIATION, f"Required {req}, offered {offered}"
            if str(req).strip().lower() == str(offered).strip().lower():
                return ComplianceStatus.COMPLIANT, "Exact text match"
            return ComplianceStatus.DEVIATION, f"Required {req}, offered {offered}"

        if rule == "min":
            rf, of = _to_float(req), _to_float(offered)
            if rf is None or of is None:
                return ComplianceStatus.NEEDS_HUMAN_REVIEW, "Cannot compare non-numeric min rule"
            if of >= rf:
                return ComplianceStatus.COMPLIANT, f"Offered {of} meets minimum {rf}"
            return ComplianceStatus.DEVIATION, f"Offered {of} below minimum {rf}"

        if rule == "max":
            rf, of = _to_float(req), _to_float(offered)
            if rf is None or of is None:
                return ComplianceStatus.NEEDS_HUMAN_REVIEW, "Cannot compare non-numeric max rule"
            if of <= rf:
                return ComplianceStatus.COMPLIANT, f"Offered {of} within maximum {rf}"
            return ComplianceStatus.DEVIATION, f"Offered {of} exceeds maximum {rf}"

        if rule == "tolerance":
            rf, of = _to_float(req), _to_float(offered)
            tol = tolerance if tolerance is not None else 0.0
            if rf is None or of is None:
                return ComplianceStatus.NEEDS_HUMAN_REVIEW, "Cannot apply tolerance to non-numeric values"
            if abs(rf - of) <= tol:
                return ComplianceStatus.COMPLIANT, f"Within tolerance ±{tol}"
            return ComplianceStatus.DEVIATION, f"Outside tolerance ±{tol}: required {rf}, offered {of}"

        if rule in {"cert", "compatibility"}:
            if str(req).strip().lower() in str(offered).strip().lower():
                return ComplianceStatus.COMPLIANT, "Compatibility/cert match"
            return ComplianceStatus.NEEDS_HUMAN_REVIEW, "Compatibility requires engineer judgment"

        return ComplianceStatus.NEEDS_HUMAN_REVIEW, f"Unknown comparison rule: {rule}"
