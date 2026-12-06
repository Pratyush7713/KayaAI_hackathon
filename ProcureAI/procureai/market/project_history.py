"""Orders placed for each project BEFORE KayaAI, linked from the vendors' order history.

The vendor database already carries each vendor's past orders with us (synthetic demo data: product, quantity, placed,
promised and delivered dates, delay, issues). Those rows are what the vendor ratings and trust scores are computed from.
They don't say which site they were for, so this module links each row to the project it most plausibly served:

- the order was placed while the project was running (between its start and planned finish), and
- the vendor is within 700 km of the site; if several projects qualify, the nearest site wins;
- a project takes rows (nearest vendors first) only up to half of the spend in its project record (roughly the
  materials share), so the orders shown never add up to more than the project has spent.

Rows that fit no project stay unlinked. The price is the vendor's list price for that product (or the catalogue average
for its type) plus 18% GST, marked as an estimate because the history rows carry no price. Nothing is invented beyond
that: every vendor, product, quantity and date comes from the history row it cites (vendor id + order reference), and
because the same rows drive the ratings, a project's past deliveries and its vendors' ratings always agree.
"""

from __future__ import annotations

from statistics import median
from typing import Any, Optional

from procureai.market import db, projects

MAX_KM = 700
MATERIALS_SHARE = 0.5
SOURCE = "Vendor order history (synthetic demo data, data/market/vendors.json)"


def _price(v: dict[str, Any], product: str) -> tuple[Optional[float], str]:
    p = next((x for x in v["products"] if x["name"].lower() == product.lower()), None)
    if p:
        return float(p["list_price"]), "vendor list price"
    words = set(product.lower().split())
    best = max(v["products"], key=lambda x: len(words & set(x["name"].lower().split())), default=None)
    if best and len(words & set(best["name"].lower().split())) >= 2:
        same = [x["list_price"] for w in db.vendors_private() for x in w["products"] if x["type"] == best["type"]]
        return float(median(same)), "typical price for this item type"
    return None, "no price on record"


def links() -> dict[str, list[dict[str, Any]]]:
    """project id -> its earlier orders, newest first."""
    out: dict[str, list[dict[str, Any]]] = {}
    sites = [p for p in projects.all_projects() if p["status"] != "Planned"]
    for v in db.vendors_private():
        if v.get("online"):
            continue
        for h in v.get("history", []):
            best = None
            for p in sites:
                if not (p["start"] <= h["placed"] <= p["end"]):
                    continue
                km = db.haversine_km((v["lat"], v["lon"]), (p["lat"], p["lon"]))
                if km <= MAX_KM and (best is None or km < best[0]):
                    best = (km, p)
            if not best:
                continue
            unit, basis = _price(v, h["product"])
            delay = int(h.get("delay_days") or 0)
            early = int(h.get("early_days") or 0)
            out.setdefault(best[1]["id"], []).append({
                "ref": h["order_ref"], "vendor_id": v["id"], "vendor_name": v["name"], "vendor_city": v["city"], "km": round(best[0]),
                "product": h["product"], "quantity": h["qty"], "unit_price": unit, "price_basis": basis,
                "value_incl_gst": round(unit * h["qty"] * 1.18) if unit else None,
                "placed": h["placed"], "promised": h["promised"], "delivered": h["delivered"], "delay_days": delay, "early_days": early,
                "on_time": delay == 0, "issue": h.get("issue"), "source": SOURCE, "cites": f"{v['id']} · {h['order_ref']}",
            })
    for pid, rows in out.items():
        cap = MATERIALS_SHARE * (projects.get(pid).get("spent_inr") or 0)
        keep, total = [], 0
        for r in sorted(rows, key=lambda r: (r["km"], r["placed"])):
            if total + (r["value_incl_gst"] or 0) <= cap:
                keep.append(r)
                total += r["value_incl_gst"] or 0
        out[pid] = sorted(keep, key=lambda r: r["placed"], reverse=True)
    return {k: v for k, v in out.items() if v}


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"orders": 0}
    vendors: dict[str, dict[str, Any]] = {}
    for r in rows:
        x = vendors.setdefault(r["vendor_id"], {"vendor_id": r["vendor_id"], "vendor_name": r["vendor_name"], "city": r["vendor_city"],
                                                 "orders": 0, "value": 0, "late": 0, "issues": 0, "items": set()})
        x["orders"] += 1
        x["value"] += r["value_incl_gst"] or 0
        x["late"] += r["delay_days"] > 0
        x["issues"] += bool(r["issue"])
        x["items"].add(r["product"])
    for x in vendors.values():
        x["items"] = sorted(x["items"])
    late = [r for r in rows if r["delay_days"] > 0]
    return {"orders": len(rows), "value_incl_gst": sum(r["value_incl_gst"] or 0 for r in rows),
            "priced_all": all(r["unit_price"] for r in rows), "on_time": sum(r["on_time"] for r in rows), "late": len(late),
            "avg_delay_when_late": round(sum(r["delay_days"] for r in late) / len(late), 1) if late else 0,
            "issues": sum(bool(r["issue"]) for r in rows), "first": min(r["placed"] for r in rows), "last": max(r["delivered"] for r in rows),
            "vendors": sorted(vendors.values(), key=lambda x: -x["value"]), "source": SOURCE}
