"""Build the KayaAI vendor marketplace dataset (data/market/*.json).

Everything here is SYNTHETIC except geography:
  * Cities and coordinates are real Indian cities (approximate city-centre lat/lon).
  * Freight parameters follow typical 2024 Indian road-freight levels (see freight_model.json notes).
  * Vendor companies, people, reviews and order history are fictional. Names are invented
    syllable combinations; any resemblance to a real business is coincidental.

Each vendor record has a PUBLIC part (what a buyer can know: catalogue, list prices, stock,
certifications, reviews, past orders with us) and a PRIVATE part used only by that vendor's own
agent (floor prices, negotiation behaviour, true delivery reliability).

    python scripts/build_vendor_db.py           # deterministic (seed 7)
"""

from __future__ import annotations

import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "market"
RNG = random.Random(7)

# ── Real geography ─────────────────────────────────────────────────────────
CITIES = {
    "Delhi": ("Delhi", 28.6139, 77.2090), "Noida": ("Uttar Pradesh", 28.5355, 77.3910),
    "Gurugram": ("Haryana", 28.4595, 77.0266), "Faridabad": ("Haryana", 28.4089, 77.3178),
    "Mumbai": ("Maharashtra", 19.0760, 72.8777), "Pune": ("Maharashtra", 18.5204, 73.8567),
    "Nashik": ("Maharashtra", 19.9975, 73.7898), "Aurangabad": ("Maharashtra", 19.8762, 75.3433),
    "Nagpur": ("Maharashtra", 21.1458, 79.0882), "Ahmedabad": ("Gujarat", 23.0225, 72.5714),
    "Vadodara": ("Gujarat", 22.3072, 73.1812), "Surat": ("Gujarat", 21.1702, 72.8311),
    "Rajkot": ("Gujarat", 22.3039, 70.8022), "Bengaluru": ("Karnataka", 12.9716, 77.5946),
    "Hosur": ("Tamil Nadu", 12.7409, 77.8253), "Chennai": ("Tamil Nadu", 13.0827, 80.2707),
    "Coimbatore": ("Tamil Nadu", 11.0168, 76.9558), "Hyderabad": ("Telangana", 17.3850, 78.4867),
    "Visakhapatnam": ("Andhra Pradesh", 17.6868, 83.2185), "Kochi": ("Kerala", 9.9312, 76.2673),
    "Kolkata": ("West Bengal", 22.5726, 88.3639), "Bhubaneswar": ("Odisha", 20.2961, 85.8245),
    "Guwahati": ("Assam", 26.1445, 91.7362), "Patna": ("Bihar", 25.5941, 85.1376),
    "Lucknow": ("Uttar Pradesh", 26.8467, 80.9462), "Kanpur": ("Uttar Pradesh", 26.4499, 80.3319),
    "Jaipur": ("Rajasthan", 26.9124, 75.7873), "Indore": ("Madhya Pradesh", 22.7196, 75.8577),
    "Bhopal": ("Madhya Pradesh", 23.2599, 77.4126), "Ludhiana": ("Punjab", 30.9010, 75.8573),
    "Chandigarh": ("Chandigarh", 30.7333, 76.7794), "Baddi": ("Himachal Pradesh", 30.9578, 76.7914),
    "Haridwar": ("Uttarakhand", 29.9457, 78.1642),
}
# Industrial clusters get more vendors.
CITY_WEIGHT = {"Delhi": 5, "Noida": 4, "Mumbai": 5, "Pune": 4, "Ahmedabad": 4, "Bengaluru": 4, "Chennai": 4,
               "Hyderabad": 3, "Kolkata": 3, "Baddi": 2, "Haridwar": 2, "Vadodara": 2, "Coimbatore": 2,
               "Faridabad": 3, "Gurugram": 2, "Rajkot": 2, "Hosur": 2, "Indore": 2, "Jaipur": 2, "Ludhiana": 2}

