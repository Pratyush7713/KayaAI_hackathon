"""
Unified MCP server exposing all ProcureAI specialists as tools.

Run:
  python -m procureai.mcp_servers.server

Amber (or any MCP client) can call each specialist independently with structured JSON.
Compatible with MCP Python SDK v2 (MCPServer).
"""

from __future__ import annotations

import json

try:
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # pragma: no cover - mcp v1 fallback
    from mcp.server.fastmcp import FastMCP as _Server  # type: ignore

from procureai.agents.bid_leveling.agent import BidLevelingAgent
from procureai.agents.delivery_risk.agent import DeliveryRiskAgent
from procureai.agents.technical_compliance.agent import SpecComplianceAgent
from procureai.agents.vendor_discovery.agent import VendorDiscoveryAgent
from procureai.agents.vendor_prequalification.agent import VendorPrequalificationAgent
from procureai.orchestration.pipeline import ProcurementPipeline
from procureai.recommendation.engine import RecommendationEngine
from procureai.schemas.compliance import SpecComplianceInput
from procureai.schemas.discovery import VendorDiscoveryInput
from procureai.schemas.leveling import BidLevelingInput
from procureai.schemas.prequalification import VendorPrequalInput
from procureai.schemas.recommendation import RecommendationInput
from procureai.schemas.risk import DeliveryRiskInput
from procureai.tools.sample_loader import load_demo_bundle

mcp = _Server("ProcureAI Specialists")


def _dump(result) -> str:
    return json.dumps(result.model_dump(mode="json"), indent=2)


@mcp.tool()
def level_vendor_bids(payload_json: str) -> str:
    """Compare vendor quotations on a common scope. Input: BidLevelingInput JSON."""
    payload = BidLevelingInput.model_validate_json(payload_json)
    return _dump(BidLevelingAgent().run(payload))


@mcp.tool()
def check_technical_compliance(payload_json: str) -> str:
    """Check submittals against project specifications. Input: SpecComplianceInput JSON."""
    payload = SpecComplianceInput.model_validate_json(payload_json)
    return _dump(SpecComplianceAgent().run(payload))


@mcp.tool()
def discover_vendors_and_products(payload_json: str) -> str:
    """Discover vendors/products from local catalogue (offline) or curated sources."""
    payload = VendorDiscoveryInput.model_validate_json(payload_json)
    return _dump(VendorDiscoveryAgent().run(payload))


@mcp.tool()
def evaluate_vendor_qualification(payload_json: str) -> str:
    """Build evidence-backed vendor prequalification scorecards."""
    payload = VendorPrequalInput.model_validate_json(payload_json)
    return _dump(VendorPrequalificationAgent().run(payload))


@mcp.tool()
def assess_delivery_risk(payload_json: str) -> str:
    """Assess schedule/delivery risk with lead-time ranges."""
    payload = DeliveryRiskInput.model_validate_json(payload_json)
    return _dump(DeliveryRiskAgent().run(payload))


@mcp.tool()
def recommend_award(payload_json: str) -> str:
    """Combine specialist outputs into a ranked award recommendation."""
    payload = RecommendationInput.model_validate_json(payload_json)
    return _dump(RecommendationEngine().run(payload))


@mcp.tool()
def run_demo_electrical_switches_pipeline() -> str:
    """Run the full offline demo: 100 electrical switches across all specialists."""
    bundle = load_demo_bundle()
    result = ProcurementPipeline().run(
        bundle["requirement"],
        bundle["quotations"],
        bundle["submittals"],
        discovery_mode="offline",
        historical_lead_times=bundle["historical_lead_times"],
    )
    return json.dumps(result, indent=2)


@mcp.tool()
def get_agent_catalog() -> str:
    """List specialists, models, and input/output schema names."""
    from procureai.config import get_settings
    from procureai.llm.provider import get_llm_provider

    settings = get_settings()
    llm = get_llm_provider()
    catalog = {
        "product": "ProcureAI",
        "deployment": "private/local-first",
        "offline_mode": settings.offline_mode,
        "model": {
            "provider": llm.name,
            "model_name": llm.model_name,
            "runtime": llm.runtime,
            "hardware": settings.hardware_notes,
            "approx_api_cost_per_run": 0.0 if llm.name != "cloud" else "varies",
            "notes": "Local inference has $0 token fees; measure wall-clock via agent meta.duration_ms",
        },
        "specialists": [
            {"tool": "level_vendor_bids", "agent": "BidLevelingAgent"},
            {"tool": "check_technical_compliance", "agent": "SpecComplianceAgent"},
            {"tool": "discover_vendors_and_products", "agent": "VendorDiscoveryAgent"},
            {"tool": "evaluate_vendor_qualification", "agent": "VendorPrequalificationAgent"},
            {"tool": "assess_delivery_risk", "agent": "DeliveryRiskAgent"},
            {"tool": "recommend_award", "agent": "RecommendationEngine"},
        ],
    }
    return json.dumps(catalog, indent=2)



# ── KayaAI vendor database & inquiries (read-only: approvals stay with people in the web app) ──
# Every answer uses the same envelope as the specialists: data, sources, confidence and a human hand-off flag.

def _level(score: float) -> str:
    return "high" if score >= 0.8 else "medium" if score >= 0.6 else "low"


