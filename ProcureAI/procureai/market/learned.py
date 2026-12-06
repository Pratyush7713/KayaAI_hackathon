"""Items KayaAI has learned about beyond the built-in catalogue.

When someone asks for something the vendor database has no product type for (say, "1000 bulbs"),
the local LLM works out what it is: name, unit, HSN code, GST rate, a typical unit weight and a
typical Indian market price, and which of our existing categories it is related to. That becomes
a *learned product type*, saved in `storage/market/learned_types.json` and remembered from then on.

Vendors already trading in a related category (e.g. lighting dealers for bulbs) are treated as
able to source the item on order. Their listing is synthetic, like the rest of the vendor
database: list price and private floor price are simulated around the AI's estimated market
price, which is labelled as an estimate everywhere it is shown. Items outside our vendors' trade
(e.g. furniture) get no suppliers: KayaAI says so instead of inventing any.
"""

from __future__ import annotations

import json
import re
import threading
from typing import Any, Optional

from procureai.config import ROOT_DIR
from procureai.market.voice import rng_for

NOT_ALIAS = re.compile(r"(?i)(yes|yeah|yep|no|nope|ok|okay|sure|any|none|proceed|go ahead|approve[d]?|confirm(ed)?|cancel)[\s.!]*")
FILE = ROOT_DIR / "storage" / "market" / "learned_types.json"
_LOCK = threading.Lock()
_cache: Optional[dict[str, dict[str, Any]]] = None
version = 0


def load() -> dict[str, dict[str, Any]]:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
        except Exception:
            _cache = {}
        for t in _cache.values():  # repair estimates saved before the price sanity check existed (e.g. office chair at ₹1)
            furniture = (t.get("category", "").lower() in ("furniture", "seating", "chairs") or t.get("osm_shop") in ("furniture", "office_supplies")
                         or str(t.get("hsn", "")).startswith("940"))
            floor = 300.0 if furniture else 20.0 if t.get("domain") != "electrical" else 5.0
            if float(t.get("reference_price") or 0) < floor or (furniture and float(t.get("reference_price") or 0) == 1000.0
                                                                    and "rough default" in t.get("source", "")):
                t["reference_price"] = 4000.0 if furniture else 1000.0 if t.get("domain") != "electrical" else 300.0
                t["source"] = "Identified by the local AI model; its price estimate was implausible, so a rough default is used. HSN and GST are estimates"
    return _cache


def _save() -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(load(), indent=1), encoding="utf-8")


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "item"


def register(info: dict[str, Any], base_types: dict[str, Any]) -> str:
    """Store a learned product type from validated LLM output. Returns its key."""
    global version
    key = "x_" + slug(info["name"])
    with _LOCK:
        types = load()
        # an alias must name a thing: never "yes", "ok", "any" (a reply the model mistook for an item)
        info["aliases"] = [a for a in info.get("aliases", []) if a and len(a.strip()) > 2 and not NOT_ALIAS.fullmatch(a.strip())]
        names = {a.lower() for a in info.get("aliases", []) + [info["name"]] if a}
        name = info["name"].lower().strip()
        sing = lambda x: x[:-1] if x.endswith("s") and not x.endswith("ss") else x
        # the same item only if the NAME matches ("LED bulb" after "bulb"), not because both share a broad word:
        # "Plastic chair" is not "Office chair" just because both are called "chair"
        same = next((k for k, t in types.items() if sing(name) in {sing(a) for a in t["aliases"] + [t["label"].lower()]}), None)
        key = same or key
        if not same:  # a broad word another item already uses stays with it (it means "ask which kind")
            used = {sing(a) for t in types.values() for a in t["aliases"] + [t["label"].lower()]}
            info["aliases"] = [a for a in info.get("aliases", []) if sing(a.lower()) not in used]
        if key in types:
            for a in info.get("aliases", []):
                if a not in types[key]["aliases"]:
                    types[key]["aliases"].append(a)
        else:
            types[key] = {
                "label": info["name"][:1].upper() + info["name"][1:], "unit": info["unit"], "hsn": info["hsn"], "gst_pct": info["gst_pct"],
                "aliases": sorted({a.lower() for a in info.get("aliases", []) + [info["name"]] if a}), "rules": {},
                "learned": True, "domain": info["domain"], "related": [r for r in info.get("related", []) if r in base_types],
                "reference_price": info["typical_price_inr"], "unit_weight_kg": info["unit_weight_kg"],
                "spec_hints": info.get("spec_hints", [])[:5], "source": "Identified by the local AI model; price, HSN and GST are estimates",
                "osm_shop": info.get("osm_shop"), "search_terms": info.get("search_terms"),
            }
        _save()
        version += 1
    return key


def can_supply(v: dict[str, Any], key: str, t: dict[str, Any]) -> bool:
    """Our vendors are electrical businesses; only they can source an electrical item, mostly when they
    already sell something related."""
    if t["domain"] != "electrical":
        return False
    r = rng_for(v["id"], key, "supplies")
    related = set(t["related"]) & set(v["categories"])
    if related:
        return r.random() < 0.85
    return v["type"] in ("distributor", "dealer") and r.random() < 0.3


def listing(v: dict[str, Any], key: str, t: dict[str, Any]) -> dict[str, Any]:
    r = rng_for(v["id"], key, "listing")
    ref = float(t["reference_price"])
    mult = {"manufacturer": (0.88, 1.12), "distributor": (0.95, 1.22), "dealer": (1.02, 1.32)}[v["type"]]
    lp = ref * r.uniform(*mult)
    lp = round(lp, 2) if lp < 100 else float(round(lp))
    stock = 0 if v["type"] == "manufacturer" and r.random() < 0.5 else int(r.choice([0, 1, 1, 2, 4]) * r.randint(150, 2500))
    brand = v["name"].split()[0]
    return {
        "sku": f"{brand[:4].upper()}-{key[2:8].upper()}-SRC", "type": key, "name": t["label"], "brand": None, "specs": {},
        "unit": t["unit"], "unit_weight_kg": t["unit_weight_kg"], "hsn": t["hsn"], "gst_pct": t["gst_pct"], "stock": stock,
        "list_price": lp, "floor_price": round(lp * r.uniform(0.78, 0.9), 2), "moq": r.choice([10, 25, 50, 100]),
        "bulk_tiers": [{"min_qty": 500, "discount_pct": 2}, {"min_qty": 5000, "discount_pct": 5}, {"min_qty": 25000, "discount_pct": 8}],
        "dispatch_days": r.randint(2, 5),
        "supply": {"kind": "production" if v["type"] == "manufacturer" else "restock", "per_month": r.randint(3000, 30000), "start_lag_days": r.randint(4, 12)},
        "warranty_months": r.choice([6, 12, 12, 24]), "sourced": True, "learned": True,
    }


def reset_cache() -> None:
    global _cache, version
    _cache = None
    version += 1