FREIGHT_MODEL = {
    "notes": [
        "Road distance = great-circle distance x 1.25 (typical Indian road circuity).",
        "Part-truck-load (PTL, < 5 t): Rs 2.50/kg handling + Rs 0.006/kg/km, minimum Rs 1,200 per consignment.",
        "Full-truck-load (FTL, >= 5 t): Rs 55 per km per 9 t truck, minimum Rs 8,000 per truck, + Rs 1,500 loading.",
        "Local (< 60 km): Rs 900 + Rs 1.5/kg.",
        "Transit: FTL ~450 km/day, PTL ~300 km/day, plus 1-2 days handling.",
        "Levels reflect typical 2024 Indian road-freight rates (diesel ~Rs 90/L). Edit this file to recalibrate.",
        "GST on goods transport (GTA, 5%) is included in the freight figure.",
    ],
    "road_factor": 1.25,
    "packaging_factor": 1.08,
    "ptl": {"per_kg": 2.5, "per_kg_km": 0.006, "minimum": 1200, "km_per_day": 300, "handling_days": 2},
    "ftl": {"threshold_kg": 5000, "truck_capacity_kg": 9000, "per_km": 55, "min_per_truck": 8000, "loading_per_truck": 1500, "km_per_day": 450, "handling_days": 1},
    "local": {"max_km": 60, "base": 900, "per_kg": 1.5, "days": 1},
    "gst_on_freight_pct": 5,
}

# ── Product catalogue (realistic Indian price levels, INR ex-GST) ─────────
# Each variant: specs, unit, weight kg, base list price.
PRODUCT_TYPES = {
    "switch_board": {
        "label": "Modular switch board", "unit": "units", "hsn": "8536", "gst_pct": 18,
        "aliases": ["switch board", "switchboard", "switch-board", "switch panel", "switch plate"],
        "rules": {"voltage_v": "min", "current_a": "min", "supply": "exact", "modules": "min"},
        "variants": [
            ({"supply": "AC", "voltage_v": 240, "current_a": 6, "modules": 4}, 0.35, 320),
            ({"supply": "AC", "voltage_v": 240, "current_a": 6, "modules": 8}, 0.55, 540),
            ({"supply": "AC", "voltage_v": 240, "current_a": 16, "modules": 6}, 0.5, 690),
            ({"supply": "DC", "voltage_v": 12, "current_a": 5, "modules": 4}, 0.4, 480),
            ({"supply": "DC", "voltage_v": 24, "current_a": 5, "modules": 4}, 0.42, 560),
            ({"supply": "DC", "voltage_v": 24, "current_a": 10, "modules": 6}, 0.5, 780),
            ({"supply": "DC", "voltage_v": 48, "current_a": 10, "modules": 6}, 0.55, 940),
        ],
    },
    "switch": {
        "label": "Modular switch", "unit": "units", "hsn": "8536", "gst_pct": 18,
        "aliases": ["modular switch", "switch", "switches"],
        "rules": {"voltage_v": "min", "current_a": "min", "supply": "exact"},
        "variants": [
            ({"supply": "AC", "voltage_v": 240, "current_a": 6}, 0.05, 48),
            ({"supply": "AC", "voltage_v": 240, "current_a": 16}, 0.06, 95),
            ({"supply": "AC", "voltage_v": 240, "current_a": 20}, 0.07, 140),
            ({"supply": "DC", "voltage_v": 24, "current_a": 5}, 0.05, 85),
        ],
    },
    "mcb": {
        "label": "MCB", "unit": "units", "hsn": "8536", "gst_pct": 18,
        "aliases": ["mcb", "mcbs", "miniature circuit breaker"],
        "rules": {"current_a": "exact", "poles": "exact", "breaking_ka": "min", "voltage_v": "min"},
        "variants": [
            ({"voltage_v": 240, "current_a": a, "poles": p, "breaking_ka": 10}, 0.12 * p, round(150 * p + a * 2.2 * p))
            for a in (6, 16, 32, 63) for p in (1, 4)
        ],
    },
    "mccb": {
        "label": "MCCB", "unit": "units", "hsn": "8536", "gst_pct": 18,
        "aliases": ["mccb", "mccbs", "moulded case circuit breaker"],
        "rules": {"current_a": "exact", "poles": "exact", "breaking_ka": "min", "voltage_v": "min"},
        "variants": [
            ({"voltage_v": 415, "current_a": a, "poles": p, "breaking_ka": ka}, round(1.2 + a / 90 * (p / 3), 1), round((2600 + a * 38) * (1.25 if p == 4 else 1) * (1 + (ka - 25) / 60)))
            for a in (100, 250, 400) for p in (3, 4) for ka in (25, 36)
        ],
    },
    "distribution_board": {
        "label": "Distribution board", "unit": "units", "hsn": "8537", "gst_pct": 18,
        "aliases": ["distribution board", "db box", "distribution boards"],
        "rules": {"ways": "min", "phase": "exact"},
        "variants": [
            ({"phase": "SPN", "ways": 8}, 3.0, 1450), ({"phase": "SPN", "ways": 12}, 4.0, 1950),
            ({"phase": "TPN", "ways": 8}, 6.5, 3900), ({"phase": "TPN", "ways": 12}, 8.5, 5600),
        ],
    },
    "cable": {
        "label": "Copper armoured cable", "unit": "m", "hsn": "8544", "gst_pct": 18,
        "aliases": ["cable", "cables", "copper cable", "armoured cable"],
        "rules": {"size_sqmm": "exact", "cores": "exact"},
        "variants": [
            ({"cores": 4, "size_sqmm": s}, w, p)
            for s, w, p in ((16, 1.1, 420), (25, 1.6, 640), (50, 2.9, 1180), (95, 5.2, 2150), (240, 12.0, 5200))
        ],
    },
    "led_panel": {
        "label": "LED panel light", "unit": "units", "hsn": "9405", "gst_pct": 12,
        "aliases": ["led panel", "led panels", "panel light", "led light", "led lights"],
        "rules": {"watt": "exact"},
        "variants": [({"watt": 18}, 1.0, 520), ({"watt": 36}, 1.8, 980), ({"watt": 45}, 2.3, 1350)],
    },
    "ups": {
        "label": "Online UPS", "unit": "units", "hsn": "8504", "gst_pct": 18,
        "aliases": ["ups", "online ups", "ups system"],
        "rules": {"kva": "min"},
        "variants": [({"kva": k}, w, p) for k, w, p in ((10, 95, 165000), (20, 160, 285000), (60, 420, 760000), (120, 780, 1420000))],
    },
}

