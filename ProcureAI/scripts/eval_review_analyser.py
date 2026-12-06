"""Measure the review analyser (procureai/market/reviews.py) against ground truth.

Two test sets:
  1. synthetic: every review in data/market/vendors.json, whose true aspects are stored in the
     vendor's private part by scripts/build_reviews.py;
  2. hand-written: tests/data/review_eval.json, reviews phrased like real Indian B2B / Google
     reviews and independent of the generator's sentences (the honest test).

Reported: aspect detection precision/recall, polarity accuracy on detected aspects, red-flag
recall, and (synthetic) how well the analysed vendor rating tracks each vendor's hidden true tier.

    python scripts/eval_review_analyser.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from procureai.market.reviews import analyse, analyse_review  # noqa: E402


LLM = None


def score(items: list[tuple[str, dict, list]]) -> dict:
    tp = fp = fn = pol_ok = flag_tp = flag_fn = flag_fp = 0
    misses = []
    for text, truth, severe in items:
        res = analyse_review(text, LLM)
        got = {a: x["polarity"] for a, x in res["aspects"].items()}
        flags = {f["code"] for f in res["flags"]}
        for a, p in truth.items():
            if a in got:
                tp += 1
                pol_ok += got[a] == p
                if got[a] != p:
                    misses.append((text, a, p, got[a]))
            else:
                fn += 1
                misses.append((text, a, p, None))
        fp += len(set(got) - set(truth))
        for s in severe:
            if s in flags:
                flag_tp += 1
            else:
                flag_fn += 1
        flag_fp += len(flags - set(severe))
    sentiment_ok = sum(1 for text, truth, _ in items
                       if (sum(truth.values()) > 0) == (sum(x["polarity"] for x in analyse_review(text, LLM)["aspects"].values()) > 0))
    return {
        "reviews": len(items), "aspect_precision": round(tp / max(1, tp + fp), 3), "aspect_recall": round(tp / max(1, tp + fn), 3),
        "polarity_accuracy": round(pol_ok / max(1, tp), 3), "overall_sentiment_accuracy": round(sentiment_ok / len(items), 3),
        "red_flag_recall": round(flag_tp / max(1, flag_tp + flag_fn), 3), "red_flag_precision": round(flag_tp / max(1, flag_tp + flag_fp), 3), "_misses": misses,
    }


def main(verbose: bool = False) -> dict:
    data = json.loads((ROOT / "data" / "market" / "vendors.json").read_text(encoding="utf-8"))
    synth = []
    tiers = []
    for v in (data["vendors"][::6] if LLM else data["vendors"]):
        truth = {t["id"]: t for t in v["private"].get("review_truth", [])}
        for r in v["reviews"]:
            t = truth.get(r["id"])
            if t:
                synth.append((r["text"], t["aspects"], t.get("flags") or ([t["severe"]] if t["severe"] else [])))
        if len(v["reviews"]) >= 4:
            ra = analyse(v["reviews"])
            tiers.append((v["private"]["reliability"]["tier"], ra["rating"], ra["stated_avg"]))
    hand = json.loads((ROOT / "tests" / "data" / "review_eval.json").read_text(encoding="utf-8"))["reviews"]
    held = json.loads((ROOT / "tests" / "data" / "review_heldout.json").read_text(encoding="utf-8"))["reviews"]
    res = {"synthetic": score(synth), "hand_written": score([(r["text"], r["aspects"], r["severe"]) for r in hand]),
           "held_out": score([(r["text"], r["aspects"], r["severe"]) for r in held])}
    by_tier = {}
    for tier, rating, stated in tiers:
        b = by_tier.setdefault(tier, {"vendors": 0, "analysed": 0.0, "stars": 0.0})
        b["vendors"] += 1
        b["analysed"] += rating
        b["stars"] += stated
    res["rating_by_true_tier"] = {k: {"vendors": b["vendors"], "avg_analysed_rating": round(b["analysed"] / b["vendors"], 2),
                                      "avg_star_rating": round(b["stars"] / b["vendors"], 2)}
                                  for k, b in sorted(by_tier.items(), key=lambda kv: ["excellent", "good", "average", "poor"].index(kv[0]))}
    for k in ("synthetic", "hand_written", "held_out"):
        misses = res[k].pop("_misses")
        if verbose:
            print(f"\n{k} misses ({len(misses)}):")
            for m in misses[:40]:
                print("  ", m)
    return res


if __name__ == "__main__":
    if "--llm" in sys.argv:  # rules + local language model (needs Ollama running); synthetic set sampled to keep it quick
        from procureai.assistant import brain
        LLM = brain.review_labeller()
        if not LLM:
            sys.exit("Ollama isn't running")
    print(json.dumps(main(verbose="-v" in sys.argv), indent=1))
