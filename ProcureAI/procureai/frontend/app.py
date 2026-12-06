"""ProcureAI Streamlit UI – private procurement intelligence console."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from procureai import __version__
from procureai.config import get_settings
from procureai.llm.provider import get_llm_provider
from procureai.orchestration.pipeline import ProcurementPipeline
from procureai.tools.sample_loader import load_demo_bundle

st.set_page_config(
    page_title="ProcureAI",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)

settings = get_settings()

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap');
html, body, [class*="css"]  {
  font-family: 'IBM Plex Sans', sans-serif;
}
.stApp {
  background:
    radial-gradient(1200px 600px at 10% -10%, #d9e6ef 0%, transparent 55%),
    radial-gradient(900px 500px at 100% 0%, #e8efe6 0%, transparent 50%),
    linear-gradient(180deg, #f3f6f8 0%, #e9eef2 100%);
}
.brand-hero {
  padding: 1.25rem 1.5rem;
  border-left: 6px solid #0b3d2e;
  background: linear-gradient(90deg, rgba(11,61,46,0.08), rgba(255,255,255,0.65));
  margin-bottom: 1rem;
}
.brand-hero h1 {
  font-size: 2.1rem;
  margin: 0;
  color: #0b3d2e;
  letter-spacing: -0.02em;
}
.brand-hero p { margin: 0.35rem 0 0; color: #334155; }
.metric-strip {
  display: flex; gap: 1rem; flex-wrap: wrap; margin: 0.5rem 0 1rem;
}
.chip {
  background: #0b3d2e; color: #f8fafc; padding: 0.25rem 0.7rem;
  font-family: 'IBM Plex Mono', monospace; font-size: 0.8rem;
}
.status-ok { color: #0b3d2e; font-weight: 600; }
.status-warn { color: #9a3412; font-weight: 600; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def sidebar() -> str:
    with st.sidebar:
        st.markdown("### ProcureAI")
        st.caption(f"v{__version__} · private / local-first")
        page = st.radio(
            "Navigate",
            [
                "Dashboard",
                "Demo Pipeline",
                "Bid Comparison",
                "Technical Compliance",
                "Vendor Discovery",
                "Prequalification",
                "Delivery Risk",
                "Recommendation",
                "Agent Monitor",
                "About / Models",
            ],
            label_visibility="collapsed",
        )
        llm = get_llm_provider()
        st.divider()
        st.markdown("**Deployment**")
        st.write(f"Mode: `{'OFFLINE' if settings.offline_mode else 'ONLINE'}`")
        st.write(f"LLM: `{llm.name}` / `{llm.model_name}`")
        st.write("Available:" , "✅" if llm.available() else "Heuristic fallback")
    return page


def ensure_demo_run():
    if "pipeline_result" not in st.session_state:
        st.session_state.pipeline_result = None
        st.session_state.bundle = load_demo_bundle()


def run_pipeline():
    bundle = st.session_state.bundle
    with st.spinner("Running specialist suite locally..."):
        result = ProcurementPipeline().run(
            bundle["requirement"],
            bundle["quotations"],
            bundle["submittals"],
            discovery_mode="offline",
            historical_lead_times=bundle["historical_lead_times"],
        )
    st.session_state.pipeline_result = result


def page_dashboard():
    st.markdown(
        """
        <div class="brand-hero">
          <h1>ProcureAI</h1>
          <p>Construction & data-center procurement specialists — evidence-backed, MCP-callable, private by default.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Specialists", "5 + recommender")
    c2.metric("Demo vendors", "5 catalogued")
    c3.metric("Sample quotations", "4")
    c4.metric("Offline", "Yes")
    st.markdown("#### Procurement pipeline")
    st.write(
        "Requirement → Discovery → Prequalification → Bid Leveling → "
        "Compliance → Delivery Risk → Recommendation → Human approval"
    )
    if st.button("Run demo: 100 electrical switches", type="primary"):
        run_pipeline()
        st.success("Pipeline complete — open Recommendation or Agent Monitor.")
    if st.session_state.pipeline_result:
        rec = st.session_state.pipeline_result["steps"]["recommendation"]["result"]
        st.info(
            f"Recommended: **{rec.get('recommended_vendor_name')}** — {rec.get('summary')}"
        )


def page_demo():
    st.subheader("Demo Pipeline — 100× 4P 100A switches")
    req = st.session_state.bundle["requirement"]
    st.json(req.model_dump(mode="json"), expanded=False)
    if st.button("Execute full specialist chain", type="primary"):
        run_pipeline()
    if st.session_state.pipeline_result:
        hist = st.session_state.pipeline_result["history"]
        st.dataframe(hist, use_container_width=True)