def _envelope(data, sources: list, score: float, why: str, review: bool = False, review_reason: str = "") -> str:
    review = review or score < 0.6
    return json.dumps({
        "status": "needs_human_review" if review else "completed",
        "data": data,
        "sources": sources,
        "confidence": {"score": round(score, 2), "level": _level(score), "rationale": why,
                       "human_review_required": review,
                       "human_review_reason": review_reason or ("confidence below 0.6" if review else None)},
    }, indent=2, default=str)


def _vendor_source(v: dict) -> dict:
    on = v.get("online") or {}
    if on:
        return {"vendor_id": v["id"], "type": "website", "source": on.get("found_via", "online search"),
                "url": on.get("source_url"), "pages_read": on.get("pages_read", []),
                "real_fields": on.get("real_fields", []), "simulated_fields": on.get("simulated_fields", [])}
    return {"vendor_id": v["id"], "type": "database_row", "source": "data/market/vendors.json",
            "note": "synthetic vendor generated for the demo"}


@mcp.tool()
def search_vendor_database(product_type: str = "", city: str = "", query: str = "") -> str:
    """Vendors from the database (synthetic) and found online (real businesses), with trust score, sources and confidence.
    Floor prices are never exposed."""
    from procureai.assistant import engine
    from procureai.market import db
    from procureai.market.trust import trust_report

    out, sources = [], []
    for v in db.vendors_private():
        if product_type and product_type not in v["categories"] or city and v["city"].lower() != city.lower():
            continue
        if query and query.lower() not in (v["name"] + " " + v["city"]).lower():
            continue
        pub = engine.vendor_public(v["id"])
        tr = trust_report(pub, engine.now().date())
        out.append({"id": v["id"], "name": v["name"], "type": v["type"], "city": v["city"], "categories": v["categories"],
                    "trust_score": tr["score"], "trust_level": tr["level"], "evidence_coverage": tr["coverage"],
                    "products": len(pub["products"]), "synthetic": bool(v.get("synthetic")) and not v.get("online")})
        sources.append(_vendor_source(v))
    if not out:
        return _envelope([], [], 0.0, "no vendor matched the filters", True,
                         "no matching vendor: a person should widen the search or approve an online search in the web app")
    return _envelope(out, sources, 1.0, "exact records from the vendor database; trust scores carry their own evidence_coverage")


@mcp.tool()
def vendor_trust_report(vendor_id: str) -> str:
    """Authenticity of one vendor: trust score with reasons and concerns, reviews, past orders, sources and confidence."""
    from procureai.assistant import engine
    from procureai.market import db

    v = db.vendor_private(vendor_id)
    if not v:
        return _envelope({"error": "unknown vendor"}, [], 0.0, "vendor id not found", True, "unknown vendor id")
    card = engine.trust_card(vendor_id)
    tr = card["trust"]
    sources = [_vendor_source(v)] + [{"type": "trust_factor", "factor": f["label"], "source": f.get("source"),
                                       "evidence": f.get("evidence", [])} for f in tr["factors"] if f.get("known")]
    if card.get("history"):
        sources.append({"type": "our_records", "source": "KayaAI order history (storage/market/state.json)",
                        "orders": [h.get("order_ref") for h in card["history"]]})
    cov = tr["coverage"]
    low = tr["level"] in ("Low", "Blacklisted")
    return _envelope(card, sources, cov,
                     f"share of trust factors (by weight) backed by evidence: {cov:.0%}",
                     low or cov < 0.6,
                     "low trust level: a person should check before ordering" if low else "")


@mcp.tool()
def estimate_freight(vendor_id: str, destination_city: str, weight_kg: float) -> str:
    """Road freight estimate (cost incl. 5% GST, transit days, PTL/FTL) from a vendor to one of our cities."""
    from procureai.market import db

    v, c = db.vendor_private(vendor_id), db.cities().get(destination_city)
    if not v or not c:
        return _envelope({"error": "unknown vendor or city", "cities": sorted(db.cities())}, [], 0.0,
                         "input not found", True, "unknown vendor or city")
    km = db.road_km(v, c)
    return _envelope(db.freight(weight_kg, km),
                     [{"type": "model", "source": "data/market/freight_model.json", "note": "rate card and transit rules"},
                      {"type": "calculation", "source": "road distance estimated from coordinates", "road_km": round(km)},
                      _vendor_source(v)],
                     0.7, "an estimate from a rate model and estimated road distance, not a carrier quote")


@mcp.tool()
def inquiry_status(inquiry_id: str = "") -> str:
    """Status of KayaAI inquiries: vendors, quotation tags, negotiated prices, plan and orders, with sources and confidence."""
    from procureai.assistant import engine

    engine.tick()
    inqs = engine.state()["inquiries"]
    src = [{"type": "database_row", "source": "KayaAI state store (storage/market/state.json)"}]
    if inquiry_id:
        if inquiry_id not in inqs:
            return _envelope({"error": "unknown inquiry"}, [], 0.0, "inquiry id not found", True, "unknown inquiry id")
        view = engine.view_inquiry(inqs[inquiry_id])
        gate = view.get("pending_gate")
        return _envelope(view, [{**src[0], "inquiry_id": inquiry_id}], 1.0, "read directly from our records",
                         bool(gate), "waiting for a person's approval in the web app" if gate else "")
    views = [engine.view_inquiry(i, full=False) for i in inqs.values()]
    waiting = [x["id"] for x in views if x.get("pending_gate")]
    return _envelope(views, src, 1.0, "read directly from our records", bool(waiting),
                     f"waiting for approval: {', '.join(waiting)}" if waiting else "")


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
