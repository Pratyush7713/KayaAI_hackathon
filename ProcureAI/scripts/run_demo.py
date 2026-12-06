#!/usr/bin/env python3
"""CLI demo: run full ProcureAI specialist pipeline offline."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from procureai.orchestration.pipeline import ProcurementPipeline
from procureai.tools.sample_loader import load_demo_bundle


def main() -> None:
    bundle = load_demo_bundle()
    result = ProcurementPipeline().run(
        bundle["requirement"],
        bundle["quotations"],
        bundle["submittals"],
        discovery_mode="offline",
        historical_lead_times=bundle["historical_lead_times"],
    )
    rec = result["steps"]["recommendation"]["result"]
    print("=== ProcureAI Demo Pipeline ===")
    for h in result["history"]:
        print(
            f"- {h['step']}: status={h['status']} "
            f"confidence={h['confidence']['score']} "
            f"duration_ms={h['duration_ms']} model={h['model']}"
        )
    print("\nRecommendation:", rec.get("summary"))
    print("Vendor:", rec.get("recommended_vendor_name"), rec.get("recommended_vendor_id"))
    out = ROOT / "storage" / "last_demo_run.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nFull JSON written to {out}")


if __name__ == "__main__":
    main()
