"""Core specialist tests on unseen-but-bundled sample inputs."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from procureai.agents.bid_leveling.agent import BidLevelingAgent
from procureai.agents.delivery_risk.agent import DeliveryRiskAgent
from procureai.agents.technical_compliance.agent import SpecComplianceAgent
from procureai.agents.vendor_discovery.agent import VendorDiscoveryAgent
from procureai.agents.vendor_prequalification.agent import VendorPrequalificationAgent
from procureai.orchestration.pipeline import ProcurementPipeline
from procureai.schemas.compliance import ComplianceStatus
from procureai.schemas.discovery import VendorDiscoveryInput
from procureai.schemas.leveling import BidLevelingInput
from procureai.schemas.prequalification import VendorPrequalInput
from procureai.schemas.risk import DeliveryRiskInput, RiskCategory
from procureai.tools.sample_loader import load_demo_bundle


def test_bid_leveling_never_assumes_zero_installation():
    bundle = load_demo_bundle()
    result = BidLevelingAgent().run(
        BidLevelingInput(requirement=bundle["requirement"], quotations=bundle["quotations"])
    )
    assert result.status in {"completed", "needs_human_review"}
    leveled = result.result["leveled_bids"]
    beta = next(b for b in leveled if b["vendor_id"] == "VEN-BETA")
    assert "installation" in beta["unknown_cost_components"]
    assert beta["comparable_total_known"] is False


def test_compliance_flags_breaking_capacity_deviation():
    from procureai.schemas.compliance import SpecComplianceInput

    bundle = load_demo_bundle()
    result = SpecComplianceAgent().run(
        SpecComplianceInput(requirement=bundle["requirement"], submittals=bundle["submittals"])
    )
    gamma = next(r for r in result.result["reports"] if r["vendor_id"] == "VEN-GAMMA")
    assert gamma["eligible"] is False
    assert "breaking_capacity" in gamma["mandatory_failures"]
    param = next(p for p in gamma["parameters"] if p["parameter"] == "breaking_capacity")
    assert param["status"] == ComplianceStatus.DEVIATION.value
    assert param["evidence"], "Deviation must cite evidence"


def test_discovery_offline_and_no_invention():
    bundle = load_demo_bundle()
    result = VendorDiscoveryAgent().run(
        VendorDiscoveryInput(requirement=bundle["requirement"], mode="offline")
    )
    assert result.result["search_mode"] == "offline"
    names = {v["company_name"] for v in result.result["vendors"]}
    assert "Nexus Switchgear Pvt Ltd" in names
    assert "Fake Invented Vendor LLC" not in names
    assert result.evidence, "Must cite catalogue source"


def test_prequal_missing_financial_not_auto_fail():
    bundle = load_demo_bundle()
    disc = VendorDiscoveryAgent().run(
        VendorDiscoveryInput(requirement=bundle["requirement"], mode="offline")
    )
    from procureai.schemas.discovery import VendorProfile

    vendors = [VendorProfile.model_validate(v) for v in disc.result["vendors"]]
    result = VendorPrequalificationAgent().run(
        VendorPrequalInput(requirement=bundle["requirement"], vendors=vendors)
    )
    beta = next(s for s in result.result["scorecards"] if s["vendor_id"] == "VEN-BETA")
    fin = next(c for c in beta["criteria"] if c["criterion"] == "financial_capacity")
    assert fin["status"] == "MISSING_INFORMATION"
    assert "unreliability" in fin["explanation"].lower() or "NOT" in fin["explanation"]


def test_delivery_risk_ranges():
    bundle = load_demo_bundle()
    result = DeliveryRiskAgent().run(
        DeliveryRiskInput(
            requirement=bundle["requirement"],
            quotations=bundle["quotations"],
            historical_lead_times=bundle["historical_lead_times"],
        )
    )
    beta = next(r for r in result.result["risks"] if r["vendor_id"] == "VEN-BETA")
    assert beta["risk_category"] in {
        RiskCategory.HIGH.value,
        RiskCategory.CRITICAL.value,
    }
    assert beta["lead_time"]["expected_days_low"] is not None
    assert beta["lead_time"]["expected_days_high"] is not None


def test_full_pipeline_recommends_eligible_vendor():
    bundle = load_demo_bundle()
    out = ProcurementPipeline().run(
        bundle["requirement"],
        bundle["quotations"],
        bundle["submittals"],
        historical_lead_times=bundle["historical_lead_times"],
    )
    rec = out["steps"]["recommendation"]["result"]
    assert rec["recommended_vendor_id"] in {"VEN-ALPHA", "VEN-EPSILON"}
    assert "VEN-GAMMA" in rec["ineligible_vendor_ids"]
