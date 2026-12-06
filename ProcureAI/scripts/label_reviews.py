"""Pre-compute the local language model's reading of every review in the vendor database.

Labels are cached in storage/market/review_labels.json; trust scoring then uses rules + these cached
labels without calling the model during screening. Needs Ollama running. Safe to re-run (cached).

    python scripts/label_reviews.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from procureai.assistant import brain  # noqa: E402

lab = brain.review_labeller()
if not lab:
    sys.exit("Ollama isn't running")
vendors = json.loads((ROOT / "data" / "market" / "vendors.json").read_text(encoding="utf-8"))["vendors"]
texts = [r["text"] for v in vendors for r in v["reviews"]]
t0 = time.time()
for i, t in enumerate(texts, 1):
    lab(t)
    if i % 50 == 0:
        print(f"{i}/{len(texts)} in {time.time() - t0:.0f}s", flush=True)
print(f"done: {len(texts)} reviews labelled in {time.time() - t0:.0f}s")
