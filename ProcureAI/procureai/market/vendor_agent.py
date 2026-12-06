"""One agent per vendor. It speaks for the vendor in RFQs, negotiation, capacity questions,
purchase-order acknowledgement and delivery updates.

It uses the vendor's PRIVATE data (floor price, negotiation style, true reliability), which the
buyer never sees. It never sells below its floor price, and its delivery behaviour follows its
reliability profile, so its track record in the database matches how it actually behaves.

Every reply is structured (`data`) plus a plain-language `text`, and comes with a delay in days:
the time the vendor takes to answer.
"""

from __future__ import annotations

import hashlib
import math
import re
import random
from datetime import datetime, timedelta
from typing import Any, Optional

from procureai.market import db, voice

DEFAULT_ORG = "Demo Infra Projects Pvt Ltd"


def _rng(*parts: Any) -> random.Random:
    return random.Random(int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16))


def _money(x: float) -> str:
    return db.inr(x)


def _round_price(x: float) -> float:
    return round(x, 2) if x < 100 else float(round(x))


class VendorAgent:
    def __init__(self, vendor: dict[str, Any]):
        self.v = vendor
        self.neg = vendor["private"]["negotiation"]
        self.rel = vendor["private"]["reliability"]
        self.name = vendor["name"]
        self.persona = voice.vendor_persona(vendor)

    def _to(self, msg: dict[str, Any]) -> "voice.Persona":
        return voice.buyer_persona(msg.get("buyer") or {}, msg.get("org") or DEFAULT_ORG)

    def _out(self, text: str, data: dict, delay: float, kind: str, facts: dict, **extra: Any) -> dict[str, Any]:
        """A reply: plain text (human wording), structured data, and the facts behind the text so the
        wording can be rewritten by an LLM without changing any number."""
        return {"text": text, "data": data, "delay_days": delay, "voice": {"kind": kind, "facts": facts, "persona": self.persona.describe(),
                                                                                       "me": {"first": self.persona.first, "name": self.persona.name, "company": self.persona.company}}, **extra}

    # ── capacity ───────────────────────────────────────────────────────
    def _rate_per_day(self, p: dict) -> float:
        return p["supply"]["per_month"] / 30

    def qty_by(self, p: dict, days: float, transit: int) -> int:
        """Units this vendor can deliver to site within `days` from order."""
        if days < p["dispatch_days"] + transit:
            return 0
        produce = days - transit - p["dispatch_days"] - p["supply"]["start_lag_days"]
        return int(p["stock"] + self._rate_per_day(p) * max(0, produce))

    def days_for(self, p: dict, qty: int, transit: int) -> int:
        if qty <= p["stock"]:
            return p["dispatch_days"] + transit
        return int(p["supply"]["start_lag_days"] + math.ceil((qty - p["stock"]) / self._rate_per_day(p)) + p["dispatch_days"] + transit)

    def _tier(self, p: dict, qty: int) -> float:
        return max([t["discount_pct"] for t in p["bulk_tiers"] if qty >= t["min_qty"]] + [0])

    def _floor(self, p: dict, qty: int) -> float:
        return p["floor_price"] * (0.98 if qty >= 25000 else 1.0)

    # ── message handling ───────────────────────────────────────────────
    def handle(self, msg: dict[str, Any], state: dict[str, Any], now: datetime) -> Optional[dict[str, Any]]:
        """Returns {'text', 'data', 'delay_days'} or None (the vendor doesn't answer)."""
        kind = msg["type"]
        if kind == "rfq":
            return self._rfq(msg, state, now)
        if kind == "counter_offer":
            return self._counter(msg, state, now)
        if kind == "capacity_query":
            return self._capacity(msg, state, now)
        if kind == "purchase_order":
            return self._po(msg, state, now)
        if kind == "delivery_status_query":
            return self._delivery(msg, state, now)
        if kind == "catalogue_query":
            return self._catalogue(msg)
        if kind in ("complaint", "complaint_evidence"):
            return self._complaint(msg, now)
        if kind == "buyer_note":  # a message the buyer wrote themselves; the simulated agent only acknowledges it
            r = _rng(self.v["id"], msg.get("rfq_id"), "note", msg.get("text", "")[:40])
            body = r.choice(["Noted, thank you. We'll keep you posted.", "Received, thanks. Will get back if anything is needed from our side.",
                             "Thanks for the message, noted."])
            return self._out(voice._wrap(body, self.persona, self._to(msg), r), {"type": "note_ack"}, round(r.uniform(0.05, 0.3), 2), "message", {})
        return {"text": "Sorry, I didn't understand that request.", "data": {"type": "unknown"}, "delay_days": 0.05}

    def _delay(self, rng: random.Random, key: str) -> float:
        a, b = self.neg[key]
        return round(rng.uniform(a, b), 2)

    def _rfq(self, msg, state, now):
        rng = _rng(self.v["id"], msg["rfq_id"], "rfq")
        if rng.random() < self.neg["no_response_prob"]:
            state["no_response"] = True
            return None
        p = db.best_variant(self.v, msg["product_type"], msg["specs"])
        qty = int(msg["quantity"])
        delay = self._delay(rng, "quote_delay_days")
        tr = voice.rng_for(self.v["id"], msg["rfq_id"], "say-rfq")
        if p and p.get("inferred") and _rng(self.v["id"], p["type"], "carries").random() < 0.3:
            p = None  # found online for a related item; turns out they don't deal in this one
        if not p:
            return self._out(voice.vendor_regret(self.persona, self._to(msg), tr), {"type": "regret", "reason": "no matching product"}, delay, "regret", {})
        if qty < p["moq"]:
            pass  # small orders are still quoted at list
        dest = msg["destination"]
        km = db.road_km(self.v, dest)
        fr = db.freight(qty * p["unit_weight_kg"], km)
        required_by = datetime.fromisoformat(msg["required_by"])
        days_avail = (required_by - now).total_seconds() / 86400 - delay
        q_by = min(qty, self.qty_by(p, days_avail, fr["transit_days"]))
        full_days = self.days_for(p, qty, fr["transit_days"])
        base = p["list_price"] * (1 - self._tier(p, qty) / 100)
        price = _round_price(max(self._floor(p, qty), base * (1 + self.neg["opening_markup_pct"] / 100)))
        local = km <= 60
        state.update(sku=p["sku"], round=0, unit_price=price, freight=fr["cost"], freight_included=local,
                     final=False, qty=qty, transit=fr["transit_days"], km=fr["km"], mode=fr["mode"],
                     q_by=q_by, full_days=full_days, full_date=(now + timedelta(days=full_days)).date().isoformat())
        quote = self._quote(p, state, now, revision=1)
        facts = {"rfq_id": msg["rfq_id"], "product": p["name"], "sku": p["sku"], "price": price, "unit_s": p["unit"].rstrip("s") or "unit",
                 "gst": p["gst_pct"], "avail": "full" if q_by >= qty else "partial" if q_by > 0 else "none", "q_by": q_by, "qty": qty,
                 "full_days": full_days, "city": dest["city"], "freight": fr["cost"], "freight_included": local,
                 "payment": self.v["payment_terms"], "sourced": bool(p.get("sourced")),
                 "prefs": [(w, _rng(self.v["id"], p["sku"], "pref", w).random() < 0.7) for w in msg.get("preferences") or []]}
        quote["preferences"] = [{"wish": w, "can_meet": ok} for w, ok in facts["prefs"]]
        text = voice.vendor_quotation(self.persona, self._to(msg), tr, facts)
        return self._out(text, {"type": "quotation", "quote": quote}, delay, "quotation", facts)

    def _quote(self, p, state, now, revision):
        qty = state["qty"]
        unit = state["unit_price"]
        subtotal = unit * qty
        gst = subtotal * p["gst_pct"] / 100
        freight = 0 if state["freight_included"] else state["freight"]
        return {
            "revision": revision, "sku": p["sku"], "product": p["name"], "brand": p.get("brand"), "specs": p["specs"],
            "unit": p["unit"], "quantity": qty, "unit_price": unit, "list_price": p["list_price"],
            "subtotal": round(subtotal), "gst_pct": p["gst_pct"], "gst": round(gst), "freight": round(freight),
            "freight_included": state["freight_included"], "total": round(subtotal + gst + freight),
            "total_after_gst": round(subtotal + gst), "per_unit_landed": round((subtotal + gst + freight) / qty, 2),
            "delivery_date": state["full_date"],
            "ready_stock": min(int(p["stock"]), qty), "qty_by_required_date": state["q_by"], "full_qty_days": state["full_days"], "full_qty_date": state["full_date"],
            "transit_days": state["transit"], "distance_km": state["km"], "freight_mode": state["mode"],
            "payment_terms": state.get("payment_terms") or self.v["payment_terms"], "warranty_months": p["warranty_months"] + state.get("warranty_extra", 0),
            "validity_days": 15,
            "quoted_at": now.isoformat(), "final": state.get("final", False),
        }

    def _counter(self, msg, state, now):
        rng = _rng(self.v["id"], msg.get("rfq_id"), "counter", state.get("round", 0))
        p = next(x for x in self.v["products"] if x["sku"] == state["sku"])
        qty = state["qty"]
        floor = self._floor(p, qty)
        cur = state["unit_price"]
        t = float(msg["target_unit_price"])
        state["round"] = state.get("round", 0) + 1
        delay = self._delay(rng, "reply_delay_days")
        tr = voice.rng_for(self.v["id"], msg.get("rfq_id"), "say-counter", state["round"])
        fk = ""
        if msg.get("ask_freight_included") and not state["freight_included"]:
            if self.neg["freight_flex"] == "full":
                state["freight_included"] = True
                fk = "full"
            elif self.neg["freight_flex"] == "partial" and not state.get("freight_halved"):
                state["freight"] = round(state["freight"] / 2)
                state["freight_halved"] = True
                fk = "half"
            else:
                fk = "no"
        freight_note = voice.freight_note(fk, tr)
        me, to = self.persona, self._to(msg)
        if t >= cur:
            state["final"] = True
            facts = {"price": cur, "freight_note": freight_note}
            kind, text = "accept", voice.vendor_accept(me, to, tr, facts)
        elif t >= floor and (cur - t) / cur <= 0.03 and not state.get("final"):
            # close to a deal: who gives the last bit depends on the person, as in real life
            style = self.neg.get("style", "moderate")
            p_accept = {"flexible": 0.6, "moderate": 0.35, "firm": 0.12}.get(style, 0.35)
            p_split = {"flexible": 0.25, "moderate": 0.35, "firm": 0.33}.get(style, 0.35)
            roll = rng.random()
            state["final"] = True
            if roll < p_accept:
                state["unit_price"] = _round_price(t)
                facts = {"price": state["unit_price"], "freight_note": freight_note}
                kind, text = "accept", voice.vendor_accept(me, to, tr, facts)
            elif roll < p_accept + p_split and _round_price((cur + t) / 2) < cur:
                state["unit_price"] = _round_price(max(floor, (cur + t) / 2))
                facts = {"price": state["unit_price"], "old": cur, "target": t, "freight_note": freight_note}
                kind, text = "final_offer", voice.vendor_split(me, to, tr, facts)
            else:
                sweet = self._sweetener(rng, state, p)  # holds the price, maybe with something else thrown in
                facts = {"price": cur, "target": t, "below_cost": False, "freight_note": freight_note, "sweetener": sweet}
                kind, text = "final_offer", (voice.vendor_hold_sweet(me, to, tr, facts) if sweet else voice.vendor_final(me, to, tr, facts))
        elif state.get("final"):
            # asked again after "final": mostly they hold; sometimes a last small cut to close the deal
            give = rng.random() < {"flexible": 0.5, "moderate": 0.3, "firm": 0.1}.get(self.neg.get("style", "moderate"), 0.3)
            new = _round_price(max(floor, cur - 0.25 * (cur - max(t, floor)))) if give else cur
            state["unit_price"] = new
            facts = {"price": new, "target": t, "below_cost": t < floor, "freight_note": freight_note}
            kind, text = "final_offer", voice.vendor_final(me, to, tr, facts)
        elif state["round"] > 1 and self.neg.get("style") == "firm" and rng.random() < 0.35:
            # a firm seller sometimes doesn't move at all this round
            facts = {"new": cur, "old": cur, "target": t, "freight_note": freight_note}
            kind, text = "revised_quotation", voice.vendor_hold(me, to, tr, facts)
        else:
            new = max(floor, cur - self.neg["concession"] * (cur - max(t, floor)))
            new = _round_price(new)
            state["unit_price"] = new
            last = state["round"] >= self.neg["max_rounds"] or new <= floor * 1.005
            state["final"] = last
            if last:
                kind = "final_offer"
                facts = {"price": new, "target": t, "below_cost": t < floor, "freight_note": freight_note}
                text = voice.vendor_final(me, to, tr, facts)
            else:
                kind = "revised_quotation"
                facts = {"new": new, "old": cur, "target": t, "freight_note": freight_note}
                text = voice.vendor_revised(me, to, tr, facts)
        quote = self._quote(p, state, now, revision=state["round"] + 1)
        return self._out(text, {"type": kind, "quote": quote}, delay, kind, facts)

    def _sweetener(self, rng, state, p) -> str:
        """Instead of the last price cut, something else of value (what Indian suppliers commonly offer)."""
        if rng.random() < 0.4:
            return ""
        opts = []
        if not state["freight_included"]:
            opts.append("freight")
        if re.search(r"advance|before dispatch|against delivery", self.v["payment_terms"], re.I) and not state.get("payment_terms"):
            opts.append("credit")
        if not state.get("warranty_extra"):
            opts.append("warranty")
        if not opts:
            return ""
        k = rng.choice(opts)
        if k == "freight":
            state["freight_included"] = True
            return "freight"
        if k == "credit":
            state["payment_terms"] = "30 days credit"
            return "credit"
        state["warranty_extra"] = 6
        return "warranty"

    def _capacity(self, msg, state, now):
        rng = _rng(self.v["id"], msg.get("rfq_id"), "cap", msg["required_by"])
        p = next(x for x in self.v["products"] if x["sku"] == state["sku"])
        delay = round(rng.uniform(0.1, 0.5), 2)
        days = (datetime.fromisoformat(msg["required_by"]) - now).total_seconds() / 86400 - delay
        q = min(state["qty"], self.qty_by(p, days, state["transit"]))
        full = self.days_for(p, state["qty"], state["transit"])
        state.update(q_by=q, full_days=full, full_date=(now + timedelta(days=full)).date().isoformat())
        facts = {"date": msg["required_by"], "q": q, "qty": state["qty"], "full_days": full, "price": state["unit_price"]}
        text = voice.vendor_capacity(self.persona, self._to(msg), voice.rng_for(self.v["id"], msg.get("rfq_id"), "say-cap", msg["required_by"]), facts)
        return self._out(text, {"type": "capacity_reply", "qty_by_required_date": q, "full_qty_days": full,
                                "full_qty_date": (now + timedelta(days=full)).date().isoformat(), "required_by": msg["required_by"]},
                         delay, "capacity_reply", facts)

    def _po(self, msg, state, now):
        rng = _rng(self.v["id"], msg["po_id"], "po")
        p = next(x for x in self.v["products"] if x["sku"] == state["sku"])
        qty = int(msg["quantity"])
        days = self.days_for(p, qty, state["transit"])
        promised = now + timedelta(days=days)
        delay = 0 if rng.random() < self.rel["on_time_prob"] else rng.randint(*self.rel["delay_days"])
        early = 0
        if not delay and rng.random() < 0.45 * self.rel["on_time_prob"]:
            early = min(rng.randint(1, 3), max(0, days - state["transit"] - 1))  # a good vendor sometimes beats its own date
        actual = promised + timedelta(days=delay - early)
        # a less honest vendor may ask for more money than the PO before dispatch ("raw material went up")
        extra_pct = round(rng.uniform(3, 8), 1) if rng.random() < (1 - self.rel["honesty"]) * 0.5 else 0
        damaged = int(qty * rng.uniform(0.005, 0.03)) if rng.random() < self.rel["damage_rate"] * 10 else 0
        honest = rng.random() < self.rel["honesty"]
        dispatch = actual - timedelta(days=state["transit"])
        hidden = {
            "promised": promised.isoformat(), "actual": actual.isoformat(), "delay_days": delay, "early_days": early, "damaged": damaged,
            "extra_pct": extra_pct, "unit_price": msg["unit_price"], "quantity": qty,
            "dispatch": dispatch.isoformat(),
            "production_start": (now + timedelta(days=p["supply"]["start_lag_days"])).isoformat() if qty > p["stock"] else None,
            # an honest vendor reveals a slip as soon as it knows; otherwise only once the promised date has passed
            "disclose_at": (min(dispatch, promised) - timedelta(days=2)).isoformat() if honest else promised.isoformat(),
        }
        facts = {"po_id": msg["po_id"], "qty": qty, "unit": p["unit"], "price": msg["unit_price"], "city": msg["destination_city"], "date": promised.isoformat()}
        text = voice.vendor_order_ack(self.persona, self._to(msg), voice.rng_for(self.v["id"], msg["po_id"], "say-po"), facts)
        return self._out(text, {"type": "order_ack", "promised": promised.isoformat()}, round(rng.uniform(0.1, 0.4), 2), "order_ack", facts, hidden=hidden)

    def _delivery(self, msg, state, now):
        h = msg["hidden"]
        rng = _rng(self.v["id"], msg["po_id"], "status", now.date().isoformat())
        actual, promised = datetime.fromisoformat(h["actual"]), datetime.fromisoformat(h["promised"])
        dispatch = datetime.fromisoformat(h["dispatch"])
        reveal = now >= datetime.fromisoformat(h["disclose_at"])
        eta = actual if reveal else max(promised, now + timedelta(hours=12)) if now < actual else actual
        if now >= actual:
            stage = "delivered"
        elif now >= dispatch:
            stage = "in_transit"
        elif h.get("production_start") and now >= datetime.fromisoformat(h["production_start"]):
            stage = "in_production"
        else:
            stage = "confirmed"
        facts = {"stage": stage, "eta": eta.isoformat(), "delivered": actual.isoformat(), "dispatch": dispatch.isoformat(),
                 "promised": promised.isoformat(), "damaged": h["damaged"] if stage == "delivered" else 0,
                 "delay": h["delay_days"] if reveal and h["delay_days"] > 0 else 0}
        text = voice.vendor_delivery(self.persona, self._to(msg), voice.rng_for(self.v["id"], msg["po_id"], "say-status", now.isoformat()), facts)
        demand = None
        if h.get("extra_pct") and not msg.get("extra_raised") and stage in ("in_transit", "delivered", "in_production", "confirmed") \
                and now >= dispatch - timedelta(days=3):
            per = round(h["unit_price"] * h["extra_pct"] / 100, 2)
            demand = {"pct": h["extra_pct"], "per_unit": per, "total": round(per * h["quantity"])}
            r2 = _rng(self.v["id"], msg["po_id"], "extra")
            text += "\n\n" + r2.choice([
                f"One more thing: raw material rates have gone up, so we need {_money(per)} extra per unit ({h['extra_pct']}%) before dispatch. Please confirm.",
                f"Also, transport and material costs increased after your PO. We'll have to add {_money(per)} per unit, total {_money(demand['total'])}. Kindly approve.",
                f"Sir, small request: our cost has increased {h['extra_pct']}%, so please consider {_money(per)} extra per unit, otherwise dispatch may get delayed."])
        return self._out(text, {"type": "delivery_status", "stage": stage, "eta": eta.isoformat(),
                                "delivered_at": actual.isoformat() if stage == "delivered" else None,
                                "damaged": h["damaged"] if stage == "delivered" else 0, "extra_demand": demand},
                         round(rng.uniform(0.05, 0.25), 2), "delivery_status", facts)

    def _complaint(self, msg, now):
        """A claim on a delivered order (damage, short supply, wrong item...). The vendor knows what really happened (its hidden
        delivery record) and answers by its character: an honest one accepts a fair claim, may ask for evidence first, and
        disputes only what didn't happen; a less honest one stalls or disputes."""
        h = msg.get("hidden") or {}
        rng = _rng(self.v["id"], msg["po_id"], "claim", msg["type"], msg.get("round", 0))
        honesty = self.rel["honesty"]
        claimed = int(msg["qty"])
        real = int(h.get("damaged") or 0) if msg["issue"] in ("damaged", "defective") else None
        unit = float(msg["unit_total"])
        evidence = msg["type"] == "complaint_evidence" or bool(msg.get("photos"))  # photos with the complaint count as evidence
        if real is not None and real == 0 and rng.random() < 0.8:
            real = claimed if rng.random() < honesty else 0  # damage at site unloading is common and not in their records
        fair = claimed if real is None else min(claimed, max(real, 0))
        if fair == 0:
            decision = "disputed" if (evidence or rng.random() > honesty) else "evidence_needed"
        elif fair < claimed:
            decision = "partial" if (evidence or rng.random() < honesty) else "evidence_needed"
        elif not evidence and rng.random() > 0.35 + 0.6 * honesty:
            decision = "evidence_needed"
        elif msg.get("remedy") == "refund" and rng.random() < 0.3:
            decision = "counter_replacement"
        else:
            decision = "accepted"
        qty = fair if decision in ("accepted", "partial", "counter_replacement") else 0
        facts = {"po_id": msg["po_id"], "decision": decision, "qty": qty, "claimed": claimed, "amount": round(qty * unit),
                 "remedy": msg.get("remedy") or "replacement", "days": rng.randint(5, 14)}
        text = voice.vendor_complaint_reply(self.persona, self._to(msg), voice.rng_for(self.v["id"], msg["po_id"], "say-claim", decision), facts)
        return self._out(text, {"type": "complaint_reply", **facts}, round(rng.uniform(0.1, 0.6), 2), "complaint_reply", facts)

    def _catalogue(self, msg):
        ptype = msg.get("product_type")
        items = [p for p in self.v["products"] if not ptype or p["type"] == ptype]
        lines = [f"{p['name']} ({p['sku']}): {_money(p['list_price'])} list, {p['stock']:,} in stock" for p in items]
        return {"text": "; ".join(lines) or "We don't carry that.", "data": {"type": "catalogue",
                "items": [{k: p[k] for k in ("sku", "name", "specs", "list_price", "stock", "unit", "moq", "warranty_months")} for p in items]},
                "delay_days": 0.05}