def _step(name: str):
    res = st.session_state.pipeline_result
    if not res:
        st.warning("Run the demo pipeline first.")
        return None
    return res["steps"][name]


def page_bid():
    st.subheader("Bid Leveling")
    step = _step("bid_leveling")
    if not step:
        return
    st.caption(f"Confidence {step['confidence']['score']} · {step['confidence']['level']}")
    bids = step["result"]["leveled_bids"]
    st.dataframe(bids, use_container_width=True)
    st.markdown("**Deviations**")
    st.json(step["result"]["deviations"], expanded=False)
    st.markdown("**Missing information**")
    st.write(step["result"]["missing_information"] or "None")


def page_compliance():
    st.subheader("Technical Compliance")
    step = _step("technical_compliance")
    if not step:
        return
    for report in step["result"]["reports"]:
        with st.expander(f"{report['vendor_name']} — {report['overall_status']}"):
            st.dataframe(report["parameters"], use_container_width=True)
            st.write("Mandatory failures:", report["mandatory_failures"] or "None")


def page_discovery():
    st.subheader("Vendor & Product Discovery")
    step = _step("vendor_discovery")
    if not step:
        return
    st.write("Mode:", step["result"]["search_mode"])
    st.write("Limitations:", step["result"]["limitations"])
    st.dataframe(step["result"]["vendors"], use_container_width=True)
    st.markdown("**Product matches**")
    for m in step["result"]["product_matches"]:
        st.write(
            f"{m['product']['model_number']} · {m['match_level']} — {m['explanation']}"
        )


def page_prequal():
    st.subheader("Vendor Prequalification")
    step = _step("vendor_prequalification")
    if not step:
        return
    for sc in step["result"]["scorecards"]:
        with st.expander(f"{sc['vendor_name']} — score {sc['score']} — {sc['overall_status']}"):
            st.write("Eligible to bid:", sc["eligible_to_bid"])
            st.dataframe(sc["criteria"], use_container_width=True)
            st.write("Missing evidence:", sc["missing_evidence"] or "None")


def page_risk():
    st.subheader("Schedule & Delivery Risk")
    step = _step("delivery_risk")
    if not step:
        return
    st.write(step["result"]["summary"])
    st.dataframe(step["result"]["risks"], use_container_width=True)


def page_rec():
    st.subheader("Award Recommendation")
    step = _step("recommendation")
    if not step:
        return
    rec = step["result"]
    st.success(rec["summary"])
    st.caption("Human approval required before PO issuance.")
    st.dataframe(rec["ranked_vendors"], use_container_width=True)
    if st.button("Approve recommended supplier (demo)"):
        st.session_state["approved_vendor"] = rec.get("recommended_vendor_id")
        st.balloons()
        st.write("Approval recorded in session (demo). PO draft would be generated next.")


def page_monitor():
    st.subheader("Agent Monitor")
    if not st.session_state.pipeline_result:
        st.warning("Run the demo pipeline first.")
        return
    for step_name, data in st.session_state.pipeline_result["steps"].items():
        with st.expander(f"{step_name} · {data['status']} · {data['meta'].get('duration_ms')} ms"):
            st.write("Model:", data["meta"].get("model_name"), "/", data["meta"].get("model_runtime"))
            st.write("Confidence:", data["confidence"])
            st.write("Tool calls:", data["meta"].get("tool_calls"))
            st.write("Human review:", data.get("human_review"))
            st.json(data.get("evidence"), expanded=False)


def page_about():
    st.subheader("Models, cost & response time")
    llm = get_llm_provider()
    st.markdown(
        f"""
| Item | Value |
|---|---|
| Primary runtime | Ollama (local) with heuristic fallback |
| Active provider | `{llm.name}` |
| Model | `{llm.model_name}` |
| Hardware | {settings.hardware_notes} |
| API token cost (local) | **$0** |
| Typical demo pipeline | see Agent Monitor `duration_ms` |
| Cloud benchmark | Optional via `CLOUD_BENCHMARK_ENABLED` |
"""
    )
    st.markdown("MCP: `python -m procureai.mcp_servers.server`")
    st.markdown("API: `uvicorn procureai.backend.main:app --port 8000`")


def main():
    ensure_demo_run()
    page = sidebar()
    {
        "Dashboard": page_dashboard,
        "Demo Pipeline": page_demo,
        "Bid Comparison": page_bid,
        "Technical Compliance": page_compliance,
        "Vendor Discovery": page_discovery,
        "Prequalification": page_prequal,
        "Delivery Risk": page_risk,
        "Recommendation": page_rec,
        "Agent Monitor": page_monitor,
        "About / Models": page_about,
    }[page]()


if __name__ == "__main__":
    main()