# Vendor archetypes: what share of the catalogue they carry and how they behave.
ARCHETYPES = {
    "manufacturer": {"n": 18, "types": (1, 2), "variants": (3, 6), "price": (0.90, 1.00), "stock": (2000, 15000), "capacity": (8000, 26000)},
    "distributor": {"n": 34, "types": (2, 4), "variants": (2, 5), "price": (0.98, 1.08), "stock": (800, 14000), "capacity": (1500, 6000)},
    "dealer": {"n": 26, "types": (1, 3), "variants": (1, 4), "price": (1.04, 1.16), "stock": (100, 2500), "capacity": (300, 1500)},
}
STOCK_SCALE = {"switch_board": 1.0, "switch": 4.0, "mcb": 1.2, "mccb": 0.05, "distribution_board": 0.08, "cable": 1.5, "led_panel": 0.6, "ups": 0.002}

PREFIX = ["Vol", "Amp", "Kav", "Narm", "Lumi", "Tez", "Shakt", "Urj", "Prak", "Dhruv", "Ved", "Oja", "Rudr", "Agn", "Vay",
          "Tar", "Neel", "Sury", "Ind", "Jyot", "Meh", "Sarv", "Kir", "Dyut", "Pav", "Arc", "Ohm", "Watt", "Sparc", "Elec"]
SUFFIX = ["tek", "ora", "lux", "ion", "trix", "aro", "itra", "onix", "ova", "ana", "ix", "amo", "esh", "ura", "vik"]
KIND = {"manufacturer": ["Switchgear Industries", "Electricals Mfg", "Power Products", "Electro Industries", "Controls Mfg"],
        "distributor": ["Electrical Distributors", "Power Solutions", "Electric Supply Co", "Trading Corp", "Electro Distributors"],
        "dealer": ["Electricals", "Electric Traders", "Enterprises", "Electric Stores", "Agencies"]}
