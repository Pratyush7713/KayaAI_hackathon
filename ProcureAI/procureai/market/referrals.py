"""Word of mouth: find and vet new suppliers through vendors we already buy from.

How a buyer does it in real life, and how KayaAI simulates it:
  1. Ask a vendor we have a good relationship with for a supplier of something *outside their own
     trade* (ask the switch dealer about chairs, never about switches: that would be asking them to
     send business to a competitor and would hurt the relationship). Helping us also deepens the
     relationship, which counts in that vendor's own trust.
  2. Ask the referrer about the supplier they named: on-time delivery, behaviour, product quality,
     whether they are a registered / authorised dealer, and for a customer we can talk to.
  3. Talk to those customers.
  4. Turn every answer into a reference score; references become a trust factor of the new supplier.

What is real and what is simulated:
  * The businesses recommended are REAL: they come from OpenStreetMap or from suppliers found online.
  * Every conversation is SIMULATED, and so are the people in it (the referrer's contact person and
    the customers). Customers are described generically ("admin head at a CA firm in Andheri"): no
    company names, phone numbers or e-mails are invented, and no real person or business is contacted.
  * What referrers and customers say follows the supplier's hidden simulated reliability, with noise
    and with the referrer's bias (a friend praises more than a customer does), so references are useful
    but not perfect, as in real life. The same hidden reliability drives that supplier's simulated
    deliveries later, so a good reference usually, not always, means good deliveries.
"""

from __future__ import annotations

import random
import re
from typing import Any, Optional

from procureai.market.voice import Persona, rng_for

# hidden behaviour of a supplier, same scale as the database vendors (scripts/build_vendor_db.py)
TIER_PARAMS = {"excellent": (0.92, (1, 3), 0.95, 0.002), "good": (0.8, (2, 5), 0.8, 0.005),
               "average": (0.6, (3, 9), 0.6, 0.012), "poor": (0.35, (5, 18), 0.35, 0.03)}
TIER_QUALITY = {"excellent": 4.6, "good": 4.1, "average": 3.4, "poor": 2.4}

# product families: vendors in the same family compete with each other
GROUPS = {
    "switches": {"switch", "switch_board"},
    "protection": {"mcb", "mccb", "distribution_board"},
    "cable": {"cable"},
    "lighting": {"led_panel"},
    "power": {"ups"},
}
_FAMILY_WORDS = [("lighting", r"light|lamp|bulb|led|luminaire|tube"), ("cable", r"cable|wire|conductor"),
                 ("switches", r"switch|socket|plug"), ("protection", r"breaker|mcb|rccb|elcb|fuse|panel board|isolator"),
                 ("power", r"ups|inverter|battery|stabili[sz]er")]

# how much the referrer actually knows, and how much we trust what they say
RELATIONS = {
    "bought": ("we bought from them ourselves", 0.8, 0.0),
    "customers": ("several of our customers buy from them", 0.6, 0.1),
    "friend": ("the owner is a friend of ours", 0.4, 0.5),
    "heard": ("we've only heard about them", 0.3, 0.2),
}

CUSTOMER_ROLES = ["admin head", "office manager", "facilities in-charge", "purchase executive", "partner", "operations manager", "proprietor"]
CUSTOMER_ORGS = ["a CA firm", "a coaching centre", "a dental clinic", "a co-working space", "an architecture studio", "a logistics office",
                 "a small IT company", "a school office", "a travel agency", "a hospital's admin wing", "a builder's site office", "a law firm"]
FIRST = ["Rakesh", "Priya", "Sunil", "Meera", "Anand", "Kavita", "Imran", "Deepa", "Vikram", "Neha", "Joseph", "Farah", "Harish", "Lakshmi", "Gaurav"]
LAST = ["Kulkarni", "Iyer", "Shah", "Menon", "Deshpande", "Khan", "Nair", "Joshi", "Fernandes", "Reddy", "Patil", "Bose", "Agarwal", "Pillai"]


def family(ptype: str, label: str = "") -> Optional[str]:
    for g, members in GROUPS.items():
        if ptype in members:
            return g
    for g, rx in _FAMILY_WORDS:
        if re.search(rx, label, re.I):
            return g
    return None


def competes(vendor: dict[str, Any], ptype: str, label: str = "") -> Optional[str]:
    """Why asking this vendor would be asking a competitor, or None."""
    if ptype in vendor.get("categories", []):
        return "sells this item"
    fam = family(ptype, label)
    if fam and any(family(c) == fam for c in vendor.get("categories", [])):
        return f"sells related {fam} products"
    return None


def ensure_hidden_tier(v: dict[str, Any]) -> str:
    """Give a found-online supplier a hidden simulated reliability (it starts as 'unknown'). Deterministic per business."""
    rel = v.setdefault("private", {}).setdefault("reliability", {"tier": "unknown"})
    if rel.get("tier") in TIER_PARAMS:
        return rel["tier"]
    tier = rng_for(v["id"], "hidden-tier").choices(list(TIER_PARAMS), weights=[3, 5, 3, 1.4])[0]
    p = TIER_PARAMS[tier]
    rel.update(tier=tier, on_time_prob=p[0], delay_days=list(p[1]), honesty=p[2], damage_rate=p[3])
    return tier


