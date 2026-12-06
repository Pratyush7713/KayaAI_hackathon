"""FastAPI application – structured REST + health for private deployment."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from procureai import __version__
from procureai.agents.bid_leveling.agent import BidLevelingAgent
from procureai.agents.delivery_risk.agent import DeliveryRiskAgent
from procureai.agents.technical_compliance.agent import SpecComplianceAgent
from procureai.agents.vendor_discovery.agent import VendorDiscoveryAgent
from procureai.agents.vendor_prequalification.agent import VendorPrequalificationAgent
from procureai.config import get_settings
from procureai.llm.provider import get_llm_provider
from procureai.orchestration.pipeline import ProcurementPipeline
from procureai.recommendation.engine import RecommendationEngine
from procureai.schemas.compliance import SpecComplianceInput
from procureai.schemas.discovery import VendorDiscoveryInput
from procureai.schemas.leveling import BidLevelingInput
from procureai.schemas.prequalification import VendorPrequalInput
from procureai.schemas.recommendation import RecommendationInput
from procureai.schemas.risk import DeliveryRiskInput
from procureai.tools.sample_loader import load_demo_bundle
from procureai.backend.workspace import append_jsonl, read_jsonl, router as workspace_router
from procureai.schemas.compliance import VendorSubmittal
from procureai.schemas.leveling import Quotation
from procureai.schemas.requirement import ProcurementRequirement

settings = get_settings()
app = FastAPI(
    title="KayaAI API",
    version=__version__,
    description="Private procurement specialists for Amber / Track 03",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(workspace_router)
from procureai.assistant.router import router as kaya_router, ticker  # noqa: E402

app.include_router(kaya_router)


@app.on_event("startup")
async def _start_ticker() -> None:
    import asyncio

    asyncio.get_event_loop().create_task(ticker())

# Agent run log for the Agent Monitor UI – persisted to storage/agent_runs.jsonl so it survives restarts.
RUN_LOG: list[dict[str, Any]] = read_jsonl("agent_runs.jsonl", limit=100)
LATEST_PIPELINE: dict[str, Any] = {}


def _log_run(name: str, payload: dict[str, Any]) -> None:
    row = {"agent": name, **payload}
    RUN_LOG.insert(0, row)
    RUN_LOG[:] = RUN_LOG[:100]
    append_jsonl("agent_runs.jsonl", row)


def _track(name: str, result) -> dict[str, Any]:
    payload = result.model_dump(mode="json")
    _log_run(name, payload)
    return payload


def _chat_model() -> str | None:
    """The model the KayaAI assistant is actually using (it picks the best one installed)."""
    from procureai.assistant import brain
    return brain.CHAT_MODEL if brain.available() else None


@app.get("/health")
def health() -> dict[str, Any]:
    llm = get_llm_provider()
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": __version__,
        "offline_mode": settings.offline_mode,
        "llm_provider": llm.name,
        "llm_model": _chat_model() or llm.model_name,
        "llm_available": llm.available(),
        "hardware": settings.hardware_notes,
    }


AGENT_CATALOG = [
    {"key": "bid_leveling", "name": "Bid Leveling Agent", "class": "BidLevelingAgent",
     "endpoint": "/agents/bid-leveling", "mcp_tool": "level_vendor_bids",
     "input_schema": "BidLevelingInput", "output_schema": "BidLevelingOutput",
     "description": "Compares quotations on a common commercial scope; flags hidden exclusions and deviations. Never assumes a missing cost is zero."},
    {"key": "technical_compliance", "name": "Specification Compliance Agent", "class": "SpecComplianceAgent",
     "endpoint": "/agents/compliance", "mcp_tool": "check_technical_compliance",
     "input_schema": "SpecComplianceInput", "output_schema": "SpecComplianceOutput",
     "description": "Checks vendor datasheets against the spec parameter by parameter, citing document and page."},
    {"key": "vendor_discovery", "name": "Vendor & Product Discovery Agent", "class": "VendorDiscoveryAgent",
     "endpoint": "/agents/discovery", "mcp_tool": "discover_vendors_and_products",
     "input_schema": "VendorDiscoveryInput", "output_schema": "VendorDiscoveryOutput",
     "description": "Finds vendors and equivalent products from the local catalogue (offline) and explains each match or shortfall."},
    {"key": "vendor_prequalification", "name": "Vendor Prequalification Agent", "class": "VendorPrequalificationAgent",
     "endpoint": "/agents/prequalification", "mcp_tool": "evaluate_vendor_qualification",
     "input_schema": "VendorPrequalInput", "output_schema": "VendorPrequalOutput",
     "description": "Builds evidence-backed scorecards. Missing evidence is flagged, never treated as pass or fail."},
    {"key": "delivery_risk", "name": "Schedule & Delivery Risk Agent", "class": "DeliveryRiskAgent",
     "endpoint": "/agents/delivery-risk", "mcp_tool": "assess_delivery_risk",
     "input_schema": "DeliveryRiskInput", "output_schema": "DeliveryRiskOutput",
     "description": "Ranks delivery risk and gives lead-time ranges (not single guesses) with their drivers."},
    {"key": "recommendation", "name": "Recommendation Engine", "class": "RecommendationEngine",
     "endpoint": "/agents/recommend", "mcp_tool": "recommend_award",
     "input_schema": "RecommendationInput", "output_schema": "RecommendationOutput",
     "description": "Combines specialist outputs into a weighted ranking with a technical eligibility gate. Always requires human approval."},
]


@app.get("/agents")
def list_agents() -> dict[str, Any]:
    return {"agents": AGENT_CATALOG, "mcp": "python -m procureai.mcp_servers.server"}


@app.get("/runs")
def list_runs() -> list[dict[str, Any]]:
    return RUN_LOG


@app.post("/agents/bid-leveling")
def api_bid_leveling(payload: BidLevelingInput) -> dict[str, Any]:
    return _track("BidLevelingAgent", BidLevelingAgent().run(payload))


@app.post("/agents/compliance")
def api_compliance(payload: SpecComplianceInput) -> dict[str, Any]:
    return _track("SpecComplianceAgent", SpecComplianceAgent().run(payload))


@app.post("/agents/discovery")
def api_discovery(payload: VendorDiscoveryInput) -> dict[str, Any]:
    return _track("VendorDiscoveryAgent", VendorDiscoveryAgent().run(payload))


@app.post("/agents/prequalification")
def api_prequal(payload: VendorPrequalInput) -> dict[str, Any]:
    return _track("VendorPrequalificationAgent", VendorPrequalificationAgent().run(payload))


@app.post("/agents/delivery-risk")
def api_risk(payload: DeliveryRiskInput) -> dict[str, Any]:
    return _track("DeliveryRiskAgent", DeliveryRiskAgent().run(payload))


@app.post("/agents/recommend")
def api_recommend(payload: RecommendationInput) -> dict[str, Any]:
    return _track("RecommendationEngine", RecommendationEngine().run(payload))


class DemoOptions(BaseModel):
    discovery_mode: str = Field(default="offline")


@app.post("/demo/run")
def run_demo(options: Optional[DemoOptions] = None) -> dict[str, Any]:
    opts = options or DemoOptions()
    bundle = load_demo_bundle()
    pipeline = ProcurementPipeline()
    result = pipeline.run(
        bundle["requirement"],
        bundle["quotations"],
        bundle["submittals"],
        discovery_mode=opts.discovery_mode,
        historical_lead_times=bundle["historical_lead_times"],
    )
    return _store_pipeline(result, source="sample_scenario")


def _store_pipeline(result: dict[str, Any], source: str) -> dict[str, Any]:
    from procureai.schemas.common import utc_now

    result["source"] = source
    result["completed_at"] = utc_now().isoformat()
    for step, data in result["steps"].items():
        _log_run(step, data)
    LATEST_PIPELINE.clear()
    LATEST_PIPELINE.update(result)
    from procureai.backend.workspace import STORAGE
    import json as _json
    (STORAGE / "latest_pipeline.json").write_text(_json.dumps(result, default=str), encoding="utf-8")
    return result


class PipelineInput(BaseModel):
    requirement: ProcurementRequirement
    quotations: list[Quotation]
    submittals: list[VendorSubmittal] = Field(default_factory=list)
    discovery_mode: str = "offline"
    historical_lead_times: dict[str, list[int]] = Field(default_factory=dict)


@app.post("/pipeline/run")
def run_pipeline(payload: PipelineInput) -> dict[str, Any]:
    """Run all specialists on caller-supplied structured inputs (no sample data involved)."""
    result = ProcurementPipeline().run(
        payload.requirement, payload.quotations, payload.submittals,
        discovery_mode=payload.discovery_mode,
        historical_lead_times=payload.historical_lead_times,
    )
    return _store_pipeline(result, source="custom_input")


@app.get("/pipeline/latest")
def latest_pipeline() -> dict[str, Any]:
    if LATEST_PIPELINE:
        return LATEST_PIPELINE
    from procureai.backend.workspace import STORAGE
    import json as _json
    p = STORAGE / "latest_pipeline.json"
    if p.exists():
        LATEST_PIPELINE.update(_json.loads(p.read_text(encoding="utf-8")))
        return LATEST_PIPELINE
    raise HTTPException(404, "No pipeline has been run yet. POST /demo/run or /pipeline/run.")


@app.get("/demo/bundle")
def demo_bundle() -> dict[str, Any]:
    """The sample scenario's structured inputs, so clients can modify them and POST /pipeline/run."""
    b = load_demo_bundle()
    return {
        "requirement": b["requirement"].model_dump(mode="json"),
        "quotations": [q.model_dump(mode="json") for q in b["quotations"]],
        "submittals": [x.model_dump(mode="json") for x in b["submittals"]],
        "historical_lead_times": b["historical_lead_times"],
    }


@app.get("/demo/requirement")
def demo_requirement() -> dict[str, Any]:
    return load_demo_bundle()["requirement"].model_dump(mode="json")


def main() -> None:
    import uvicorn

    uvicorn.run(
        "procureai.backend.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )


if __name__ == "__main__":
    main()