FIRST = ["Rahul", "Priya", "Amit", "Sneha", "Vikram", "Anjali", "Suresh", "Kavita", "Manoj", "Deepa", "Arjun", "Pooja",
         "Rakesh", "Neha", "Sanjay", "Meera", "Ajay", "Ritu", "Karthik", "Lakshmi", "Imran", "Farah", "Gurpreet", "Simran"]
LAST = ["Sharma", "Patel", "Iyer", "Reddy", "Nair", "Gupta", "Joshi", "Menon", "Singh", "Rao", "Shah", "Kulkarni",
        "Banerjee", "Das", "Khan", "Verma", "Pillai", "Chopra", "Mehta", "Desai"]
REVIEWERS = ["EPC contractor", "Data-centre builder", "Hospital project team", "Metro rail subcontractor", "Industrial plant owner",
             "Facility management firm", "Commercial tower developer", "Solar EPC firm", "Warehouse developer", "Telecom infra contractor"]

TODAY = date(2026, 12, 1)  # dataset reference date; history is dated before this


def slug(s: str) -> str:
    return "".join(c.lower() for c in s if c.isalnum())


def pick_name(used: set[str], kind: str) -> str:
    while True:
        n = f"{RNG.choice(PREFIX)}{RNG.choice(SUFFIX)} {RNG.choice(KIND[kind])}"
        if n not in used:
            used.add(n)
            return n


def reliability_profile(kind: str) -> dict:
    tier = RNG.choices(["excellent", "good", "average", "poor"], weights=[3, 5, 3, 1.4])[0]
    p = {"excellent": (0.92, (1, 3), 0.95, 0.002), "good": (0.8, (2, 5), 0.8, 0.005),
         "average": (0.6, (3, 9), 0.6, 0.012), "poor": (0.35, (5, 18), 0.35, 0.03)}[tier]
    return {"tier": tier, "on_time_prob": p[0], "delay_days": list(p[1]), "honesty": p[2], "damage_rate": p[3]}


def negotiation_profile(kind: str) -> dict:
    style = RNG.choices(["firm", "moderate", "flexible"], weights=[3, 5, 3])[0]
    return {
        "style": style,
        "opening_markup_pct": round(RNG.uniform(*{"firm": (1, 4), "moderate": (3, 8), "flexible": (6, 12)}[style]), 1),
        "concession": {"firm": 0.25, "moderate": 0.4, "flexible": 0.55}[style],
        "max_rounds": {"firm": 2, "moderate": 3, "flexible": 4}[style],
        "quote_delay_days": [round(RNG.uniform(0.3, 1.2), 1), round(RNG.uniform(1.5, 4.0), 1)],
        "reply_delay_days": [0.1, round(RNG.uniform(0.4, 1.0), 1)],
        "no_response_prob": round(RNG.choice([0, 0, 0, 0.05, 0.1, 0.2]), 2),
        "freight_flex": RNG.choice(["never", "partial", "full"]),
    }


def reviews_for(rel: dict, years: int) -> list[dict]:
    n = RNG.randint(2, 9) if years > 3 else RNG.randint(0, 3)
    good = {"excellent": 4.6, "good": 4.1, "average": 3.4, "poor": 2.4}[rel["tier"]]
    out = []
    for _ in range(n):
        r = max(1, min(5, round(RNG.gauss(good, 0.6))))
        late = RNG.random() > rel["on_time_prob"]
        if r >= 4:
            text = RNG.choice(["Delivered on schedule, documentation complete.", "Good pricing on bulk order and responsive sales team.",
                               "Material matched the datasheet; test certificates provided.", "Reliable for repeat orders, clean invoicing."])
        elif r == 3:
            text = RNG.choice(["Product fine but dispatch was a few days late.", "Pricing OK; follow-up needed for test certificates.",
                               "Average experience, partial dispatch without notice."])
        else:
            text = RNG.choice(["Committed date missed by over a week, poor communication.", "Several units damaged in transit, replacement slow.",
                               "Invoice did not match PO, took weeks to resolve."])
        if late and r >= 4:
            text += " One delivery slipped slightly."
        d = TODAY - timedelta(days=RNG.randint(20, 900))
        out.append({"by": f"{RNG.choice(REVIEWERS)}, {RNG.choice(list(CITIES))}", "rating": r, "date": d.isoformat(), "text": text, "synthetic": True})
    return sorted(out, key=lambda x: x["date"], reverse=True)