# ── opinions ─────────────────────────────────────────────────────────────────

def opinion(tier: str, r: random.Random, bias: float = 0.0, knows: bool = True) -> dict[str, Any]:
    """What someone who dealt with the supplier would say, drawn from the supplier's hidden behaviour."""
    p = TIER_PARAMS[tier]
    on_time = r.random() < min(0.98, p[0] + bias * 0.3)
    days_late = 0 if on_time else r.randint(*p[1])
    q = max(1.0, min(5.0, TIER_QUALITY[tier] + bias + r.gauss(0, 0.45)))
    b = max(1.0, min(5.0, TIER_QUALITY[tier] + bias * 1.2 + r.gauss(0, 0.6)))
    extra = r.random() < (1 - p[2]) * 0.6 * (1 - bias)
    regd = r.random() < (0.85 if tier in ("excellent", "good") else 0.55)
    a = {"on_time": on_time, "days_late": days_late, "quality": round(q * 2) / 2, "behaviour": round(b * 2) / 2,
         "extra_money": extra, "registered": regd if knows else None}
    a["would_rebuy"] = score(a) >= 0.6
    return a


def score(a: dict[str, Any]) -> float:
    on = 1.0 if a["on_time"] else max(0.0, 1 - a["days_late"] / 12)
    return round(0.35 * on + 0.3 * (a["quality"] - 1) / 4 + 0.15 * (a["behaviour"] - 1) / 4 + 0.2 * (0 if a["extra_money"] else 1), 3)


