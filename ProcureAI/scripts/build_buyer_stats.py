"""Add a buyer-base record ("public_stats") to every vendor in data/market/vendors.json.

Real vendors often have few or no written reviews, but how many businesses buy from them, and
how many come back, says a lot about trust. Marketplaces such as IndiaMART or TradeIndia show
this ("150+ buyers", "repeat buyers 60%"). The database vendors are synthetic, so these numbers
are synthetic too, generated from each vendor's hidden reliability tier with plenty of noise
(a small honest shop can have few buyers; a mediocre big one can have many), and labelled as such.

    python scripts/build_buyer_stats.py      # deterministic; safe to re-run
"""

from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "data" / "market" / "vendors.json"

# tier -> (buyers range, repeat-buyer % range)
TIER = {"excellent": ((120, 900), (52, 82)), "good": ((50, 450), (38, 66)), "average": ((15, 220), (22, 50)), "poor": ((4, 90), (6, 32))}


def main() -> None:
    data = json.loads(FILE.read_text(encoding="utf-8"))
    for v in data["vendors"]:
        r = random.Random(f"buyers-{v['id']}")
        (b_lo, b_hi), (rp_lo, rp_hi) = TIER.get(v["private"]["reliability"]["tier"], TIER["average"])
        size = {"manufacturer": 1.4, "distributor": 1.6, "wholesaler": 1.2}.get(v["type"], 0.8) * min(1.5, 0.5 + (v.get("employees") or 10) / 40)
        buyers = max(2, int(r.uniform(b_lo, b_hi) * size))
        repeat = round(min(90, max(3, r.uniform(rp_lo, rp_hi) + r.gauss(0, 6))))
        orders = int(buyers * (1 + repeat / 100 * r.uniform(1.5, 4)))
        v["public_stats"] = {"buyers": buyers, "repeat_buyer_pct": repeat, "orders_12m": orders, "since_years": None,
                             "source": "synthetic marketplace listing (demo data)", "synthetic": True}
    FILE.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"public_stats written for {len(data['vendors'])} vendors")


if __name__ == "__main__":
    main()