def history_for(rel: dict, products: list[dict]) -> list[dict]:
    n = RNG.choice([0, 0, 1, 2, 3, 4, 5, 6])
    out = []
    for i in range(n):
        prod = RNG.choice(products)
        placed = TODAY - timedelta(days=RNG.randint(40, 700))
        promised = placed + timedelta(days=RNG.randint(7, 40))
        delay = 0 if RNG.random() < rel["on_time_prob"] else RNG.randint(*rel["delay_days"])
        delivered = promised + timedelta(days=delay)
        issue = None
        if RNG.random() < rel["damage_rate"] * 25:
            issue = f"{RNG.randint(1, 4)}% units damaged in transit, replaced"
        out.append({
            "order_ref": f"PO-{placed.year}-{RNG.randint(100, 999)}", "placed": placed.isoformat(), "product": prod["name"],
            "qty": max(10, int(prod["stock"] * RNG.uniform(0.05, 0.4))), "promised": promised.isoformat(),
            "delivered": delivered.isoformat(), "delay_days": delay, "issue": issue,
        })
    return sorted(out, key=lambda x: x["placed"], reverse=True)


def build() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    used: set[str] = set()
    cities = list(CITIES)
    weights = [CITY_WEIGHT.get(c, 1) for c in cities]
    vendors = []
    n = 0
    manufacturers_by_type: dict[str, list[str]] = {}
    for kind, a in ARCHETYPES.items():
        for _ in range(a["n"]):
            n += 1
            vid = f"VND-{n:03d}"
            city = RNG.choices(cities, weights)[0]
            state, lat, lon = CITIES[city]
            name = pick_name(used, kind)
            years = RNG.randint(1, 35) if kind != "dealer" else RNG.randint(1, 20)
            rel = reliability_profile(kind)
            k_types = RNG.randint(*a["types"])
            # make sure switch boards (the demo product) are widely available
            pool = list(PRODUCT_TYPES)
            types = RNG.sample(pool, k_types)
            if RNG.random() < 0.45 and "switch_board" not in types:
                types[0] = "switch_board"
            price_mult = RNG.uniform(*a["price"])
            products = []
            for t in types:
                pt = PRODUCT_TYPES[t]
                variants = RNG.sample(pt["variants"], min(len(pt["variants"]), RNG.randint(*a["variants"])))
                for specs, weight, base in variants:
                    lst = round(base * price_mult * RNG.uniform(0.96, 1.05), 2 if base < 100 else 0)
                    floor = round(lst * RNG.uniform(0.80, 0.92), 2 if base < 100 else 0)
                    stock = int(RNG.uniform(*a["stock"]) * STOCK_SCALE[t])
                    cap = int(RNG.uniform(*a["capacity"]) * STOCK_SCALE[t])
                    sku = f"{slug(name)[:4].upper()}-{t[:3].upper()}-{'-'.join(str(v) for v in specs.values())}"
                    prod = {
                        "sku": sku, "type": t, "name": f"{pt['label']} " + ", ".join(f"{v}{_unit(k)}" for k, v in specs.items()),
                        "brand": name.split()[0] if kind == "manufacturer" else None,
                        "specs": specs, "unit": pt["unit"], "unit_weight_kg": weight, "hsn": pt["hsn"], "gst_pct": pt["gst_pct"],
                        "stock": max(0, stock if RNG.random() > 0.12 else 0), "list_price": lst, "floor_price": floor,
                        "moq": RNG.choice([1, 1, 10, 50, 100]) if kind != "manufacturer" else RNG.choice([100, 250, 500]),
                        "bulk_tiers": [{"min_qty": 500, "discount_pct": 2}, {"min_qty": 5000, "discount_pct": 5}, {"min_qty": 25000, "discount_pct": 8}],
                        "dispatch_days": RNG.randint(1, 3),
                        "supply": {"kind": "production" if kind == "manufacturer" else "restock", "per_month": max(1, cap), "start_lag_days": RNG.randint(7, 21) if kind == "manufacturer" else RNG.randint(5, 14)},
                        "warranty_months": RNG.choice([12, 18, 24, 36]),
                    }
                    products.append(prod)
                    if kind == "manufacturer":
                        manufacturers_by_type.setdefault(t, []).append(name.split()[0])
            certs = []
            if kind == "manufacturer" or RNG.random() < 0.5:
                certs.append("ISO 9001:2015")
            if kind == "manufacturer" and RNG.random() < 0.8:
                certs.append("BIS licence (IS/IEC 60947 / IS 3854)")
            if RNG.random() < 0.3:
                certs.append("ISO 14001:2015")
            flags = []
            if rel["tier"] == "poor" and RNG.random() < 0.5:
                flags.append(RNG.choice(["Payment dispute with a buyer (2025), settled", "Two quality rejections in last 12 months", "GST return filing irregular in 2025"]))
            first, last = RNG.choice(FIRST), RNG.choice(LAST)
            vendors.append({
                "id": vid, "name": name, "type": kind, "city": city, "state": state, "lat": lat, "lon": lon,
                "established": TODAY.year - years, "employees": RNG.choice([8, 15, 30, 60, 120, 250, 600]) if kind != "dealer" else RNG.choice([4, 6, 10, 18]),
                "gst_verified": RNG.random() > (0.03 if kind != "dealer" else 0.12),
                "certifications": certs,
                "contact": {"person": f"{first} {last}", "email": f"sales@{slug(name)[:14]}.example", "phone": "+91-00000-" + str(10000 + n)},
                "payment_terms": RNG.choice(["30 days credit", "45 days credit", "50% advance, 50% before dispatch", "100% against delivery", "30% advance, 70% on delivery"]),
                "categories": sorted(set(p["type"] for p in products)),
                "products": products,
                "reviews": reviews_for(rel, years),
                "history": history_for(rel, products),
                "flags": flags,
                "blacklisted": False,
                "private": {"negotiation": negotiation_profile(kind), "reliability": rel},
                "synthetic": True,
            })
    # A couple of clearly risky records so trust screening has something to catch.
    vendors[-1]["blacklisted"] = True
    vendors[-1]["flags"].append("Blacklisted by our organisation in 2025: supplied counterfeit-branded MCBs")
    vendors[-2]["gst_verified"] = False

    (OUT / "vendors.json").write_text(json.dumps({"generated_for": TODAY.isoformat(), "synthetic": True, "vendors": vendors}, indent=1), encoding="utf-8")
    (OUT / "cities.json").write_text(json.dumps({c: {"state": s, "lat": la, "lon": lo} for c, (s, la, lo) in CITIES.items()}, indent=1), encoding="utf-8")
    (OUT / "freight_model.json").write_text(json.dumps(FREIGHT_MODEL, indent=1), encoding="utf-8")
    pt_out = {k: {kk: vv for kk, vv in v.items() if kk != "variants"} for k, v in PRODUCT_TYPES.items()}
    (OUT / "product_types.json").write_text(json.dumps(pt_out, indent=1), encoding="utf-8")
    print(f"{len(vendors)} vendors, {sum(len(v['products']) for v in vendors)} product listings in {len(CITIES)} cities -> {OUT}")


def _unit(k: str) -> str:
    return {"voltage_v": "V", "current_a": "A", "breaking_ka": "kA", "size_sqmm": "sqmm", "kva": "kVA", "watt": "W",
            "modules": "M", "poles": "P", "ways": "-way", "cores": "C", "supply": "", "phase": ""}.get(k, "")


if __name__ == "__main__":
    build()
