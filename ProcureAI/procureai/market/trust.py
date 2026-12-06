"""Vendor trust: a score from several independent factors, so a vendor with no reviews can still be judged.

Factors (each scored 0..1, with the evidence and where it came from):
  reviews        what buyers wrote (analysed text, not the stars), recency-weighted
  buyer_base     how many businesses buy from them and how many come back (marketplace stats,
                 number of public ratings, "500+ clients" claims on their own site count less)
  track_record   our own orders with them: on time, issues
  longevity      years in business, age of their website's domain (RDAP), first mapped on OSM
  verification   GST registration (verified / GSTIN checks), certifications
  presence       online vendors only: consistent phone across sources, email on their own domain,
                 https, a physical address

An unknown factor gets a slightly sceptical prior (UNKNOWN) instead of being ignored, so "we know
nothing" never looks as good as "we checked and it's fine". Red flags in reviews and our records
subtract points afterwards. The trusted threshold stays at 60.

vendor_rating (1..5) combines the analysed review rating with the factor score:
0.6 x review rating + 0.4 x factor rating when there are reviews, otherwise the factor rating alone.
The factor rating uses only factors we have evidence for; unknown factors lower the trust score, not the stars.
"""

from __future__ import annotations

import math
import re
from datetime import date
from typing import Any, Optional

from procureai.config import ROOT_DIR
from procureai.market.reviews import analyse, cached_labels

LABELS = cached_labels(ROOT_DIR / "storage" / "market" / "review_labels.json")

WEIGHTS = {"reviews": 28, "buyer_base": 16, "track_record": 22, "references": 14, "longevity": 10, "verification": 14, "presence": 10}
LABEL = {"reviews": "Reviews", "buyer_base": "Buyer base", "track_record": "Our track record", "references": "References (word of mouth)",
         "longevity": "Time in business", "verification": "Registration & certificates", "presence": "Consistent online presence"}
UNKNOWN = 0.4
STAR_CENTRE, STAR_PRIOR_W = 0.7, 20  # an ordinary vendor is ~3.8/5; 20 weight-points of evidence count as much as that prior


def _years(iso: Optional[str], today: date) -> Optional[float]:
    try:
        return (today - date.fromisoformat(iso[:10])).days / 365.25
    except Exception:
        return None


def _claimed_number(text: str) -> Optional[int]:
    m = re.search(r"(\d[\d,]*)\s*(\+|plus)?\s*(k|thousand|lakh)?", text, re.I)
    if not m:
        return None
    n = int(m.group(1).replace(",", ""))
    mult = {"k": 1000, "thousand": 1000, "lakh": 100000}.get((m.group(3) or "").lower(), 1)
    return n * mult


def _f(key: str, score: Optional[float], evidence: list[str], source: str, applicable: bool = True, weight: Optional[float] = None) -> dict[str, Any]:
    known = score is not None
    return {"key": key, "label": LABEL[key], "weight": weight or WEIGHTS[key], "known": known, "applicable": applicable,
            "score": round(score if known else UNKNOWN, 3), "evidence": evidence, "source": source if known else "unknown"}


def order_score(h: dict[str, Any]) -> float:
    """One delivered order, 0..1: early > on time > late; after our deadline, damage and extra money demanded all cost."""
    if h.get("early_days", 0) > 0:
        s = 1.0
    elif h["delay_days"] <= 0:
        s = 0.9
    elif h["delay_days"] <= 3:
        s = 0.65  # a short slip: buyers typically still give ~3.5-4 stars
    elif h["delay_days"] <= 7:
        s = 0.4
    else:
        s = 0.15
    if h.get("after_deadline"):
        s -= 0.15
    if h.get("issue"):
        s -= 0.2
    if h.get("extra_money"):
        s -= 0.35
    return max(0.0, min(1.0, s))