def references_factor(refs: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Combine references into one 0..1 score with evidence (customers count fully, referrers by how much they know)."""
    if not refs:
        return None
    w = [(1.0 if x["kind"] == "customer" else RELATIONS.get(x.get("relation", "heard"), RELATIONS["heard"])[1]) for x in refs]
    s = sum(wi * x["score"] for wi, x in zip(w, refs)) / sum(w)
    custs = [x for x in refs if x["kind"] == "customer"]
    ans = [x["answers"] for x in refs]
    on = sum(1 for a in ans if a["on_time"])
    q = sum(a["quality"] for a in ans) / len(ans)
    b = sum(a["behaviour"] for a in ans) / len(ans)
    extra = sum(1 for a in ans if a["extra_money"])
    ev = [f"{len(custs)} customer{'s' if len(custs) != 1 else ''} and {len(refs) - len(custs)} referrer{'s' if len(refs) - len(custs) != 1 else ''}: "
          f"on time for {on} of {len(ans)}, quality {q:.1f}/5, behaviour {b:.1f}/5"
          + (f", {extra} mentioned extra money demanded" if extra else ", nobody mentioned extra money")]
    return {"score": s, "evidence": ev, "people": len(refs), "customers": len(custs), "on_time": on, "quality": round(q, 1),
            "behaviour": round(b, 1), "extra_money": extra}


# ── conversations (simulated) ────────────────────────────────────────────────

def _m(frm: str, name: str, text: str) -> dict[str, Any]:
    return {"from": frm, "name": name, "text": text, "simulated": True}


def _area(c: dict[str, Any]) -> str:
    a = c.get("address") or ""
    parts = [x.strip() for x in a.split(",") if x.strip() and not re.search(r"\d", x)]
    city = (c.get("city") or "").lower()
    parts = [x for x in parts if x.lower() != city] or parts
    return parts[0] if parts else (c.get("city") or "")


def _say_opinion(a: dict[str, Any], r: random.Random, about: str, firsthand: bool) -> str:
    bits = []
    if a["on_time"]:
        bits.append(r.choice([f"{about} delivered on the date they gave", "delivery was on time", "they kept the date, no follow-up needed"]))
    else:
        bits.append(r.choice([f"delivery was about {a['days_late']} days late", f"they took {a['days_late']} days more than promised",
                              f"there was a delay of {a['days_late']} days, we had to call them many times"]))
    q = a["quality"]
    bits.append("quality is very good, no complaints" if q >= 4.5 else "quality is decent for the price" if q >= 3.5
                else "quality was average, a few pieces had finishing issues" if q >= 2.5 else "quality was poor, we had to return some pieces")
    bh = a["behaviour"]
    bits.append("the owner is very cooperative" if bh >= 4.3 else "they are polite and reply on WhatsApp" if bh >= 3.5
                else "they're okay to deal with, a bit slow to respond" if bh >= 2.6 else "their staff was rude when we complained")
    if a["extra_money"]:
        bits.append(r.choice(["after the order they asked for extra transport charges that weren't discussed",
                              "at billing they added a few hundred per piece saying rates went up"]))
    if a["registered"] is True:
        bits.append(r.choice(["they gave a proper GST bill", "they're a registered firm, GST invoice was given"]))
    elif a["registered"] is False:
        bits.append("I'm not sure they're registered, they first offered a bill without GST")
    lead = "" if firsthand else r.choice(["From what I hear, ", "People tell me ", "Going by what our customers say, "])
    text = lead + "; ".join(bits[:2]) + ". " + ". ".join(b[0].upper() + b[1:] for b in bits[2:]) + "."
    return text.replace("..", ".")


def _cap(x: str) -> str:
    return x[:1].upper() + x[1:]


def new_customer(r: random.Random, c: dict[str, Any]) -> dict[str, str]:
    return {"name": f"{r.choice(FIRST)} {r.choice(LAST)}", "role": r.choice(CUSTOMER_ROLES),
            "org": r.choice(CUSTOMER_ORGS), "area": _area(c) or "the same area"}


def referral_conversation(me: Persona, referrer: dict[str, Any], them: Persona, item: str, qty: int, city: str,
                          picks: list[dict[str, Any]], relations: list[str], opinions: list[dict[str, Any]],
                          customers: list[list[dict[str, str]]], orders_with_us: int, r: random.Random) -> list[dict[str, Any]]:
    """Our buyer asks a vendor we already buy from for a supplier outside their trade, then about the supplier."""
    them_name = them.first if them.first != "Sales Team" else "there"
    own = (referrer.get("categories") or ["electricals"])[0].replace("_", " ")
    tie = (f"Thanks again for the last {orders_with_us} order{'s' if orders_with_us > 1 else ''}. " if orders_with_us else "")
    ask = r.choice([
        f"Hi {them_name}, {tie}A different request today, not about {own}s: we're setting up an office in {city} and need about {qty:,} {item.lower()}s. "
        f"Do you know a reliable supplier for that? Someone you'd trust yourself.",
        f"Hello {them_name}. {tie}Small favour: we need {item.lower()}s ({qty:,}) for {city}, which is outside your line. "
        "Is there a supplier you'd recommend?",
    ])
    chat = [_m("buyer", me.name, ask)]
    if not picks:
        chat.append(_m("vendor", them.name if them.first != "Sales Team" else f"Sales desk, {referrer['name']}", r.choice([
            f"Sorry, {item.lower()}s isn't something we deal with and I don't know anyone I could vouch for. If I hear of someone I'll tell you.",
            "Honestly I don't know a good one for that. I'd rather not suggest someone I can't vouch for."])))
        return chat
    lines = []
    for c, rel in zip(picks, relations):
        lines.append(f"{c['name']}" + (f" in {_area(c)}" if _area(c) else "") + f": {RELATIONS[rel][0]}")
    reply = (r.choice(["Sure, happy to help. ", "Of course. ", "Haan, I know a couple. " if len(picks) > 1 else "Yes, one name comes to mind. "])
             + " ".join(f"Try {ln}." for ln in lines))
    who = them.name if them.first != "Sales Team" else f"Sales desk, {referrer['name']}"
    chat.append(_m("vendor", who, reply))
    chat.append(_m("buyer", me.name, r.choice([
        "Thank you! Before we approach them: how are they on delivery dates, how is their behaviour after the order, and how's the quality? "
        "Are they a registered firm (GST bill)? And is there a customer of theirs I could speak to?",
        "That's helpful. A few questions so we go in prepared: do they deliver on time? Quality? Any history of asking for more money after the order? "
        "Proper GST bill? If you know someone who has bought from them, could you connect us?"])))
    parts = []
    for c, rel, op, custs in zip(picks, relations, opinions, customers):
        firsthand = rel in ("bought", "friend")
        line = f"About {c['name']}: " + _say_opinion(op, r, "they", firsthand)
        if custs:
            line += " " + " ".join(f"You can talk to {x['name']}, {x['role']} at {x['org']} in {x['area']}; they bought from them." for x in custs)
        else:
            line += " I don't have a customer contact for them, sorry."
        parts.append(line)
    chat.append(_m("vendor", who, "\n\n".join(parts) + r.choice(["\n\nTell them I sent you.", "\n\nDo check them once yourself also.", ""])))
    return chat


def customer_conversation(me: Persona, cust: dict[str, str], supplier: str, item: str, referrer: str, a: dict[str, Any],
                          r: random.Random) -> list[dict[str, Any]]:
    """Our buyer talks to a customer of the recommended supplier."""
    q = r.choice([
        f"Hello {cust['name']}, I'm {me.first} from {me.company} procurement. {referrer} mentioned you bought {item.lower()}s from {supplier}. "
        "Could you tell me how it went: delivery time, quality, how they behaved, and whether they asked for any extra money?",
        f"Good afternoon {cust['name']}. {referrer} gave me your name. We're considering {supplier} for {item.lower()}s; "
        "how was your experience with them (delivery, quality, after-sales, any surprises in billing)?"])
    a_text = _cap(_say_opinion(a, r, "they", True)) + " " + (r.choice(["I'd buy from them again.", "We'd order from them again, yes."]) if a["would_rebuy"]
                                                        else r.choice(["I'd think twice before ordering again.", "Next time we'll compare with others first."]))
    return [_m("buyer", me.name, q), _m("customer", f"{cust['name']} ({cust['role']}, {cust['org']})", a_text)]
