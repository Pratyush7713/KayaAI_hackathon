"""Write realistic buyer reviews into data/market/vendors.json (synthetic, deterministic).

Each vendor's reviews follow its hidden true behaviour (vendor["private"]["reliability"]): a vendor
that is really late gets reviews about delays, one with low honesty gets reviews about money
demanded after the PO, and so on. Reviews mix several issues, include numbers ("12 days late",
"₹18/unit extra"), negations ("not a single unit failed") and stars that don't always match the
text, as real reviews do.

The aspects each review is really about are stored as ground truth in
vendor["private"]["review_truth"] (never shown to the buyer side). scripts/eval_review_analyser.py
uses them to measure how well the review analyser (procureai/market/reviews.py) reads the text.

    python scripts/build_reviews.py      # rewrites the "reviews" of every vendor
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "data" / "market" / "vendors.json"

ASPECT_WEIGHT = {"quality": 0.27, "delivery": 0.27, "pricing": 0.17, "communication": 0.1, "documentation": 0.07,
                 "packaging": 0.07, "after_sales": 0.05}

NOUN = {"switch_board": "switch boards", "switch": "switches", "mcb": "MCBs", "mccb": "MCCBs", "distribution_board": "DBs",
        "cable": "cable drums", "led_panel": "LED panels", "ups": "UPS units"}

REVIEWERS = ["Site engineer at an EPC contractor", "Purchase head, residential builder", "Electrical contractor",
             "Procurement officer, hospital project", "Facility manager, IT park", "Project manager, metro rail subcontractor",
             "Store in-charge, cement plant", "Owner, electrical contracting firm", "Buyer, data-centre builder",
             "MEP coordinator, mall project", "Purchase executive, pharma plant", "Contractor, government school project"]

# (aspect, polarity) -> phrasings. {n} = product noun, {d} = days, {x} = rupees, {p} = percent, {q} = quantity.
T = {
    ("quality", 1): [
        "{n} matched the datasheet exactly, our QC passed every sample.", "Build quality of the {n} is solid, no complaints from the site team.",
        "Not a single piece failed during testing and commissioning.", "Genuine make, BIS marked, test certificates matched the batch.",
        "Material quality is excellent for the price.", "IR and HV tests were all within limits.",
        "Quality has been consistent across three orders now.",
    ],
    ("quality", -1): [
        "Around {p}% of the {n} failed at site testing.", "Some {n} were tripping well below the rated current.",
        "Finish was poor, rust spots on several enclosures.", "Conductor size measured under spec, we had to reject the drum.",
        "We suspect the BIS mark was fake, the batch numbers didn't match.", "Quality dropped badly compared to the sample they showed.",
        "Terminals were loose and a few units were defective out of the box.", "Material not as per specification, rejected by the consultant.",
    ],
    ("delivery", 1): [
        "Delivered on the committed date.", "Material reached site {d} days before schedule.", "Dispatch was quick, no delays at all.",
        "They were on time even during the monsoon.", "Delivery was exactly as promised.",
    ],
    ("delivery", -1): [
        "Delivery was {d} days late.", "Committed date was missed by over a week.", "They kept postponing the dispatch date.",
        "Partial dispatch without informing us, balance came {d} days later.", "Material reached site {d} days after the promised date, our work stopped.",
        "Delayed again and again, had to follow up daily.",
    ],
    ("pricing", 1): [
        "Billing was exactly as per the quotation, no hidden charges.", "Good rates for bulk quantity.",
        "Price was competitive and they honoured the quote.", "Transparent pricing, freight was included as promised.",
    ],
    ("pricing", -1): [
        "After the PO they demanded ₹{x} per unit extra citing copper prices.", "Loading and unloading charges were added to the invoice, not in the quote.",
        "Asked for 100% advance midway through the order.", "Freight was billed separately although the quote said included.",
        "They increased the rate after we had already paid the advance.", "Hidden charges on the final bill, ₹{x} more per unit than quoted.",
    ],
    ("communication", 1): [
        "Sales team is responsive and answers calls.", "Proactive updates on dispatch every day.", "Easy to coordinate with, replies on WhatsApp quickly.",
    ],
    ("communication", -1): [
        "Nobody answers the phone once the advance is paid.", "Poor communication, no updates on dispatch.",
        "Sales person changed three times, no one knew the order status.", "Had to chase them for every small thing.",
    ],
    ("documentation", 1): [
        "GST invoice and e-way bill were in order.", "Test certificates and warranty cards came with the material.",
        "Paperwork was complete and correct.",
    ],
    ("documentation", -1): [
        "Invoice did not match the PO, took weeks to resolve.", "Test certificates were missing.", "Wrong HSN on the invoice, our input credit got stuck.",
        "No e-way bill with the truck, it was held at the check post.",
    ],
    ("packaging", 1): [
        "Well packed, no damage in transit.", "Packing was good, every box was labelled.", "Zero transit damage even on a long route.",
    ],
    ("packaging", -1): [
        "About {p}% of the units arrived damaged.", "Poor packing, several boxes were crushed.", "Cartons were wet and some units were broken.",
    ],
    ("after_sales", 1): [
        "Replaced defective units under warranty without fuss.", "Service engineer visited the next day for a complaint.",
        "Good after-sales support.",
    ],
    ("after_sales", -1): [
        "Warranty claim was ignored for weeks.", "Replacement for damaged units took {d} days.", "No support after delivery.",
    ],
}
SEVERE = {
    "counterfeit": "Units turned out to be counterfeit, the brand's own office confirmed it.",
    "advance_lost": "Took the advance and stopped responding, material never came. We have filed a complaint.",
}
OPENERS = ["Ordered {q} {n} for our {city} site.", "We bought {q} {n} last {season}.", "Repeat supplier for our projects.",
           "First order with them.", "Used them for a {city} project.", "", "", ""]
CLOSERS_GOOD = ["Would order again.", "Recommended.", "Will continue with them.", ""]
CLOSERS_BAD = ["Will not order again.", "Think twice before ordering.", "Not recommended.", ""]
CLOSERS_MIX = ["Okay overall.", "Average experience.", ""]


# Which complaints are red flags (what a careful buyer would escalate), keyed by the filled sentence.
_FLAG_TEMPLATES = {
    "extra_money": ["After the PO they demanded", "Loading and unloading charges were added", "Asked for 100% advance midway", "Freight was billed separately although",
                    "They increased the rate after", "Hidden charges on the final bill"],
    "quality_failure": ["failed at site testing", "were tripping well below", "Conductor size measured under spec", "a few units were defective",
                        "Material not as per specification"],
    "counterfeit": ["BIS mark was fake", "turned out to be counterfeit"],
    "damage": ["arrived damaged", "boxes were crushed", "some units were broken", "Replacement for damaged units"],
    "docs": ["Invoice did not match the PO", "Test certificates were missing", "Wrong HSN on the invoice", "No e-way bill with the truck"],
    "advance_lost": ["Took the advance and stopped responding"],
}


class _FlagOf(dict):
    def __contains__(self, sentence: object) -> bool:
        return any(k in str(sentence) for ks in _FLAG_TEMPLATES.values() for k in ks)

    def __getitem__(self, sentence: str) -> str:
        return next(code for code, ks in _FLAG_TEMPLATES.items() for k in ks if k in sentence)


FLAG_OF = _FlagOf()


def _p_good(rel: dict, private: dict, aspect: str) -> float:
    q = private["quality"]
    return {"quality": q, "delivery": rel["on_time_prob"], "pricing": rel["honesty"],
            "communication": (rel["on_time_prob"] + rel["honesty"]) / 2, "documentation": (q + rel["honesty"]) / 2,
            "packaging": max(0.2, 1 - rel["damage_rate"] * 20), "after_sales": q}[aspect]


def reviews_for(v: dict, today: date, cities: list[str]) -> tuple[list[dict], list[dict]]:
    r = random.Random(f"reviews-{v['id']}")
    rel = v["private"]["reliability"]
    private = v["private"].setdefault("traits", {})
    private.setdefault("quality", round(min(0.97, max(0.2, {"excellent": 0.93, "good": 0.82, "average": 0.62, "poor": 0.4}[rel["tier"]] + r.uniform(-0.08, 0.08))), 2))
    years = today.year - v["established"]
    n = r.randint(4, 14) if years > 3 else r.randint(0, 4)
    noun = NOUN.get(v["categories"][0], "items") if v["categories"] else "items"
    out, truth = [], []
    for i in range(n):
        k = r.choices([1, 2, 3], weights=[3, 5, 2])[0]
        aspects = []
        while len(aspects) < k:
            a = r.choices(list(ASPECT_WEIGHT), weights=list(ASPECT_WEIGHT.values()))[0]
            if a not in aspects:
                aspects.append(a)
        labels = {a: (1 if r.random() < _p_good(rel, private, a) else -1) for a in aspects}
        severe = None
        if rel["tier"] == "poor" and labels.get("quality") == -1 and r.random() < 0.25:
            severe = "counterfeit"
        elif rel["tier"] == "poor" and rel["honesty"] < 0.5 and r.random() < 0.06:
            severe = "advance_lost"
        fill = dict(n=noun, d=r.choice([4, 6, 9, 12, 15, 21]), x=r.choice([6, 12, 18, 25, 40]),
                    p=r.choice([3, 5, 8, 12, 20]), q=r.choice([200, 500, 1000, 2500, 5000]), city=r.choice(cities),
                    season=r.choice(["monsoon", "winter", "summer", "year"]))
        body = []
        for a, pol in labels.items():
            sent = r.choice(T[(a, pol)]).format(**fill)
            if body and body[-1][0] != pol and r.random() < 0.5:  # real reviews contrast: "good quality. But late"
                sent = "But " + sent[0].lower() + sent[1:]
            body.append((pol, sent))
        if severe:
            body.append((-1, SEVERE[severe]))
            labels["quality" if severe == "counterfeit" else "pricing"] = -1
        mean = sum(labels.values()) / len(labels)
        closer = r.choice(CLOSERS_GOOD if mean > 0.3 else CLOSERS_BAD if mean < -0.3 else CLOSERS_MIX)
        parts = [r.choice(OPENERS).format(**fill)] + [b for _, b in body] + [closer]
        stars = 3 + 2 * mean + r.gauss(0, 0.7) - (2 if severe else 0)
        stars = max(1, min(5, round(stars)))
        text = " ".join(p for p in parts if p)
        d = today - timedelta(days=r.randint(15, 900))
        rid = f"{v['id']}-R{i + 1:02d}"
        out.append({"id": rid, "by": f"{r.choice(REVIEWERS)}, {r.choice(cities)}", "rating": stars, "date": d.isoformat(),
                    "text": text, "synthetic": True})
        flagged = sorted({FLAG_OF[b] for _, b in body if b in FLAG_OF} | ({severe} if severe else set()))
        truth.append({"id": rid, "aspects": labels, "severe": severe, "flags": flagged})
    order = sorted(range(len(out)), key=lambda j: out[j]["date"], reverse=True)
    return [out[j] for j in order], [truth[j] for j in order]


def main() -> None:
    data = json.loads(FILE.read_text(encoding="utf-8"))
    today = date.fromisoformat(data["generated_for"])
    cities = json.loads((FILE.parent / "cities.json").read_text(encoding="utf-8"))
    for v in data["vendors"]:
        v["reviews"], v["private"]["review_truth"] = reviews_for(v, today, list(cities))
    FILE.write_text(json.dumps(data, indent=1), encoding="utf-8")
    print(f"{sum(len(v['reviews']) for v in data['vendors'])} reviews for {len(data['vendors'])} vendors -> {FILE}")


if __name__ == "__main__":
    main()
