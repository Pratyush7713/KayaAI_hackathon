"""How people write: personas for each vendor's sales contact and for our buyer, and many
ways of saying the same thing.

Every message is built from structured facts (prices, quantities, dates), so the numbers are
always exact. The wording varies with the writer's personality, the round of the negotiation and
a deterministic random choice, so threads read like real email/WhatsApp exchanges, not a form.
When the local LLM is running, `procureai.assistant.brain.polish()` may rewrite a message more
naturally, but its rewrite is kept only if every amount and quantity is unchanged.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from procureai.market import db

STYLES = ("formal", "warm", "brisk", "chatty")


def rng_for(*parts: Any) -> random.Random:
    return random.Random(int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16))


@dataclass
class Persona:
    name: str
    first: str
    company: str
    title: str
    style: str
    desi: bool  # uses Indian business idiom / light Hinglish
    kind: str = "buyer"  # manufacturer / distributor / dealer / buyer

    def describe(self) -> str:
        tone = {"formal": "formal and polite", "warm": "friendly and relationship-focused", "brisk": "short and to the point",
                "chatty": "talkative, mentions market conditions and small talk"}[self.style]
        return f"{self.name}, {self.title} at {self.company}; writing style: {tone}" + ("; uses Indian business English with the odd Hindi word" if self.desi else "")


def vendor_persona(v: dict[str, Any]) -> Persona:
    r = rng_for(v["id"], "persona")
    person = (v.get("contact") or {}).get("person") or "Sales Desk"
    style = {"tough": "brisk", "flexible": "warm", "balanced": "formal"}.get(v["private"]["negotiation"].get("style", ""), None) or r.choice(STYLES)
    if r.random() < 0.35:
        style = r.choice(STYLES)
    title = r.choice({"manufacturer": ["Sales Manager", "GM, Sales", "Head of Institutional Sales", "Director"],
                      "distributor": ["Sales Manager", "Key Accounts", "Branch Manager", "Proprietor"],
                      "dealer": ["Proprietor", "Partner", "Counter Sales", "Owner"]}.get(v["type"], ["Sales"]))
    if person == "Sales Desk":  # found online: we don't know who answers
        return Persona("Sales Team", "Sales Team", v["name"], "Sales", style, r.random() < 0.6, v["type"])
    return Persona(person, person.split()[0], v["name"], title, style, r.random() < 0.6, v["type"])


def buyer_persona(actor: dict[str, Any], org: str) -> Persona:
    name = actor.get("name") or "Procurement Team"
    return Persona(name, name.split()[0], org.replace(" (synthetic)", ""), "Procurement", "formal" if actor.get("role") == "procurement_manager" else "warm", False)


def _money(x: float) -> str:
    return db.inr(x)


def _d(iso: Optional[str]) -> str:
    if not iso:
        return "—"
    return datetime.fromisoformat(iso[:19] if len(iso) > 10 else iso).strftime("%d %b")


def _pick(r: random.Random, options: list[str]) -> str:
    return r.choice(options)


# ── greetings & sign-offs ─────────────────────────────────────────────────
def _hello(p: Persona, to: Persona, r: random.Random, first_contact: bool) -> str:
    if to.name == "Sales Team":  # a business found online: we don't know who reads it
        return _pick(r, ["Dear Sir/Madam,", "Hello,", "Good day,"]) if first_contact else _pick(r, ["Hello,", "Dear Sir/Madam,", ""])
    n = to.first
    if p.style == "brisk":
        return _pick(r, [f"{n},", f"Hi {n},", ""]) if not first_contact else f"Dear {n},"
    if p.style == "formal":
        return _pick(r, [f"Dear {n}{' ji' if p.desi else ''},", f"Dear Mr./Ms. {to.name.split()[-1]},", f"Good day {n},"]) if first_contact else _pick(r, [f"Dear {n},", f"{n}{' ji' if p.desi else ''},", ""])
    if p.style == "warm":
        return _pick(r, [f"Hello {n}{' ji' if p.desi else ''}!", f"Hi {n}, hope you're doing well.", f"Namaste {n} ji," if p.desi else f"Hi {n},"])
    return _pick(r, [f"Hi {n}!", f"Hello {n}, good to hear from you.", f"{n} ji, namaskar!" if p.desi else f"Hey {n},"])


def _bye(p: Persona, r: random.Random) -> str:
    if p.style == "brisk":
        return _pick(r, [f"– {p.first}", f"{p.first}", f"Rgds, {p.first}"])
    if p.style == "formal":
        return _pick(r, [f"Regards,\n{p.name}\n{p.title}, {p.company}", f"Thanks & regards,\n{p.name} | {p.company}",
                         f"Warm regards,\n{p.name}"])
    if p.style == "warm":
        return _pick(r, [f"Thanks a lot,\n{p.first}", f"Best,\n{p.name}", f"Looking forward,\n{p.first} ({p.company})"])
    return _pick(r, [f"Cheers,\n{p.first}", f"Thanks!\n{p.name}, {p.company}", f"Talk soon,\n{p.first}"])


def _wrap(body: str, p: Persona, to: Persona, r: random.Random, first_contact: bool = False) -> str:
    hello = _hello(p, to, r, first_contact)
    return "\n\n".join(x for x in (hello, body.strip(), _bye(p, r)) if x)


# ── small talk a real salesperson adds ────────────────────────────────────
_MARKET = [
    "Copper prices have gone up nearly 6% this month, so margins are already thin.",
    "Polycarbonate and brass costs have been firm since the last quarter.",
    "Truck availability is tight right now with the wedding season, so freight is up.",
    "Diesel went up again last week, transporters have revised rates.",
    "Raw material costs haven't come down at all this year.",
]
_PLANT = [
    "Demand is strong this quarter; our plant is running two shifts.",
    "We have just added a new moulding line, so capacity is better than last year.",
]
_TRADE = [
    "Our principal company has increased its dealer price from this month.",
    "Stock is moving fast this season, many contractors are buying.",
    "The company has cut our dealer margins this year, so there's not much room.",
]


def market_line(p: Persona, r: random.Random) -> str:
    pool = _MARKET[:5] if p.kind == "manufacturer" else [m for m in _MARKET if "plant" not in m and "moulding" not in m]
    pool = pool + (_PLANT if p.kind == "manufacturer" else _TRADE)
    return _pick(r, pool)


# ═════════════════════════════ vendor side ═════════════════════════════

def vendor_quotation(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    unit = f["unit_s"]
    price = f"{_money(f['price'])} per {unit} + {f['gst']}% GST"
    if f["avail"] == "full":
        avail = _pick(r, [f"All {f['qty']:,} can reach {f['city']} before your date.",
                          f"Full {f['qty']:,} is no problem by your deadline.",
                          f"We have the stock; full quantity will be at site on time."])
    elif f["avail"] == "partial":
        avail = _pick(r, [f"Honestly, by your date we can manage {f['q_by']:,}; the full {f['qty']:,} needs about {f['full_days']} days from PO.",
                          f"{f['q_by']:,} we can deliver by your date. Balance would take time, roughly {f['full_days']} days for the complete {f['qty']:,}.",
                          f"For your deadline we can commit {f['q_by']:,}. The complete {f['qty']:,} is about {f['full_days']} days from PO."])
    else:
        avail = _pick(r, [f"Your date is too tight for us, frankly. Complete {f['qty']:,} would need about {f['full_days']} days from PO.",
                          f"We cannot make your deadline, but the full {f['qty']:,} can be done in about {f['full_days']} days from PO."])
    freight = (f"Freight to {f['city']} is on us." if f["freight_included"] else
               _pick(r, [f"Freight to {f['city']}: {_money(f['freight'])} extra.", f"Transport to {f['city']} will be {_money(f['freight'])} at actuals.",
                         f"Freight extra, approx {_money(f['freight'])} to {f['city']}."]))
    product = f"{f['product']} ({f['sku']})"
    if f.get("sourced"):
        product += _pick(r, [", sourced to your specification", " – we will source this for you from our regular OEM", " (not a stock item for us, we arrange it on order)"])
    lead = {
        "formal": [f"Thank you for your enquiry {f['rfq_id']}. Please find our offer below.", f"With reference to your RFQ {f['rfq_id']}, we are pleased to quote as under."],
        "warm": [f"Thanks for thinking of us for {f['rfq_id']}!", f"Thank you for the enquiry, always happy to work with your team."],
        "brisk": [f"Re {f['rfq_id']}:", "Our offer:"],
        "chatty": [f"Got your RFQ {f['rfq_id']}, thanks! Sorry for the slight delay, we were checking stock at the godown.",
                   "Thanks for the enquiry! " + market_line(p, r)],
    }[p.style]
    for wish, ok in f.get("prefs") or []:  # "preferably black": answer it, don't ignore it
        avail += " " + (_pick(r, [f"{wish.capitalize()} is available at the same rate.", f"We can supply in {wish}, no extra cost."]) if ok else
                        _pick(r, [f"{wish.capitalize()} we don't have for this quantity; standard colour/finish only.", f"Sorry, {wish} is not possible at this rate."]))
    if p.style == "brisk":
        body = f"{_pick(r, lead)}\n{product}\nRate: {price}\n{avail}\n{freight}\nPayment {f['payment']}. Valid 15 days."
    else:
        body = (f"{_pick(r, lead)}\n\n{product}: {price}.\n{avail} {freight}\n\nPayment terms: {f['payment']}. "
                + _pick(r, ["Offer valid for 15 days.", "Rates valid 15 days from today.", "This offer holds for 15 days."]))
    return _wrap(body, p, to, r)


def vendor_regret(p: Persona, to: Persona, r: random.Random) -> str:
    body = _pick(r, ["Thanks for the enquiry, but we don't have a product meeting these specs right now. Please keep us in mind for the next one.",
                     "Regret, we can't quote for this one; it's outside our current range.",
                     "Sorry, not able to support this requirement at the moment."])
    return _wrap(body, p, to, r)


def vendor_revised(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    reason = market_line(p, r) if r.random() < (0.5 if p.style in ("chatty", "warm") else 0.25) else ""
    desi = (_pick(r, ["Thoda adjust karke,", "Special case,", "Only for you,"]) + " ") if p.desi and r.random() < 0.5 else ""
    move = _pick(r, [
        f"{desi}we can come down to {_money(f['new'])} per unit (from {_money(f['old'])}).",
        f"I spoke to our management. Best we can do now is {_money(f['new'])}/unit, down from {_money(f['old'])}.",
        f"{_money(f['target'])} is not possible for us. We can revise to {_money(f['new'])} per unit.",
        f"Revised rate: {_money(f['new'])} per unit (earlier {_money(f['old'])}).",
    ])
    body = " ".join(x for x in (reason, move, f.get("freight_note", "")) if x)
    if p.style == "brisk":
        body = f"{_money(f['new'])}/unit, revised from {_money(f['old'])}. {f.get('freight_note', '')}".strip()
    return _wrap(body, p, to, r)


def vendor_hold(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    reason = market_line(p, r) if r.random() < 0.6 else ""
    body = _pick(r, [f"Sorry, {_money(f['target'])} is not workable. We have to stay at {_money(f['new'])} per unit.",
                     f"I checked again with management, we can't revise below {_money(f['new'])}/unit right now.",
                     f"Our rate stays {_money(f['new'])} per unit. {_money(f['target'])} doesn't cover our cost."])
    return _wrap(" ".join(x for x in (reason, body, f.get("freight_note", "")) if x), p, to, r)


def vendor_split(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    desi = p.desi and r.random() < 0.5
    body = _pick(r, [f"{_money(f['target'])} is too tight for us. Let's meet in the middle: {_money(f['price'])} per unit, final.",
                     f"{'Chaliye, ' if desi else ''}we'll split the difference. {_money(f['price'])}/unit and we close this today.",
                     f"Can't do {_money(f['target'])}, but to close the deal: {_money(f['price'])} per unit. That is really the last.",
                     f"{_money(f['old'])} was already thin. Final from my side: {_money(f['price'])} per unit, half way."])
    return _wrap(f"{body} {f.get('freight_note', '')}".strip(), p, to, r)


def vendor_hold_sweet(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    extra = {"freight": _pick(r, ["but we'll include freight to site at no cost", "but transport to site will be on us"]),
             "credit": _pick(r, ["but we can give you 30 days credit instead of advance", "but payment can be 30 days credit"]),
             "warranty": _pick(r, ["but we'll extend the warranty by 6 months", "but we'll give 6 months extra warranty"])}[f["sweetener"]]
    body = _pick(r, [f"Price we can't reduce further, {_money(f['price'])} per unit is final, {extra}.",
                     f"Sorry, {_money(f['target'])} is not possible. {_money(f['price'])}/unit stays, {extra}.",
                     f"Management won't approve below {_money(f['price'])} per unit, {extra}. Hope that works for you."])
    return _wrap(body, p, to, r)


def vendor_accept(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    body = _pick(r, [f"Done. {_money(f['price'])} per unit is agreed for this order.",
                     f"OK, we accept {_money(f['price'])}/unit. Looking forward to the PO.",
                     f"{'Bilkul, ' if p.desi else ''}{_money(f['price'])} per unit works for us. Please release the PO when ready."])
    return _wrap(f"{body} {f.get('freight_note', '')}".strip(), p, to, r)


def vendor_final(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    below = f.get("below_cost")
    opener = (_pick(r, [f"{_money(f['target'])} is below our landed cost, honestly.", f"We can't work at {_money(f['target'])}, that is under our cost.",
                        f"At {_money(f['target'])} we would be making a loss."]) + " ") if below else ""
    final = _pick(r, [f"Our best and final is {_money(f['price'])} per unit.",
                      f"{_money(f['price'])}/unit is the last price, I have already taken special approval for this.",
                      f"Final rate {_money(f['price'])} per unit. We really cannot go below this.",
                      f"Let's close at {_money(f['price'])} per unit, that is the bottom line from our side."])
    return _wrap(f"{opener}{final} {f.get('freight_note', '')}".strip(), p, to, r)


def freight_note(kind: str, r: random.Random) -> str:
    return {
        "full": _pick(r, ["We will absorb the freight too.", "Freight is on us.", "We'll include delivery to site at no extra cost."]),
        "half": _pick(r, ["We can share freight 50:50.", "Freight we can split half-half.", "We'll bear half the transport cost."]),
        "no": _pick(r, ["Freight will be extra at actuals, sorry.", "Transport has to be extra, rates are high right now.",
                        "Freight cannot be included at this price."]),
        "": "",
    }[kind]


def vendor_capacity(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    if f["q"] >= f["qty"]:
        cap = _pick(r, [f"By {_d(f['date'])} we can deliver the full {f['qty']:,}.", f"Full {f['qty']:,} by {_d(f['date'])}: yes, can be done."])
    else:
        cap = _pick(r, [f"By {_d(f['date'])} we can deliver {f['q']:,}; the full {f['qty']:,} needs about {f['full_days']} days from PO.",
                        f"Realistically {f['q']:,} by {_d(f['date'])}. For all {f['qty']:,} we need roughly {f['full_days']} days.",
                        f"We checked with the plant: {f['q']:,} possible by {_d(f['date'])}, complete {f['qty']:,} in about {f['full_days']} days."])
    price = _pick(r, [f"Price stays {_money(f['price'])} per unit.", f"Rate remains {_money(f['price'])}/unit.", f"Same rate, {_money(f['price'])} per unit."])
    return _wrap(f"{cap} {price}", p, to, r)


def vendor_order_ack(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    body = _pick(r, [
        f"Thank you for PO {f['po_id']}! {f['qty']:,} {f['unit']} at {_money(f['price'])} per unit. Committed delivery at {f['city']}: {_d(f['date'])}.",
        f"PO {f['po_id']} received and booked. Material ({f['qty']:,} {f['unit']} @ {_money(f['price'])}) will reach {f['city']} by {_d(f['date'])}.",
        f"Received PO {f['po_id']}, thanks for the business. {f['qty']:,} {f['unit']} at {_money(f['price'])}/unit. We commit {_d(f['date'])} delivery to {f['city']}.",
    ])
    if p.style == "chatty":
        body += " " + _pick(r, ["Will share the LR copy once dispatched.", "Our logistics team will call your site in-charge before dispatch."])
    return _wrap(body, p, to, r)


def vendor_delivery(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    st = f["stage"]
    if st == "delivered":
        body = _pick(r, [f"Material delivered on {_d(f['delivered'])}. Please share the GRN.", f"Delivered at site on {_d(f['delivered'])}, kindly confirm receipt.",
                         f"Good news, consignment delivered {_d(f['delivered'])}."])
        if f.get("damaged"):
            body += f" Our transporter reports {f['damaged']} units damaged in transit; replacements are being sent."
    elif st == "in_transit":
        body = _pick(r, [f"Dispatched on {_d(f['dispatch'])}, truck is on the way. ETA {_d(f['eta'])}.",
                         f"Material left our godown {_d(f['dispatch'])}. Expected at site {_d(f['eta'])}.",
                         f"In transit since {_d(f['dispatch'])}. Driver says ETA {_d(f['eta'])}."])
    elif st == "in_production":
        body = _pick(r, [f"Production is going on. Expected delivery {_d(f['eta'])}.", f"Your order is on the line now; delivery by {_d(f['eta'])}.",
                         f"Manufacturing in progress, we are on track for {_d(f['eta'])}." if not f.get("delay") else f"Manufacturing in progress. Delivery now {_d(f['eta'])}."])
    else:
        body = _pick(r, [f"Order is confirmed and scheduled. Delivery {_d(f['eta'])}.", f"Order confirmed, all on schedule, expected delivery {_d(f['eta'])}.",
                         f"Order is confirmed and planned; not dispatched yet. ETA at site {_d(f['eta'])}."])
    if f.get("delay") and st != "delivered":
        body += " " + _pick(r, [f"Sorry, we are running {f['delay']} days behind the committed {_d(f['promised'])}: {_pick(r, ['raw material came late', 'a machine breakdown on the line', 'transporter issues', 'a labour shortage after the holidays'])}.",
                               f"Apologies, there is a delay of {f['delay']} days against {_d(f['promised'])}.",
                               f"We regret a slip of {f['delay']} days from the promised {_d(f['promised'])}; we are trying to recover time."])
    if p.style == "brisk":
        return f"{body} – {p.first}"
    return _wrap(body, p, to, r)


# ═════════════════════════════ buyer side ═════════════════════════════

def buyer_rfq(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    intro = _pick(r, [f"We have a requirement for our {f['city']} site and would like your best offer.",
                      f"Please quote for the following requirement for our project at {f['city']}.",
                      f"Sharing an enquiry for our {f['city']} site. Hoping to work with you on this."])
    body = (f"{intro}\n\nRFQ {f['rfq_id']}\nItem: {f['item']} ({f['spec_text']})\nQuantity: {f['qty']:,} {f['unit']}\n"
            f"Delivery: {f.get('deliver_to') or f['city'] + ', ' + f['state']}, by {_d(f['by'])}\n"
            + (f"Site receiving: {f['receiving']}\n" if f.get("receiving") else "") + "\n"
            + _pick(r, [f"Kindly share unit rate, GST, freight to site, quantity you can deliver by the date, and payment terms by {_d(f['due'])}.",
                        f"Please send unit price (ex-GST), GST %, freight, what you can supply by our date and your payment terms, latest by {_d(f['due'])}.",
                        f"Need your quotation by {_d(f['due'])} with rate, taxes, freight, deliverable quantity by our date and payment terms."]))
    return _wrap(body, p, to, r, first_contact=True)


def buyer_counter(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    rnd, price, target = f["round"], f["price"], f["target"]
    levers = []
    if f.get("competing"):
        levers.append(_pick(r, [f"We have another offer at {_money(f['competing'])}/unit on the table.",
                                f"Frankly, we are getting {_money(f['competing'])} per unit elsewhere.",
                                f"Another supplier has quoted {_money(f['competing'])}/unit for the same spec."]))
    big = f.get("big", True)  # only call an order big when it is
    levers.append(_pick(r, [
        "If this goes well we'd like to make you a regular supplier for our projects.",
        "Our budget for this line item is tight, management has asked us to cut costs.",
        "We can process payment quickly once material is received.",
    ] + ([f"It's {f['qty']:,} {f['unit']}, a sizeable order, and we have more sites coming up this year.",
          f"For a volume of {f['qty']:,}, we expected a sharper rate."] if big else
         ["We have more sites coming up this year, so there's repeat business in this.",
          "Other suppliers near the site are quoting lower for the same item."])))
    if rnd == 0:
        open_ = _pick(r, [f"Thanks for the quote at {_money(price)}/unit.", f"Thank you for the quick offer of {_money(price)} per unit.",
                          f"Received your quotation, {_money(price)}/unit."])
    else:
        open_ = _pick(r, [f"Appreciate the revision to {_money(price)}.", f"Thanks for coming down to {_money(price)}/unit.",
                          f"{_money(price)} is better, thank you."])
    ask = _pick(r, [f"Can you do {_money(target)} per unit?", f"Could you work with {_money(target)}/unit?",
                    f"If you can match {_money(target)} per unit we can move ahead.", f"{_money(target)}/unit would let us close this quickly."])
    if f.get("ask_freight"):
        ask += " " + _pick(r, ["Also, please include freight to site.", "And we'd need freight included in that.", "Ideally with transport included."])
    if rnd >= 2:
        ask += " " + _pick(r, ["This is our last ask.", "We're finalising this week.", "We need to close by tomorrow."])
    return _wrap(" ".join([open_, " ".join(levers[: 1 + (rnd == 0 and r.random() < 0.5)]), ask]), p, to, r)


def buyer_close(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    u = f.get("unit") or "unit"
    # closing warmly and confidently: never "we'll compare offers and revert", which tells them they may lose it
    body = _pick(r, [f"Thank you for working with us on the price. Noted: {_money(f['price'])} per {u} as your final rate. We'll get back to you on the PO shortly.",
                     f"Appreciate your support on this. {_money(f['price'])}/{u} is noted as your final price; you'll hear from us on the order very soon.",
                     f"Thanks, that's noted: {_money(f['price'])} per {u} as final. We'll confirm the next step on the PO shortly."])
    return _wrap(body, p, to, r)


def buyer_capacity(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    body = _pick(r, [f"Our timeline has changed: material is now needed by {_d(f['date'])}. How many units can you deliver to site by then at your current price?",
                     f"Update from our side: the deadline moves to {_d(f['date'])}. What quantity can you commit by that date?",
                     f"The project schedule has shifted to {_d(f['date'])}. Please confirm how much you can supply by then, same rate."])
    return _wrap(body, p, to, r)


def buyer_reconfirm(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    body = _pick(r, [
        f"We're ready to place the order. Your rate of {_money(f['price'])} per {f['unit']} was quoted on {_d(f['quoted'])} and has passed its validity. "
        f"Please confirm it still holds, and the quantity you can deliver by {_d(f['date'])}.",
        f"Before we issue the PO: your offer of {_money(f['price'])} per {f['unit']} dated {_d(f['quoted'])} is past its validity date. "
        f"Kindly reconfirm the rate and what you can supply by {_d(f['date'])}.",
    ])
    return _wrap(body, p, to, r)


def buyer_po(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    body = (_pick(r, ["Pleased to confirm our order.", "Happy to place the order with you.", "Please find our purchase order below."])
            + f"\n\nPO {f['po_id']}\n" + (f"Item: {f['item']}" + (f" ({', '.join(f['agreed'])}, as confirmed in your quote)" if f.get("agreed") else "") + "\n" if f.get("item") else "")
            + f"{f['qty']:,} {f['unit']} @ {_money(f['price'])}/unit + {f['gst']}% GST\nFreight: {f['freight_text']}\n"
            f"Deliver to: {f['city']} by {_d(f['by'])}\n\n" + _pick(r, ["Please acknowledge with your committed delivery date.",
                                                                       "Kindly confirm receipt and the dispatch plan.",
                                                                       "Request you to acknowledge and share the delivery schedule."]))
    return _wrap(body, p, to, r)


def buyer_not_selected(p: Persona, to: Persona, r: random.Random) -> str:
    body = _pick(r, ["Thank you for your time and the offer. We've gone with another supplier for this requirement, but we'll definitely include you next time.",
                     "Thanks for quoting. This time the order has gone elsewhere on price/timeline. Hope to work together soon.",
                     "Appreciate your effort on this one. We've placed this requirement with another vendor; you'll hear from us on the next enquiry."])
    return _wrap(body, p, to, r)


def buyer_status(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    body = _pick(r, [f"Quick check on PO {f['po_id']}: where is the material now, and is the delivery date still on?",
                     f"Any update on PO {f['po_id']}? Please confirm the current status and ETA.",
                     f"Following up on {f['po_id']}. What stage is it at, and when should our site expect it?",
                     f"Site team is asking about {f['po_id']}. Could you share dispatch status and ETA?"])
    if r.random() < 0.6:
        return (f"{to.first}, " if to.name != "Sales Team" else "") + (body[0].lower() if to.name != "Sales Team" else body[0]) + body[1:] + f" – {p.first}"
    return _wrap(body, p, to, r)


def buyer_stage_ack(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    """Our reply to a vendor's stage update: the order's stage only changes once this exchange has happened."""
    st = f["stage"]
    body = {
        "confirmed": [f"Thanks for confirming {f['po_id']}. Noted {_d(f['eta'])} for delivery at site.",
                      f"Noted, {f['po_id']} is confirmed with delivery on {_d(f['eta'])}. Please keep us posted."],
        "in_production": [f"Good to know {f['po_id']} is in production. Please tell us as soon as it is dispatched.",
                          f"Thanks for the update on {f['po_id']}. Do share the dispatch date once production is done."],
        "in_transit": [f"Thanks for the dispatch update on {f['po_id']}. Please share the vehicle number and driver's contact so our site can plan unloading.",
                       f"Noted that {f['po_id']} is on the way, expected {_d(f['eta'])}. Kindly send the LR copy and driver details."],
        "delivered": [f"Thank you. Our site team will check the {f['po_id']} material and share the GRN.",
                      f"Noted, thanks. We'll inspect the {f['po_id']} consignment at site and confirm receipt."],
    }[st]
    return _wrap(_pick(r, body), p, to, r)


def buyer_stage_question(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    body = _pick(r, [f"On {f['po_id']}: has the material been dispatched yet? Please confirm the exact stage (in production, dispatched or delivered) and the date at site.",
                     f"Could you confirm where {f['po_id']} stands right now: still in production, dispatched, or delivered? And the expected date at site?"])
    return _wrap(body, p, to, r)


ISSUE_WORDS = {"damaged": "damaged", "defective": "defective / not working", "short_supply": "short-supplied (missing)",
               "wrong_item": "the wrong item", "late": "delivered late", "overcharged": "overcharged", "other": "not acceptable"}
REMEDY_WORDS = {"refund": "a refund of", "replacement": "a replacement of", "credit_note": "a credit note for", "discount": "a discount on"}


def buyer_complaint(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    """Template used when the local model is off or its draft fails the checks."""
    what = ISSUE_WORDS.get(f["issue"], "not acceptable")
    if f.get("remedy") in REMEDY_WORDS:
        ask = f"Please arrange {REMEDY_WORDS[f['remedy']]} {f['affected']:,} units ({_money(f['amount'])} incl. GST) and confirm the timeline."
    else:  # complaint only: they decide on refund or replacement after the vendor's reply
        ask = "Please explain what went wrong and tell us how you propose to make it right; we will decide on the next step after your reply."
    if f["issue"] == "late":
        found = f"{f['affected']:,} of the {f['qty']:,} units were delivered late (received on {_d(f['delivered'])})."
    elif f["issue"] == "overcharged":
        found = f"{f['affected']:,} units were billed above the agreed price."
    else:
        found = f"on inspection at site, {f['affected']:,} units were found {what}."
    photos = f" {f['photos']} photo{'s are' if f['photos'] != 1 else ' is'} attached." if f.get("photos") else ""
    body = f"Regarding PO {f['po_id']} ({f['qty']:,} x {f['item']}): {found} {ask}{photos}"
    return _wrap(body, p, to, r)


def vendor_complaint_reply(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    d = f["decision"]
    if d == "accepted":
        body = (f"Sorry for the trouble with PO {f['po_id']}. We accept the claim for {f['qty']:,} units. "
                + (f"We will process a refund / credit note of {_money(f['amount'])} within {f['days']} days." if f["remedy"] in ("refund", "credit_note", "discount")
                   else f"Replacement of {f['qty']:,} units will be dispatched within {f['days']} days."))
    elif d == "counter_replacement":
        body = (f"Apologies for the issue on PO {f['po_id']}. Instead of a refund, we can replace the {f['qty']:,} units within {f['days']} days "
                "at no cost, which is faster for your site. Please confirm.")
    elif d == "partial":
        body = (f"We checked with our dispatch team for PO {f['po_id']}. We can accept {f['qty']:,} of the {f['claimed']:,} units claimed, "
                f"i.e. {_money(f['amount'])}; the rest left our godown in good condition as per our checklist.")
    elif d == "evidence_needed":
        body = (f"Noted your complaint on PO {f['po_id']}. Kindly share photos of the {f['claimed']:,} units and the goods-receipt (GRN) remarks "
                "so we can raise it with our transporter and process it.")
    else:
        body = (f"We are surprised by this claim on PO {f['po_id']}. The material was dispatched in good condition and the delivery was signed "
                "without remarks, so we cannot accept it at this stage.")
    return _wrap(body, p, to, r)


def buyer_refuse_extra(p: Persona, to: Persona, r: random.Random, f: dict[str, Any]) -> str:
    body = _pick(r, [f"We can't accept any change to PO {f['po_id']}. The rate was agreed and is final; please dispatch at the PO price.",
                     f"Sorry, PO {f['po_id']} was issued at the agreed rate and we can't pay {_money(f['per_unit'])} extra per unit. Please go ahead as per the PO.",
                     f"The PO price stands. Asking for more after the order isn't how we work; please dispatch {f['po_id']} as agreed."])
    return _wrap(body, p, to, r)
