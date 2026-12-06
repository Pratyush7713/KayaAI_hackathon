"""Vendor database, geography, freight model and spec matching.

The vendor file has public and private parts. `public_vendor()` is the only view the buyer
side (our assistant, the website, MCP clients) ever gets; floor prices, negotiation behaviour
and true reliability stay with each vendor's own agent (vendor_agent.py).
"""

from __future__ import annotations

import json
import hashlib
import math
from copy import deepcopy
from functools import lru_cache
from typing import Any, Optional

from procureai.config import ROOT_DIR

MARKET = ROOT_DIR / "data" / "market"


@lru_cache(maxsize=1)
def _raw() -> dict[str, Any]:
    return json.loads((MARKET / "vendors.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def cities() -> dict[str, dict[str, Any]]:
    return json.loads((MARKET / "cities.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def freight_model() -> dict[str, Any]:
    return json.loads((MARKET / "freight_model.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def base_product_types() -> dict[str, dict[str, Any]]:
    return json.loads((MARKET / "product_types.json").read_text(encoding="utf-8"))


_merged: dict[str, Any] = {"version": None}


def _merge() -> dict[str, Any]:
    """Built-in catalogue plus product types learned at runtime (learned.py) plus vendors found online (online.py)."""
    from procureai.market import evidence, learned, online

    ver = (learned.version, online.version, evidence.version)
    if _merged["version"] != ver:
        types = {**base_product_types(), **learned.load()}
        vendors = []
        for v in _raw()["vendors"]:
            extra = [learned.listing(v, k, t) for k, t in learned.load().items() if learned.can_supply(v, k, t)]
            if extra:
                v = {**v, "products": v["products"] + extra, "categories": v["categories"] + [x["type"] for x in extra]}
            vendors.append(v)
        # real businesses found online, each represented by a simulated agent (never given listings they weren't found for)
        for v in online.load():
            if not all(p["type"] in types for p in v["products"]):
                continue
            for p in v["products"]:
                ref = float(types[p["type"]].get("reference_price") or 0)
                if p.get("price_source") in (None, "simulated") and ref and not (0.4 * ref <= p["list_price"] <= 2.5 * ref):
                    # simulated rate built on an implausible estimate (e.g. "₹1 per office chair"): rebuild it around the corrected one
                    k = (int(hashlib.sha1(v["id"].encode()).hexdigest()[:6], 16) % 30) / 100
                    lp = round(ref * (0.95 + k)) if ref >= 100 else round(ref * (0.95 + k), 2)
                    p.update(list_price=lp, floor_price=round(lp * 0.88, 2))
            extra = _related_listings(v, types)
            if extra:
                v = {**v, "products": v["products"] + extra, "categories": sorted(set(v.get("categories", [])) | {x["type"] for x in extra})}
            vendors.append(v)
        vendors = [evidence.apply(v) for v in vendors]  # ratings and reviews a manager pasted from Google, Justdial...
        _merged.update(version=ver, types=types, vendors=vendors)
    return _merged


def product_types() -> dict[str, dict[str, Any]]:
    return _merge()["types"]


def _related_listings(v: dict[str, Any], types: dict[str, Any]) -> list[dict[str, Any]]:
    """A shop we found online for one item (a furniture shop, for office chairs) is a likely source of related items of the
    same trade (plastic chairs, desks). Listed as UNCONFIRMED: whether they really stock it is only known once they're asked,
    and their simulated agent may say no."""
    have = {p["type"] for p in v["products"]}
    shops = {types[p["type"]].get("osm_shop") for p in v["products"] if p["type"] in types and types[p["type"]].get("learned")} - {None, ""}
    base = v["products"][0]
    out = []
    for k, t in types.items():
        if k in have or not t.get("learned") or t.get("domain") == "electrical" or t.get("osm_shop") not in shops:
            continue
        h = int(hashlib.sha1(f"{v['id']}|{k}".encode()).hexdigest()[:8], 16)
        ref = float(t.get("reference_price") or 1000)
        lp = round(ref * (0.95 + (h % 30) / 100)) if ref >= 100 else round(ref * (0.95 + (h % 30) / 100), 2)
        src = next((types[p["type"]]["label"] for p in v["products"] if p["type"] in types), "another item")
        out.append({**base, "sku": f"WEB-{v['id'][4:]}-{k[2:8].upper()}", "type": k, "name": t["label"], "specs": {}, "to_spec": True,
                    "unit": t.get("unit", "units"), "unit_weight_kg": t.get("unit_weight_kg") or base["unit_weight_kg"], "hsn": t.get("hsn"),
                    "gst_pct": t.get("gst_pct", 18), "stock": (h >> 8) % 600, "list_price": lp, "floor_price": round(lp * 0.88, 2),
                    "price_source": "simulated", "price_quote": None, "inferred": True, "inferred_from": src})
    return out


def vendors_private() -> list[dict[str, Any]]:
    """Full records, including private parts. Only vendor agents may use these."""
    return _merge()["vendors"]


def vendor_private(vid: str) -> Optional[dict[str, Any]]:
    return next((v for v in vendors_private() if v["id"] == vid), None)


def public_vendor(v: dict[str, Any], extra_history: Optional[list[dict]] = None) -> dict[str, Any]:
    pv = deepcopy({k: val for k, val in v.items() if k != "private"})
    for p in pv["products"]:
        p.pop("floor_price", None)
        # capacity and stock are commercially sensitive: a buyer learns them only by asking the vendor (in an RFQ or a chat)
        p.pop("supply", None)
        p.pop("stock", None)
    if extra_history:
        pv["history"] = sorted(extra_history + pv["history"], key=lambda h: h.get("placed", ""), reverse=True)
    return pv


# ── geography & freight ────────────────────────────────────────────────────

def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def road_km(vendor: dict[str, Any], dest: dict[str, Any]) -> float:
    return round(haversine_km((vendor["lat"], vendor["lon"]), (dest["lat"], dest["lon"])) * freight_model()["road_factor"])


def freight(weight_kg: float, km: float) -> dict[str, Any]:
    """Freight cost (incl. GST on transport) and transit days for one consignment."""
    m = freight_model()
    w = weight_kg * m["packaging_factor"]
    if km <= m["local"]["max_km"]:
        cost, days, mode = m["local"]["base"] + w * m["local"]["per_kg"], m["local"]["days"], "local"
    elif w >= m["ftl"]["threshold_kg"]:
        f = m["ftl"]
        trucks = math.ceil(w / f["truck_capacity_kg"])
        cost = trucks * (max(f["min_per_truck"], km * f["per_km"]) + f["loading_per_truck"])
        days, mode = math.ceil(km / f["km_per_day"]) + f["handling_days"], f"FTL x{trucks}"
    else:
        p = m["ptl"]
        cost = max(p["minimum"], w * (p["per_kg"] + km * p["per_kg_km"]))
        days, mode = math.ceil(km / p["km_per_day"]) + p["handling_days"], "PTL"
    cost *= 1 + m["gst_on_freight_pct"] / 100
    return {"cost": round(cost), "transit_days": int(days), "mode": mode, "weight_kg": round(w), "km": round(km)}


def find_city(text: str) -> Optional[str]:
    low = text.lower()
    aliases = {"bangalore": "Bengaluru", "gurgaon": "Gurugram", "bombay": "Mumbai", "madras": "Chennai",
               "calcutta": "Kolkata", "vizag": "Visakhapatnam", "cochin": "Kochi", "new delhi": "Delhi"}
    for a, c in aliases.items():
        if a in low:
            return c
    for c in sorted(cities(), key=len, reverse=True):
        if c.lower() in low:
            return c
    return None


# ── spec matching ──────────────────────────────────────────────────────────

def matches(product: dict[str, Any], ptype: str, req_specs: dict[str, Any]) -> bool:
    if product["type"] != ptype:
        return False
    rules = product_types()[ptype]["rules"]
    for k, want in req_specs.items():
        if k not in rules:
            continue
        have = product["specs"].get(k)
        if have is None:
            if product.get("to_spec"):
                continue  # found online: offered "to your specification", not verified
            return False
        rule = rules[k]
        if rule == "min" and not (isinstance(have, (int, float)) and have >= want):
            return False
        if rule == "exact" and have != want:
            return False
    return True


def best_variant(vendor: dict[str, Any], ptype: str, req_specs: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Cheapest listing of this vendor that meets every stated spec (ratings at or above requirement)."""
    ok = [p for p in vendor["products"] if matches(p, ptype, req_specs)]
    return min(ok, key=lambda p: p["list_price"]) if ok else None


def spec_text(specs: dict[str, Any]) -> str:
    u = {"voltage_v": " V", "current_a": " A", "breaking_ka": " kA", "size_sqmm": " sq mm", "kva": " kVA", "watt": " W",
         "modules": "-module", "poles": "-pole", "ways": "-way", "cores": "-core"}
    known = set(u) | {"supply", "phase", "base", "colour", "type", "colour_temp_k"}
    parts = []
    for k, v in specs.items():
        if k == "colour_temp_k":
            parts.append(f"{v} K")
        elif k in known:
            parts.append(f"{v}{u.get(k, '')}" if k not in ("supply", "phase") else str(v))
        else:  # specs the language model read for items outside the catalogue: keep the name ("CRI 80")
            name = k.replace("_", " ")
            parts.append(f"{name.upper() if len(name) <= 3 else name} {v}")
    return ", ".join(parts)


def inr(x: float) -> str:
    """Indian digit grouping: ₹1,23,45,678 (paise shown below ₹100)."""
    neg = x < 0
    x = abs(x)
    if x < 100:
        s = f"{x:,.2f}"
    else:
        n = str(int(round(x)))
        head, tail = n[:-3], n[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail]) if parts else tail
    return ("-" if neg else "") + "₹" + s