def order_note(h: dict[str, Any]) -> str:
    pl = lambda n: f"{n} day{'s' if n != 1 else ''}"
    bits = [f"{pl(h['early_days'])} early" if h.get("early_days", 0) > 0 else "on time" if h["delay_days"] <= 0 else f"{pl(h['delay_days'])} late"]
    if h.get("after_deadline"):
        bits.append("after our deadline")
    if h.get("issue"):
        bits.append(h["issue"])
    if h.get("extra_money"):
        bits.append(f"asked ₹{h['extra_money']:,.0f} more than the PO")
    return ", ".join(bits)


def public_rating(v: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Every public star rating we have (found online + pasted from Google, Justdial...), combined by number of votes."""
    rs = []
    if (pr := v.get("public_rating")) and pr.get("value"):
        rs.append({"source": pr.get("source") or "found online", "value": pr["value"] * 5 / (pr.get("best") or 5), "count": pr.get("count")})
    for r in v.get("public_ratings") or []:
        if r.get("value"):
            rs.append({"source": r.get("source") or "pasted", "value": r["value"] * 5 / (r.get("best") or 5), "count": r.get("count"),
                       "pasted": r.get("pasted", False)})
    if not rs:
        return None
    w = [max(3, r["count"] or 3) for r in rs]  # a rating with no vote count counts as a handful of votes
    val = sum(r["value"] * x for r, x in zip(rs, w)) / sum(w)
    counts = [r["count"] for r in rs if r["count"]]
    return {"value": round(val, 2), "best": 5, "count": sum(counts) if counts else None, "sources": rs,
            "label": ", ".join(f"{r['value']:.1f}/5 {r['source']}" + (f" ({r['count']} votes)" if r["count"] else "") for r in rs)}


def _buyer_base(v: dict[str, Any]) -> dict[str, Any]:
    ps = v.get("public_stats") or {}
    sig = v.get("signals") or {}
    pr = public_rating(v) or {}
    if ps.get("buyers"):
        size = min(1.0, math.log10(1 + ps["buyers"]) / math.log10(1 + 600))
        rep = (ps.get("repeat_buyer_pct") or 0) / 100
        score = 0.45 * size + 0.55 * min(1.0, rep / 0.7)  # coming back matters more than raw numbers
        ev = [f"{ps['buyers']} buyers, {ps.get('repeat_buyer_pct')}% buy again" + (f", {ps['orders_12m']} orders in 12 months" if ps.get("orders_12m") else "")]
        return _f("buyer_base", score, ev, "synthetic" if ps.get("synthetic") else "real")
    count = (pr.get("count") or 0) if pr else 0
    count = max(count, (sig.get("public_ratings") or {}).get("count") or 0)
    claims = sig.get("customer_claims") or []
    if count:
        # people who bothered to rate are a fraction of those who bought; 100+ ratings is a well-used business
        score = min(1.0, math.log10(1 + count) / math.log10(1 + 300)) * (0.6 + 0.4 * min(1, (pr.get("value") or 3.5) / 5))
        return _f("buyer_base", score, [f"{count} people rated them publicly"] + [f"they claim: “{c}”" for c in claims[:1]], "real")
    if claims:
        n = max((_claimed_number(c) or 0) for c in claims)
        score = min(0.65, 0.35 + 0.1 * math.log10(1 + n)) if n else 0.45  # their own claim: counts, but capped
        return _f("buyer_base", score, [f"their website says: “{c}”" for c in claims[:2]], "claimed")
    return _f("buyer_base", None, ["no buyer numbers found"], "unknown")


def _longevity(v: dict[str, Any], today: date) -> dict[str, Any]:
    sig = v.get("signals") or {}
    ev, ages, src = [], [], "real" if not v.get("synthetic") else "synthetic"
    if v.get("established"):
        y = today.year - v["established"]
        ages.append(y)
        ev.append(f"established {v['established']} ({y} yr)")
    if d := sig.get("domain"):
        if (y := _years(d.get("registered"), today)) is not None:
            ages.append(y)
            ev.append(f"website domain {d['domain']} registered {d['registered'][:4]} ({y:.0f} yr)")
            src = "real"
    if since := sig.get("osm_since"):
        if (y := _years(since, today)) is not None:
            ages.append(y)
            ev.append(f"on OpenStreetMap since {since[:4]}")
            src = "real"
    if not ages:
        return _f("longevity", None, ["year of establishment unknown"], "unknown")
    score = min(1.0, max(ages) / 12)
    if not v.get("established"):
        # a domain's age or the date a shop was first mapped only says "at least this old": never worse than unknown
        score = max(UNKNOWN, score)
    return _f("longevity", score, ev, src)


def _verification(v: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    sig = v.get("signals") or {}
    certs = v.get("certifications") or []
    concerns: list[str] = []
    ev: list[str] = []
    base: Optional[float] = None
    src = "synthetic" if v.get("synthetic") else "real"
    if v.get("gst_verified") is True:
        base, _ = 0.8, ev.append("GST registration verified")
    elif v.get("gst_verified") is False:
        base, _ = 0.2, ev.append("GST registration NOT verified")
    elif g := sig.get("gstin"):
        if g.get("checksum_ok"):
            base = 0.6 if g.get("state_matches") is not False else 0.35
            ev.append(f"GSTIN {g['gstin']} on their website passes the format and check-digit test"
                      + (f"; state {g['state']} matches their address" if g.get("state_matches") else
                         f"; but it is registered in {g['state']}, not where the shop is" if g.get("state_matches") is False else ""))
            if g.get("state_matches") is False:
                concerns.append(f"GSTIN state ({g['state']}) doesn't match the shop's location")
        else:
            base = 0.1
            ev.append(f"GSTIN {g['gstin']} on their website is not a valid number (check digit fails)")
            concerns.append("GSTIN printed on their website is invalid")
        src = "real"
    if certs:
        base = (base if base is not None else UNKNOWN) + min(0.2, 0.1 * len(certs))
        ev.append("certified: " + ", ".join(certs))
    if base is None:
        return _f("verification", None, ["GST registration not checked yet"], "unknown"), concerns
    return _f("verification", min(1.0, base), ev, src), concerns


def _presence(v: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    if not v.get("online"):
        return _f("presence", None, [], "n/a", applicable=False), []
    sig = v.get("signals") or {}
    pts, ev, concerns = [], [], []
    checks = [("phone_consistent", "same phone number on the map listing and their website", "phone on their website differs from the map listing"),
              ("email_on_own_domain", "email on their own domain", None), ("https", "secure website (https)", None),
              ("physical_address", "physical address listed", "no street address listed")]
    for key, good, bad in checks:
        if key in sig:
            pts.append(1.0 if sig[key] else 0.0)
            if sig[key]:
                ev.append(good)
            elif bad:
                concerns.append(bad[0].upper() + bad[1:])
    if sig.get("osm_since"):
        pts.append(1.0)
        ev.append("mapped as a physical shop")
    if sig.get("free_email") and not sig.get("email_on_own_domain"):
        pts.append(0.3)
        ev.append("uses a free email address")
    if (v.get("online") or {}).get("supplier_check", {}) and v["online"]["supplier_check"].get("verdict") == "unclear":
        pts.append(0.3)
        concerns.append("Not clear from their listing that they supply this item: " + (v["online"]["supplier_check"].get("reason") or ""))
    if not pts:
        return _f("presence", None, ["nothing to cross-check"], "unknown"), concerns
    return _f("presence", sum(pts) / len(pts), ev, "real"), concerns


def trust_report(v: dict[str, Any], today: date) -> dict[str, Any]:
    reasons: list[str] = []
    concerns: list[str] = []
    factors: list[dict[str, Any]] = []
    penalty = 0.0

    # ── reviews
    reviews = v.get("reviews", [])
    ra = analyse(reviews, today, llm=LABELS)
    avg = ra["stated_avg"]
    review_rating: Optional[float] = None
    src_r = "synthetic" if v.get("synthetic") else "real"
    pub = public_rating(v)
    if reviews and ra["rating"] is not None:
        review_rating = ra["rating"]
        weight = min(1.0, len(reviews) / 5)  # few reviews: pull toward neutral
        ev = [f"analysed {ra['rating']:.1f}/5 from {len(reviews)} review{'s' if len(reviews) != 1 else ''}"
              + (f" (stars {avg:.1f})" if avg is not None else "")]
        if pub:
            # public star ratings (often hundreds of votes) and the reviews we could read both count, by how much evidence each has
            wp = min(300, pub["count"] or 3) / 4
            review_rating = (len(reviews) * ra["rating"] + wp * pub["value"]) / (len(reviews) + wp)
            weight = min(1.0, (len(reviews) + (pub["count"] or 3)) / 5)
            ev.append(f"public ratings: {pub['label']}")
            src_r = "real" if not v.get("synthetic") or any(x.get("pasted") for x in pub["sources"]) else src_r
        factors.append(_f("reviews", (review_rating - 1) / 4 * weight + 0.5 * (1 - weight), ev, src_r))
        (reasons if ra["rating"] >= 3.8 else concerns).append(
            f"Review analysis {ra['rating']:.1f}/5 from {len(reviews)} review{'s' if len(reviews) != 1 else ''}"
            + (f" (stars average {avg:.1f})" if avg is not None else ""))
        good = [x for x in ra["aspects"].values() if x["rating"] >= 4.0 and x["mentions"] >= 2]
        bad = [x for x in ra["aspects"].values() if x["rating"] < 2.8 and x["negative"] >= 2]
        if good:
            reasons.append("Buyers praise " + ", ".join(x["label"].lower() for x in sorted(good, key=lambda x: -x["rating"])[:2]))
        for x in sorted(bad, key=lambda x: x["rating"])[:2]:
            concerns.append(f"{x['label']}: {x['negative']} of {x['mentions']} review mentions are complaints"
                            + (f", about {round(ra['avg_days_late'])} days late on average" if x["label"].startswith("Delivery") and ra["avg_days_late"] else ""))
        for f in ra["flags"]:
            if f["severity"] >= 2:
                old = (today - date.fromisoformat(f["quotes"][0]["date"][:10])).days > 540 if f["quotes"] and f["quotes"][0].get("date") else False
                pen = min(20, 10 * f["count"]) if f["severity"] >= 3 else min(9, 3 * f["count"])
                penalty += pen * (0.5 if old else 1)
                concerns.append(f"{f['count']} review{'s' if f['count'] > 1 else ''}: {f['label'].lower()} (latest {f['quotes'][0]['date']})")
    elif pub:
        stars = pub["value"]
        review_rating = None
        weight = min(1.0, (pub.get("count") or 0) / 50)
        factors.append(_f("reviews", (stars - 1) / 4 * weight + 0.5 * (1 - weight),
                          [f"public ratings {pub['label']} (no review text to read)"], "real"))
        (reasons if stars >= 4 else concerns).append(f"Public rating {stars:.1f}/5 ({pub['label']}; no review text to analyse)")
    else:
        factors.append(_f("reviews", None, ["no reviews found"], "unknown"))
        concerns.append("No buyer reviews on record" if not reviews else "Reviews too vague to rate")

    # ── buyer base
    bb = _buyer_base(v)
    factors.append(bb)
    if bb["known"]:
        (reasons if bb["score"] >= 0.6 else concerns).append(
            f"Buyer base: {bb['evidence'][0]}" + (" (demo data)" if bb["source"] == "synthetic" else " (their own claim)" if bb["source"] == "claimed" else ""))

    # ── our track record: every delivered order counts, recent ones and our own KayaAI orders most
    hist = v.get("history", [])
    delivered = [h for h in hist if h.get("delivered")]
    on_time = None
    ours = [h for h in delivered if h.get("source") == "KayaAI order"]
    rel = v.get("relationship") or {}
    if delivered:
        on_time = sum(1 for h in delivered if h["delay_days"] <= 0) / len(delivered)
        avg_delay = sum(max(0, h["delay_days"]) for h in delivered) / len(delivered)
        issues = sum(1 for h in delivered if h.get("issue"))
        ws = []
        for h in delivered:
            age = _years(h["delivered"], today) or 0
            ws.append((0.5 ** max(0.0, age)) * (1.5 if h.get("source") == "KayaAI order" else 1.0))
        avg = sum(w * order_score(h) for w, h in zip(ws, delivered)) / sum(ws)
        conf = min(1.0, sum(ws) / 3)
        s_tr = avg * conf + 0.5 * (1 - conf)
        ev = [f"{sum(1 for h in delivered if h['delay_days'] <= 0)}/{len(delivered)} orders on time" + (f", {issues} with issues" if issues else "")]
        if ours:
            ev.append(f"latest KayaAI order {ours[-1]['order_ref']}: {order_note(ours[-1])}")
        if rel.get("referrals"):
            s_tr = min(1.0, s_tr + min(0.09, 0.03 * rel["referrals"]))
            ev.append(f"gave us {rel['referrals']} supplier referral{'s' if rel['referrals'] > 1 else ''}")
        # the more we've bought from them ourselves, the more our own experience counts
        factors.append(_f("track_record", s_tr, ev, "our records", weight=WEIGHTS["track_record"] + 3 * min(len(ours), 6)))
        (reasons if on_time >= 0.75 else concerns).append(
            f"Our history: {sum(1 for h in delivered if h['delay_days'] <= 0)}/{len(delivered)} orders on time"
            + (f", average delay {avg_delay:.1f} days" if avg_delay else ""))
        if issues:
            concerns.append(f"{issues} past order(s) with quality or damage issues")
        for h in ours[-3:]:
            if h.get("extra_money"):
                concerns.append(f"{h['order_ref']}: asked ₹{h['extra_money']:,.0f} more than the agreed PO price")
            if h.get("after_deadline"):
                concerns.append(f"{h['order_ref']}: delivered after our required date")
        worst = max(delivered, key=lambda h: h["delay_days"])
        if worst["delay_days"] >= 5:
            concerns.append(f"{worst['order_ref']}: promised {worst['promised']}, delivered {worst['delivered']} ({worst['delay_days']} days late)")
    elif rel.get("referrals"):
        factors.append(_f("track_record", UNKNOWN + min(0.09, 0.03 * rel["referrals"]),
                          [f"no orders yet, but gave us {rel['referrals']} supplier referral{'s' if rel['referrals'] > 1 else ''}"], "our records"))
        concerns.append("No past orders with us yet")
    else:
        factors.append(_f("track_record", None, ["no orders with us yet"], "unknown"))
        concerns.append("No past orders with us yet")
    if rel.get("referrals"):
        reasons.append(f"Relationship: helped us with {rel['referrals']} supplier referral{'s' if rel['referrals'] > 1 else ''}")

    # ── references: what other buyers told us about them (simulated conversations)
    from procureai.market.referrals import references_factor
    rf = references_factor(v.get("references") or [])
    if rf:
        factors.append(_f("references", rf["score"], rf["evidence"], "simulated"))
        (reasons if rf["score"] >= 0.65 else concerns).append(f"References: {rf['evidence'][0]} (simulated conversations)")
        if rf["extra_money"]:
            concerns.append(f"{rf['extra_money']} reference(s) said they asked for extra money after the order")
    else:
        factors.append(_f("references", None, [], "n/a", applicable=False))

    # ── longevity, verification, presence
    lg = _longevity(v, today)
    factors.append(lg)
    if lg["known"]:
        (reasons if lg["score"] >= 0.42 else concerns).append("In business: " + "; ".join(lg["evidence"]))
    else:
        concerns.append("Year of establishment unknown")
    vf, vc = _verification(v)
    factors.append(vf)
    concerns += vc
    if v.get("gst_verified"):
        reasons.append("GST registration verified")
    elif v.get("gst_verified") is None and not (v.get("signals") or {}).get("gstin"):
        concerns.append("GST registration not checked yet (found online)")
    elif v.get("gst_verified") is False:
        concerns.append("GST registration not verified")
    elif (g := (v.get("signals") or {}).get("gstin")) and g.get("checksum_ok"):
        reasons.append(f"GSTIN {g['gstin']} is a valid number (format and check digit)")
    certs = v.get("certifications", [])
    if certs:
        reasons.append("Certified: " + ", ".join(certs))
    elif not v.get("online"):
        concerns.append("No quality certifications on file")
    pr_f, pc = _presence(v)
    factors.append(pr_f)
    concerns += pc
    if pr_f["known"] and pr_f["score"] >= 0.6:
        reasons.append("Consistent online presence: " + ", ".join(pr_f["evidence"][:3]))

    for f in v.get("flags", []):
        penalty += 15
        concerns.append(f)
    evd = v.get("evidence") or {}
    if evd.get("phone_mismatch"):
        concerns.append(f"Phone pasted from {', '.join(evd['sources'])} ({', '.join(evd['phones'][:2])}) differs from the one we found "
                        f"({(v.get('contact') or {}).get('phone')}): check it's the same business")

    used = [f for f in factors if f["applicable"]]
    base = 100 * sum(f["weight"] * f["score"] for f in used) / sum(f["weight"] for f in used)
    score = 0 if v.get("blacklisted") else max(0, min(100, round(base - penalty)))
    for f in used:
        f["points"] = round(100 * f["weight"] * f["score"] / sum(x["weight"] for x in used), 1)
    known = [f for f in used if f["known"]]
    coverage = round(sum(f["weight"] for f in known) / sum(f["weight"] for f in used), 2)

    # vendor rating 1..5: review rating blended with the rating implied by the other factors
    # stars reflect what we KNOW; "we haven't checked" stays in the trust score (sceptical prior) and in coverage,
    # instead of dragging the star rating to ~2.6 for every unknown
    # and little evidence is pulled towards an ordinary vendor (STAR_CENTRE), so two good signals can't make a 5/5
    others = [f for f in used if f["key"] != "reviews" and f["known"]]
    kw = sum(f["weight"] for f in others)
    fs = (sum(f["weight"] * f["score"] for f in others) + STAR_PRIOR_W * STAR_CENTRE) / (kw + STAR_PRIOR_W) if others else 0.5
    factor_rating = 1 + 4 * max(0.0, fs - penalty / 100)
    if review_rating is not None:
        vendor_rating, basis = 0.6 * review_rating + 0.4 * factor_rating, f"{len(reviews)} reviews" + (" + public ratings" if pub else "") + " + trust factors"
    else:
        vendor_rating, basis = factor_rating, ("trust factors (no review text)" if others else "no evidence yet (neutral 3/5)") if not pub else "public ratings + trust factors"
        if pub:
            w = 0.5 * min(1.0, (pub.get("count") or 0) / 50)
            vendor_rating = w * pub["value"] + (1 - w) * factor_rating
    if rf:
        basis += f" + {rf['people']} reference{'s' if rf['people'] > 1 else ''}"
    if ours:
        # our own deliveries move the rating directly: up to half of it after several orders
        w = min(0.5, 0.15 * len(ours))
        ours_rating = 1 + 4 * sum(order_score(h) for h in ours[-6:]) / len(ours[-6:])
        vendor_rating = (1 - w) * vendor_rating + w * ours_rating
        basis += f" + {len(ours)} order{'s' if len(ours) > 1 else ''} with us"
    if v.get("blacklisted"):
        vendor_rating = 1.0

    level = "Blacklisted" if v.get("blacklisted") else "High" if score >= 75 else "Medium" if score >= 60 else "Low"
    return {
        "score": score, "level": level, "trusted": score >= 60 and not v.get("blacklisted"),
        "avg_rating": round(avg, 2) if avg else None, "review_rating": round(review_rating, 2) if review_rating is not None else ra["rating"], "text_rating": ra["rating"], "public_ratings": (pub or {}).get("sources", []), "review_count": len(reviews),
        "vendor_rating": round(vendor_rating, 1), "rating_basis": basis, "factor_rating": round(factor_rating, 1),
        "factors": factors, "coverage": coverage, "penalty": round(penalty, 1),
        "review_analysis": {k: ra[k] for k in ("rating", "stated_avg", "review_count", "confidence", "aspects", "flags", "avg_days_late",
                                                "extra_rupees_mentioned", "summary", "per_review", "llm_labelled")},
        "on_time_rate": round(on_time, 2) if on_time is not None else None, "orders_with_us": len(delivered),
        "reasons": reasons, "concerns": concerns,
    }
