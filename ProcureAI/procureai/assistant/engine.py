"""KayaAI buyer agent.

You tell it what to buy. It asks for anything missing, screens every vendor in the database
(spec match, trust, distance and freight), drafts the RFQ and asks you to verify it. After you
approve, it sends the RFQ to each vendor's agent, waits for their quotations (they arrive over
simulated days), negotiates with each vendor agent on its own, plans the purchase (splitting it
across vendors when no single one can supply in time), and asks before placing any order.
After ordering it follows up with each vendor about delivery without being asked, and alerts
you when something slips.

You approve exactly three kinds of things:
  * searching online for suppliers outside our database (search words leave the machine),
  * sending an RFQ (it shares your requirement with outside companies), and
  * placing orders (a financial commitment).
Everything else (screening, negotiating, asking vendors about capacity and delivery) it does itself.

Every number it shows comes from the vendor database, a vendor agent's message, or arithmetic on
those. The buyer side never sees a vendor's floor price or true reliability.
"""

from __future__ import annotations

import logging
import json
import os
import re
import threading
from datetime import datetime, timedelta
from statistics import median
from typing import Any, Optional
from uuid import uuid4

from procureai.assistant import brain, parse, uploads
from procureai.backend.workspace import STORAGE, append_jsonl
from procureai.market import db, learned, online, projects, referrals, voice
from procureai.market.clock import SimClock
from procureai.market.trust import trust_report
from procureai.market.vendor_agent import VendorAgent

LOCK = threading.RLock()
STATE_FILE = STORAGE / "market" / "state.json"
ORG = "Demo Infra Projects Pvt Ltd (synthetic)"
APPROVER_ROLES = {"procurement_manager"}
RFQ_RESPONSE_DAYS = 5
MAX_BUYER_ROUNDS = 3

STATUS_LABEL = {
    "rfq_sent": "No quotation yet", "quoted": "Quotation received", "negotiating": "In negotiation",
    "final": "Negotiation done: final price", "declined": "Declined", "no_response": "No response",
    "ordered": "Order placed", "not_selected": "Not selected",
}
INQ_LABEL = {
    "choosing_sources": "Where else to look?", "searching_online": "Searching online", "asking_referrals": "Waiting for vendors' suggestions",
    "collecting": "Need more details", "awaiting_rfq_approval": "Verify RFQ", "rfq_sent": "Waiting for quotations",
    "requery": "Asking vendors about capacity", "awaiting_order_approval": "Approve order",
    "evaluating": "Evaluating", "ordered": "Orders placed", "completed": "Delivered", "no_match": "No matching vendors",
    "cancelled": "Cancelled",
}

_state: Optional[dict[str, Any]] = None

log = logging.getLogger(__name__)


def _commit_polish(m: dict[str, Any], new: Optional[str]) -> None:
    """Called from the LLM worker thread with a more natural wording of a buyer/vendor message."""
    with LOCK:
        if new and new != m["text"]:
            m["template_text"] = m["text"]
            m["text"] = new
            m["polished"] = True
        else:
            m["polished"] = False
        save()


brain.commit = _commit_polish


# ═════════════════════════════ persistence & clock ═════════════════════════════

def state() -> dict[str, Any]:
    global _state
    if _state is None:
        if STATE_FILE.exists():
            _state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        else:
            _state = _empty()
        _undo_role_swaps(_state)
    return _state


def _undo_role_swaps(st: dict[str, Any]) -> None:
    """Rewrites made before the role check existed: a buyer's PO reworded as the supplier thanking us goes back to our own wording."""
    for inq in st.get("inquiries", {}).values():
        for th in inq.get("threads", {}).values():
            for m in th.get("messages", []):
                if m.get("polished") and m.get("template_text") and not (brain.roles_preserved(m["template_text"], m["text"], {"role": m["from"]})
                                                                        and brain.meaning_preserved(m["template_text"], m["text"])):
                    m["text"], m["polished"] = m.pop("template_text"), False


def _empty() -> dict[str, Any]:
    return {"clock": {}, "seq": {"inq": 0, "rfq": 0, "po": 1000}, "inquiries": {}, "orders": {},
            "chats": {}, "history_overlay": {}, "events": [], "relations": {}, "rating_log": {}}


def save() -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state(), default=str), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def reset() -> None:
    global _state
    with LOCK:
        clk = state().get("clock", {})
        _state = _empty()
        _state["clock"] = clk
        save()


def clock() -> SimClock:
    return SimClock(state()["clock"])


def now() -> datetime:
    return clock().now()


def _seq(kind: str) -> int:
    state()["seq"][kind] += 1
    return state()["seq"][kind]


def _lc(label: str) -> str:
    """Lower-case a product label for running text, but keep acronyms (MCB, MCCB, UPS, LED)."""
    return " ".join(w if w.isupper() else w.lower() for w in label.split())


def _iso(t: datetime) -> str:
    return t.isoformat()


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _date(s: str) -> str:
    return _dt(s).strftime("%d %b %Y")


inr = db.inr


# ═════════════════════════════ chat ═════════════════════════════

def _chat(user: str) -> list[dict[str, Any]]:
    return state()["chats"].setdefault(user, [])


def post(user: str, text: str = "", card: Optional[dict] = None, inquiry_id: Optional[str] = None,
         gate_id: Optional[str] = None, at: Optional[datetime] = None, role: str = "assistant",
         author: Optional[str] = None, proactive: bool = False, attachments: Optional[list] = None) -> dict[str, Any]:
    m = {"id": uuid4().hex[:12], "role": role, "at": _iso(at or now()), "text": text, "card": card,
         "inquiry_id": inquiry_id, "gate_id": gate_id, "author": author, "read": role == "user", "proactive": proactive}
    if attachments:
        m["attachments"] = attachments
    _chat(user).append(m)
    return m


def _timeline(inq: dict[str, Any], text: str, at: datetime) -> None:
    inq["timeline"].append({"at": _iso(at), "text": text})


# ═════════════════════════════ vendors (buyer's public view) ═════════════════════════════

def vendor_public(vid: str) -> dict[str, Any]:
    v = db.vendor_private(vid)
    pv = db.public_vendor(v, state()["history_overlay"].get(vid, []))
    if rel := state().get("relations", {}).get(vid):
        pv["relationship"] = rel
    return pv


def vendor_trust(vid: str, at: Optional[datetime] = None) -> dict[str, Any]:
    return trust_report(vendor_public(vid), (at or now()).date())


def _agent(vid: str) -> VendorAgent:
    return VendorAgent(db.vendor_private(vid))


def _listing(vid: str, sku: str) -> dict[str, Any]:
    return next(p for p in vendor_public(vid)["products"] if p["sku"] == sku)


def _human(vid: str) -> bool:
    """A person replies for this vendor in the vendor portal instead of its simulated agent."""
    return bool(state().get("portal", {}).get(vid, {}).get("human"))


def _ask_vendor(inq: dict[str, Any], th: dict[str, Any], msg: dict[str, Any], t: datetime, order_id: Optional[str] = None) -> None:
    """Every message to a vendor goes through here: its simulated agent answers on the simulated clock, or, when a person
    runs this vendor in the vendor portal, the thread waits for that person's reply."""
    if th.get("manual"):
        keep = ("target_unit_price", "ask_freight_included", "required_by", "po_id", "quantity", "unit_price")
        th["awaiting"] = {"type": msg["type"], "at": _iso(t), "order_id": order_id, **{k: msg[k] for k in keep if k in msg}}
        return
    reply = _agent(th["vendor_id"]).handle(_vmsg(inq, msg), th["private"], t)
    if not reply:
        return
    if order_id:
        _schedule(t + timedelta(days=reply["delay_days"]), "order_reply", order_id=order_id, reply=reply)
    else:
        _schedule(t + timedelta(days=reply["delay_days"]), "vendor_reply", inquiry_id=inq["id"], vendor_id=th["vendor_id"], reply=reply)


# ═════════════════════════════ events (simulated time) ═════════════════════════════

def _schedule(at: datetime, kind: str, **payload: Any) -> None:
    state()["events"].append({"id": uuid4().hex[:10], "at": _iso(at), "kind": kind, **payload})


def tick() -> int:
    """Process every event that is due on the simulated clock. Returns how many ran."""
    with LOCK:
        n = 0
        while True:
            t = now()
            due = sorted((e for e in state()["events"] if _dt(e["at"]) <= t), key=lambda e: e["at"])
            if not due:
                break
            for e in due:
                state()["events"].remove(e)
                _run_event(e)
                n += 1
        if n:
            save()
        return n


def _run_event(e: dict[str, Any]) -> None:
    at = _dt(e["at"])
    inq = state()["inquiries"].get(e.get("inquiry_id", ""))
    if e["kind"] == "vendor_reply" and inq:
        _on_vendor_reply(inq, e["vendor_id"], e["reply"], at)
    elif e["kind"] == "rfq_deadline" and inq:
        _on_rfq_deadline(inq, at)
    elif e["kind"] == "delivery_checkin":
        _delivery_checkin(state()["orders"][e["order_id"]], at)
    elif e["kind"] == "order_reply":
        _on_order_reply(state()["orders"][e["order_id"]], e["reply"], at)
    elif e["kind"] == "vendor_notice":
        _vendor_notice(state()["orders"][e["order_id"]], at)
    elif e["kind"] == "referral_replies" and inq:
        _referral_replies(inq, e["payload"], at)


# ═════════════════════════════ intake ═════════════════════════════

def _find_inquiry(user: str, text: str, statuses: Optional[set] = None) -> Optional[dict[str, Any]]:
    inqs = [i for i in state()["inquiries"].values() if i["user"] == user and (not statuses or i["status"] in statuses)]
    if not inqs:
        return None
    if m := re.search(r"INQ-\d{4}-\d+", text, re.I):
        hit = next((i for i in inqs if i["id"].lower() == m.group(0).lower()), None)
        if hit:
            return hit
    ptype = parse.find_product(text)
    qty = parse.find_quantity(text, ptype)
    vendor = parse.find_vendor(text)
    scored = []
    for i in inqs:
        r = i["draft"]
        s = 0
        if vendor and vendor["id"] in i.get("threads", {}):
            s += 4  # "communication record with Radhe Furniture" is about the request Radhe is on, not the newest one
        if qty and r.get("quantity") == qty:
            s += 3
        if ptype and (r.get("product_type") == ptype or (ptype == "switch" and r.get("product_type") == "switch_board")):
            s += 2
        scored.append((s, i["created_at"], i))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return scored[0][2]


def _draft_for(user: str, text: str, u: dict[str, Any], statuses: set) -> Optional[dict[str, Any]]:
    """The request a message is about. The model read it with the conversation: a target it names that is a real open request
    of this user wins. Otherwise the rules guess; a number in the message can't pick the request, because in "not 80, I need
    800" the 800 is the NEW quantity (it would match an unrelated old draft of 800)."""
    tgt = state()["inquiries"].get(u.get("target") or "")
    if tgt and tgt["user"] == user and tgt["status"] in statuses:
        return tgt
    last = next((m.get("inquiry_id") for m in reversed(_chat(user)[:-1]) if m["role"] == "assistant" and m.get("inquiry_id")), None)
    if last and (li := state()["inquiries"].get(last)) and li["status"] in statuses and not parse.find_product(text) and not re.search(r"INQ-\d", text, re.I):
        return li  # nothing in the message names another request: it continues the one we were just talking about
    return _find_inquiry(user, text, statuses)


def _last_asked(user: str) -> Optional[dict[str, Any]]:
    """The inquiry whose approval was asked for MOST RECENTLY in this chat. A bare "yes" answers that question,
    never an older one that happens to still be pending (e.g. "search online?" must not approve a pending order)."""
    pend = {}
    for i in state()["inquiries"].values():
        if i["user"] == user and i.get("gate") and i["gates"][i["gate"]]["status"] == "pending":
            pend[i["gate"]] = i
    for m in reversed(_chat(user)):
        if m.get("gate_id") in pend:
            return pend[m["gate_id"]]
    return max(pend.values(), key=lambda i: i["gates"][i["gate"]]["opened_at"], default=None)


def _asked_since(user: str, inq: Optional[dict[str, Any]]) -> bool:
    """Did we ask the user something newer (refund or replacement? which order? which request?) after this approval was
    shown? Then the reply answers the newer question, never the older approval that is still pending."""
    if not inq:
        return False
    chat, gid = _chat(user), inq.get("gate")
    shown = next((k for k in range(len(chat) - 1, -1, -1) if chat[k].get("gate_id") == gid), -1)
    for key in ("pending_issue", "pending_recall"):
        p = state().get(key, {}).get(user)
        if p and p.get("n") is not None and 0 < len(chat) - p["n"] <= 3 and p["n"] - 1 > shown:
            return True
    return False


_SITE_HINT: dict[str, Optional[str]] = {"pid": None}


def handle_message(actor: dict[str, Any], text: str, site: Optional[str] = None, attachments: Optional[list[str]] = None) -> None:
    """site: the project the user is ordering for (opened from that project's page). A new request goes there unless the
    message names another site or city."""
    with LOCK:
        _SITE_HINT["pid"] = site if site and (projects.get(site) or {}).get("status") in projects.ACTIVE else None
        photos = uploads.resolve(attachments or [], actor["email"])
        if not text.strip() and not photos:
            raise GateError(400, "Write a message or attach a photo.")
        _ATTACH["now"] = photos
        if photos:  # kept until something uses them: a complaint, evidence for a vendor, a message to a vendor
            ph = state().setdefault("user_photos", {}).setdefault(actor["email"], {"items": []})
            ph["items"] = (ph["items"] + photos)[-uploads.MAX_PER_MESSAGE:]
            ph["n"] = len(_chat(actor["email"]))
        try:
            _handle(actor, text)
            if photos and state().get("user_photos", {}).get(actor["email"], {}).get("items"):
                _unclaimed_photos(actor, now())
        finally:
            _SITE_HINT["pid"] = None
            _ATTACH["now"] = []
            save()


_ATTACH: dict[str, list] = {"now": []}


def _take_photos(user: str) -> list[dict[str, Any]]:
    """Photos the user attached recently (within the last few messages) and nothing has used yet."""
    ph = state().get("user_photos", {}).pop(user, None)
    if not ph or len(_chat(user)) - ph.get("n", -99) > 8:
        return []
    return ph["items"]


def _unclaimed_photos(actor: dict[str, Any], t: datetime) -> None:
    """Photos came with a message nothing used them for: add them to a draft waiting for approval, or ask what they're for."""
    user = actor["email"]
    for inq in state()["inquiries"].values():
        g = inq["gates"].get(inq.get("gate") or "")
        if inq["user"] == user and g and g["status"] == "pending" and g["type"] == "vendor_message":
            g["data"]["attachments"] = (g["data"].get("attachments", []) + _take_photos(user))[-uploads.MAX_PER_MESSAGE:]
            post(user, f"Added the photo{'s' if len(g['data']['attachments']) > 1 else ''} to the message for **{g['data']['vendor_name']}** "
                 f"({len(g['data']['attachments'])} attached). They go with it when you approve it.",
                 card={"type": "vendor_message", "data": g["data"]}, inquiry_id=inq["id"], gate_id=g["id"], at=t)
            return
    if state().get("pending_issue", {}).get(user):
        state()["pending_issue"][user]["photos"] = state()["pending_issue"][user].get("photos", []) + _take_photos(user)
        return  # they'll go with the complaint once it's drafted
    n = len(state()["user_photos"][user]["items"])
    post(user, f"I've got your photo{'s' if n > 1 else ''}. What {'are they' if n > 1 else 'is it'} for? For example "
         "\"these show the 3 defective chairs from Radhe\" and I'll attach them to the complaint, or \"send this to Briton\". "
         "I keep them with your message; nothing is sent until you say so. (I can't look at the photo's content myself.)", at=t)


def _handle(actor: dict[str, Any], text: str) -> None:
    if True:
        tick()
        user = actor["email"]
        t = now()
        post(user, text, role="user", author=actor["name"], at=t, attachments=_ATTACH["now"] or None)
        if not text.strip():  # photos only
            if oc := _open_claim(user):
                return _claim_followup(actor, oc, "photos attached", t)
            return
        it = parse.intent(text)
        gated = _last_asked(user)
        if _asked_since(user, gated):
            gated = None  # e.g. an old complaint draft still waiting, but we just asked "refund, replacement or just a complaint?"
        if (pa := state().get("pending_claim_advice", {}).get(user)) and 0 < len(_chat(user)) - pa["n"] <= 3 \
                and (GO_AHEAD.search(text) or AGREE.search(text)):
            state()["pending_claim_advice"].pop(user)
            o_ = state()["orders"][pa["order_id"]]
            c_ = next(c for c in o_["claims"] if c["id"] == pa["claim_id"])
            return _claim_followup(actor, (o_, c_), {"refund": "ask for a refund", "replacement": "accept the replacement"}[pa["suggested"]], t)
        if ADVICE.search(text) and not parse.parse_requirement(text, t).get("quantity") and (oc := _claim_in_play(user)):
            return _claim_advice(actor, text, oc, t)
        # a plain "yes"/"no" right after we asked for an approval is unambiguous
        if gated and gated["gates"][gated["gate"]]["type"] != "sourcing_choice" and parse.YES.match(text):
            return decide(actor, gated["gate"], "approve", {}, via="chat")
        if gated and gated["gates"][gated["gate"]]["type"] != "sourcing_choice" and parse.NO.match(text) and not parse.parse_requirement(text, t):
            return decide(actor, gated["gate"], "reject", {}, via="chat")

        # The local model reads the recent conversation, what's open and what we're waiting for, and decides what the
        # message is. When it's sure, that decides the route; the rules below only check it and do the exact work
        # (numbers, dates, matching, approvals). They decide on their own only when the model is off or unsure.
        u = _understand(user, text, gated)
        meant = u.get("intent") if u.get("confidence", 0) >= 0.5 else None
        if meant and u.get("confidence", 0) >= 0.7 and _llm_route(actor, text, u, meant, gated, t):
            return
        free = meant in (None, "other", "answer")  # the model left it to the rules

        if CLEAR_CHAT.search(text) and len(text) < 120 and (free or meant in ("clear_chat", "app_request")):
            return _app_action(actor, text, "clear_chat", {}, t)
        if RESTORE_CHAT.search(text) and not parse.find_vendor(text) and not re.search(r"\b(with|from)\b", text, re.I) and (free or meant == "restore_chat"):
            return _app_action(actor, text, "restore_chat", {}, t)
        if OPEN_PAGE.search(text) and (free or meant in ("open_page", "app_request")):
            return _app_action(actor, text, "open_page", {}, t)
        if gated and gated["gates"][gated["gate"]]["type"] == "sourcing_choice" and meant not in ("new_requirement", "cancel_request", "recall", "order_issue") \
                and (ans := _sourcing_answer(text, gated["gates"][gated["gate"]])):
            return decide(actor, gated["gate"], ans[0], ans[1], via="chat")
        if DONT_WAIT.search(text) and (w := _find_inquiry(user, text, {"asking_referrals", "searching_online"})) \
                and "referrals" in ((w.get("sourcing") or {}).get("pending") or []):
            return _dont_wait(w, t)
        if (free or meant in ("spend", "question", "status")) and SPEND.search(text) and not NEW_REQUEST.search(text) and not parse.find_quantity(text, parse.find_product(text)) \
                and not (_focus_ids(user, recent=6) and (parse.find_vendor(text) or re.search(r"\b(per|each|unit|rate|that order|those)\b", text, re.I))):
            return _spend(user, text, t)
        asking = state().get("pending_issue", {}).get(user)  # our own open question ("refund or replacement?") takes a yes/ok
        if not gated and not asking and parse.YES.match(text) and (prev := _reask(user)) and \
                (SPEND.search(prev) or parse.intent(prev) in ("status", "trust", "delivery", "thread")):
            # "yep" to our own offer about their earlier question: answer that question now
            return _spend(user, prev, t) if SPEND.search(prev) else _answer(user, parse.intent(prev), prev)
        if not gated and not asking and (parse.YES.match(text) or re.fullmatch(r"\s*(no|nope|nah)[\s.!]*", text, re.I)) and free:
            # a bare "yes"/"no" with nothing waiting for approval must never start or change a request
            clar = next((i for i in state()["inquiries"].values() if i["user"] == user and i["status"] == "collecting" and i["draft"].get("clarify")), None)
            post(user, ("I'm not waiting for a yes/no right now. " + ("I still need to know **which type** you want for "
                                                                      f"{clar['title']}: reply with a number from the list or describe it." if clar else
                                                                      "Tell me what you need, or ask about an order or vendor.")), at=t)
            return
        if meant in (None, "small_talk") and brain.is_small_talk(text):
            return _converse(actor, text, t)
        mine = {i["id"]: i for i in state()["inquiries"].values() if i["user"] == user}
        target = mine.get(u.get("target") or "")
        req0 = parse.parse_requirement(text, t)
        if (pr := state().get("pending_recall", {}).pop(user, None)) and 0 < len(_chat(user)) - pr["n"] <= 3 \
                and meant not in ("new_requirement", "cancel_request", "clear_chat", "restore_chat", "open_page", "order_issue") \
                and (chosen := _recall_choice(user, text, pr["choices"])):
            return _recall(actor, pr["text"], {}, t, iids=chosen)
        if meant not in ("new_requirement", "cancel_request", "clear_chat", "restore_chat", "open_page", "order_issue") \
                and not req0.get("quantity") and (other := _other_request_followup(user, text)):
            return _recall(actor, text, u, t, iids=other)  # "and the one at data centre pune?": same item, the other site
        if (pend := state().get("pending_issue", {}).get(user)) and not (0 < len(_chat(user)) - pend.get("n", -99) <= 3):
            state()["pending_issue"].pop(user)  # asked more than two exchanges ago (or never marked): no longer being answered
        if (pend := state().get("pending_issue", {}).get(user)) and pend.get("ask") == "new_or_existing" \
                and meant not in ("new_requirement", "cancel_request", "clear_chat", "restore_chat", "open_page", "recall", "spend"):
            o_ = state()["orders"][pend["order_id"]]
            c_ = next((c for c in o_.get("claims", []) if c["id"] == pend["claim_id"]), None)
            if c_ and (_wanted_remedy(text) or _ATTACH["now"] or CLAIM_FOLLOWUP.search(text)) and not re.search(r"\b(new|more|another|again|fresh|separate)\b", text, re.I):
                state()["pending_issue"].pop(user)
                return _claim_followup(actor, (o_, c_), text, t)  # something to change on the existing complaint
            if re.search(r"\b(new|more|another|other|again|different|fresh|separate|yes|yeah|yep)\b", text, re.I) or meant in ("order_issue", "answer"):
                pend.pop("ask")
                pend.pop("claim_id")
                pend["text"] = pend["text"] + " " + text
                if not pend.get("qty"):
                    pend.pop("qty", None)
                return _order_issue(actor, text, {}, t)  # new defects on the same order: a separate complaint
        if (pend := state().get("pending_issue", {}).get(user)) and pend.get("order_id") and (v_ := parse.find_vendor(text)) \
                and meant not in ("cancel_request", "clear_chat", "open_page") and not req0.get("quantity") \
                and (alt := [x for x in _orders_of(user) if x["vendor_id"] == v_["id"] and x["id"] != pend["order_id"]]):
            pend["order_id"] = alt[0]["id"]  # "no, the ones from Radhe": same problem, other order
            if pend.get("qty") and pend["qty"] > alt[0]["quantity"]:
                pend.pop("qty")
            if rem := _remedy_answer(text, u):
                pend["remedy"] = rem
            return _order_issue(actor, text, {}, t)
        if (pend := state().get("pending_issue", {}).get(user)) and pend.get("ask") == "remedy" and not _remedy_answer(text, {}) \
                and (parse.is_question(text) or re.search(r"\b(suggest|recommend|advi[cs]e|what should|which (is|would be) better|your (view|opinion))\b", text, re.I)):
            return _remedy_advice(actor, text, pend, t)
        if gated and (g_ := gated["gates"][gated["gate"]])["type"] == "vendor_message" and g_["data"].get("kind") == "complaint" \
                and (rem := _remedy_answer(text, {})) and rem != (g_["data"]["claim"].get("remedy") or "complaint_only"):
            c_ = g_["data"]["claim"]  # "actually, just complain first": redo the waiting draft, nothing was sent
            state().setdefault("pending_issue", {})[user] = {"order_id": c_["order_id"], "issue": c_["issue"], "qty": c_["qty"], "remedy": rem,
                                                             "text": "", "n": len(_chat(user)) - 1}
            return _order_issue(actor, text, {}, t)
        if (pend := state().get("pending_issue", {}).get(user)) and pend.get("ask") == "remedy" \
                and meant not in ("new_requirement", "cancel_request", "recall", "clear_chat", "open_page") and (rem := _remedy_answer(text, u, pend.get("suggested"))):
            pend["remedy"] = rem
            return _order_issue(actor, text, {}, t)
        if (pend := state().get("pending_issue", {}).get(user)) and "order_id" not in pend and (v_ := parse.find_vendor(text)) \
                and meant != "cancel_request" and not req0.get("quantity") \
                and (pick := [x for x in _orders_of(user) if x["vendor_id"] == v_["id"] and (not pend.get("choices") or x["id"] in pend["choices"])]):
            pend["order_id"] = pick[0]["id"]  # answered "which order?" with the vendor's name
            return _order_issue(actor, pend["text"] + " " + text, {**(pend.get("u") or {}), "order": pend["order_id"]}, t)
        if (pend := state().get("pending_issue", {}).get(user)) and "order_id" not in pend and pend.get("choices") \
                and not re.search(r"PO-\d{4}-\d+", text, re.I) and meant not in ("cancel_request", "new_requirement", "clear_chat", "open_page") \
                and (o_ := _llm_pick_order(user, text, [x for x in _orders_of(user) if x["id"] in pend["choices"]])):
            pend["order_id"] = o_["id"]  # "the one delivered on 17th Jan": the model matched it to a real order
            return _order_issue(actor, pend["text"] + " " + text, {**(pend.get("u") or {}), "order": o_["id"]}, t)
        if (pend := state().get("pending_issue", {}).get(user)) and (re.search(r"PO-\d{4}-\d+", text, re.I) or parse.bare_quantity(text)) \
                and meant not in ("new_requirement", "cancel_request"):
            if "order_id" not in pend and (m := re.search(r"PO-\d{4}-\d+", text, re.I)):
                pend["order_id"] = m.group(0).upper()  # answered "which order?"
                return _order_issue(actor, pend["text"] + " " + text, {**(pend.get("u") or {}), "order": pend["order_id"]}, t)
            if "order_id" in pend:
                pend["qty"] = parse.bare_quantity(text)  # answered "how many units?"
                return _order_issue(actor, text, {}, t)
        if meant in ("clear_chat", "restore_chat", "open_page", "app_request"):
            return _app_action(actor, text, meant, u, t)
        if meant == "cancel_request" and not (CANCEL.search(text) or NEGATION.search(text) or re.search(r"\b(drop|forget|no longer|stop|scrap)\b", text, re.I)):
            meant = None  # "12" or "ok" is never a cancellation, whatever the model thinks
        if meant == "cancel_request" or (not u and CANCEL.search(text)):
            target = target if target and target["status"] in OPEN_STATUSES else _find_inquiry(user, text, OPEN_STATUSES)
            if target:
                return _cancel(target, t)
            post(user, "There's no open request to cancel. Tell me what you need whenever you're ready.", at=t)
            return
        if meant == "approve" and gated and not NEGATION.search(text):
            return decide(actor, gated["gate"], "approve", {}, via="chat")
        if meant == "reject" and gated:
            return decide(actor, gated["gate"], "reject", {}, via="chat")
        if meant == "why_blocked":
            return _why_blocked(actor, text, t)
        if meant not in ("new_requirement", "recall", "cancel_request") and (claim := _remedy_change(user, text, u)):
            return _claim_followup(actor, claim, text, t)
        if (claim := _open_claim(user)) and ((meant in ("order_issue", "message_vendor", "approve", "reject", None) and CLAIM_FOLLOWUP.search(text))
                                             or (_ATTACH["now"] and meant not in ("new_requirement", "recall"))):
            return _claim_followup(actor, claim, text, t)
        issue_rule = bool(COMPLAINT.search(text)) and not NEW_REQUEST.search(text) and any(_match_order(user, text, u))
        if meant == "order_issue" or (issue_rule and meant in (None, "new_requirement", "add_details", "other", "question", "answer", "complaint_followup")):
            return _order_issue(actor, text, u, t)
        if meant == "message_vendor":
            return _message_vendor(actor, text, u, t)
        if meant == "recall" or (RECALL.search(text) and not issue_rule and meant in (None, "new_requirement", "question", "status", "delivery", "other", "small_talk")):
            return _recall(actor, text, u, t)
        if meant == "change_item" and u.get("item"):
            target = target if target and target["status"] in EDITABLE else _find_inquiry(user, text, EDITABLE)
            if target:
                return _change_item(target, u["item"], text, t)
        if meant == "change_quote_date" and (due := parse.find_response_due(text, t) or parse.find_deadline(text, t)):
            target = target if target and target["status"] in ("awaiting_rfq_approval", "rfq_sent") else \
                _find_inquiry(user, text, {"awaiting_rfq_approval", "rfq_sent"})
            if target:
                return _change_response_due(target, due, t)
        if meant in ("status", "vendor_trust", "delivery", "question", "other", None) and _focus_ids(user, recent=6) \
                and not req0.get("quantity") and not re.search(r"INQ-\d{4}-\d+", text, re.I) and parse.is_question(text) \
                and _same_items(user, parse.find_product(text)) and (meant is not None or parse.intent(text) not in ("thread",)):
            return _recall(actor, text, u, t)  # a follow-up about the orders we were just discussing: answer from their records
        if meant in ("status", "vendor_trust", "delivery", "negotiation_chat") and not req0.get("quantity"):
            return _answer(user, {"vendor_trust": "trust", "negotiation_chat": "thread"}.get(meant, meant), text)
        if meant in ("question", "small_talk") and not req0.get("quantity") and not req0.get("deadline"):
            return _converse(actor, text, t)

        # "why can't I select vendors / send the RFQ?": answer from the actual state, never from the language model
        if WHY_BLOCKED.search(text):
            return _why_blocked(actor, text, t)
        if SHOW_SHORTLIST.search(text):
            target = _find_inquiry(user, text, {"awaiting_rfq_approval", "no_match"})
            if target and target["candidates"]:
                g = (_open_gate(target, "send_rfq", t, {"vendor_ids": [c["vendor_id"] for c in target["candidates"] if c.get("recommended") and c["selectable"]]})
                     if target["status"] == "awaiting_rfq_approval" else None)
                post(user, "Here's the shortlist again.", card={"type": "shortlist", "data": {"requirement": target["requirement"], "rfq": target["rfq"],
                                                                                            "candidates": target["candidates"]}},
                     inquiry_id=target["id"], gate_id=g["id"] if g else None, at=t)
                return

        # "make it respond by 25 Dec": the quotation due date, not the delivery date
        if (due := parse.find_response_due(text, t)):
            target = _find_inquiry(user, text, {"awaiting_rfq_approval", "rfq_sent"})
            if target:
                return _change_response_due(target, due, t)

        # Answer to "which type of bulb do you need?"
        clar = next((i for i in sorted(state()["inquiries"].values(), key=lambda x: x["created_at"], reverse=True)
                     if i["user"] == user and i["status"] == "collecting" and i["draft"].get("clarify")), None)
        # "I want to order …" starts a new request, never answers an old question
        fresh = meant == "new_requirement" or (bool(NEW_REQUEST.search(text)) and meant not in ("add_details", "change_item"))
        if fresh and CORRECTION.search(text) and (od := _draft_for(user, text, u, {"collecting"})) and od["draft"].get("product_type"):
            pt = parse.parse_requirement(text, t).get("product_type")
            same = (pt == od["draft"]["product_type"] or _same_thing(u.get("item") or "", od["draft"]["product_type"])
                    or not (pt or u.get("item")))
            if same:
                fresh = False  # "not 1 unit, i want 20 trucks of brick": fixing the request being set up, not a second purchase
        if clar and fresh and _just_asked_type(user, clar) and not NEW_REQUEST.search(text) and len(text.split()) <= 6 \
                and not parse.is_question(text) and _related_to_question(text, clar["draft"]["clarify"]):
            fresh = False  # "spotlight" right after "which type of LED?": choosing the type, not a second purchase
        if clar and not parse.is_question(text) and not fresh and _answers_our_question(user, clar, req0):
            return _clarified(clar, text, t)

        # Answer to "which of our sites should it go to?"
        site_q = next((i for i in sorted(state()["inquiries"].values(), key=lambda x: x["created_at"], reverse=True)
                       if i["user"] == user and i["status"] == "collecting" and i["draft"].get("site_options") and not i["draft"].get("site")), None)
        if site_q and not parse.is_question(text) and not fresh and _answers_our_question(user, site_q, req0) and _site_answer(site_q, text, t):
            return

        if REFERRAL_ASK.search(text):
            target = _find_inquiry(user, text, {"awaiting_rfq_approval", "no_match"})
            if target:
                return _offer_referrals(target, t)
            post(user, "Tell me what you need first (item, quantity, deadline and city). Then I can ask vendors we already buy from, "
                 "in other trades, to recommend suppliers.", at=t)
            return

        if ONLINE_ASK.search(text):
            target = _find_inquiry(user, text, {"awaiting_rfq_approval", "no_match"})
            if target:
                return _offer_online(target, t, "more" if target["candidates"] else "none")
            post(user, "Tell me what you need first (item, quantity, deadline and city). Once I've checked our database, "
                 "I can also look for suppliers online.", at=t)
            return

        req = parse.parse_requirement(text, t)
        open_draft = _draft_for(user, text, u, {"collecting", "awaiting_rfq_approval", "no_match"})

        if it in ("status", "trust", "delivery", "thread", "help"):
            return _answer(user, it, text)

        # General questions ("what's the difference between MCB and MCCB?") are answered, not turned into orders.
        if parse.is_question(text) and not req.get("quantity") and not req.get("deadline") and not req.get("city"):
            return _converse(actor, text, t)

        # "chairs" when we only know "Office chair": ask which kind instead of assuming
        gen = parse.generic_match(text)
        if gen and (fresh or not (open_draft and (open_draft["draft"].get("product_type") == gen[0] or open_draft["draft"].get("clarify")))):
            open_draft = None if fresh else open_draft
            return _ask_type(actor, req, text, t, gen, open_draft)

        # Something the rules can't place: let the language model work out what is meant.
        hint = None
        # "any" / "skip" while a request is being specified is an answer to our spec question, not chit-chat
        answering_draft = (open_draft and open_draft["status"] == "collecting"
                           and re.search(r"\b(any|no specs?|doesn'?t matter|skip|standard|whatever)\b", text, re.I))
        if not req.get("product_type") and brain.available() and not answering_draft:
            draft_txt = _summary(open_draft["draft"]) if open_draft and open_draft["status"] == "collecting" else ""
            hint = brain.interpret(text, draft_txt, [{"role": m["role"], "text": m["text"]} for m in _chat(user)[-7:-1] if m.get("text")])
            intent_ = hint.get("intent")
            if hint.get("item") and (intent_ == "place_order" or (meant == "new_requirement" and intent_ in ("other", None))):
                intent_ = hint["intent"] = "new_requirement"  # "I want to order some bulbs" names something to buy: a new request
            if intent_ in ("small_talk", "general_question", "other") and not req.get("quantity") and not (open_draft and req):
                return _converse(actor, text, t)
            giving_details = (open_draft and open_draft["status"] == "collecting"
                              and (req.get("city") or req.get("deadline") or req.get("specs")))
            if intent_ in ("status", "vendor_trust", "delivery", "negotiation_chat") and not giving_details:
                return _answer(user, {"vendor_trust": "trust", "negotiation_chat": "thread"}.get(intent_, intent_), text)
            # the understanding step read the whole message in context: when it says "a new item", that's what it is
            if fresh and u.get("item") and not hint.get("item"):
                hint["item"] = u["item"]
            other_item = bool(open_draft and fresh and hint.get("item") and not _same_thing(hint["item"], open_draft["draft"].get("product_type")))
            needs_item = (intent_ in ("new_requirement", "more_details") or req.get("quantity") or other_item) and hint.get("item")
            adding_details = (open_draft and open_draft["status"] == "collecting" and open_draft["draft"].get("product_type")
                              and (intent_ == "more_details" or not req.get("quantity")) and not other_item)
            if needs_item and not adding_details:
                ptype, err, clarify = _resolve_item(text, hint["item"], t)
                if err:
                    post(user, err, inquiry_id=open_draft["id"] if open_draft else None, at=t)
                    return
                if clarify:  # "bulbs": ask which type instead of assuming
                    req = parse.parse_requirement(text, t)
                    req.pop("product_type", None)
                    req["specs"] = {}
                    if not req.get("quantity") and hint.get("quantity") and str(int(hint["quantity"])) in re.sub(r"[,\s]", "", text):
                        req["quantity"] = int(hint["quantity"])
                    return _new_inquiry(actor, req, text, t, clarify=clarify)
                req = parse.parse_requirement(text, t)  # re-read now that the item is known
                req["product_type"] = ptype
                if not req.get("quantity") and hint.get("quantity") and str(int(hint["quantity"])) in re.sub(r"[,\s]", "", text):
                    req["quantity"] = int(hint["quantity"])
                extra = brain_specs.pop(ptype, None)
                if extra:
                    req.setdefault("specs", {}).update(extra)

        # More details for a request still being specified ("20 chairs, by next month" changes the quantity of the same request)
        if fresh and req.get("product_type"):
            open_draft = None
        same_item = (open_draft is not None and (not req.get("product_type") or not open_draft["draft"].get("product_type")
                                                 or req["product_type"] == open_draft["draft"]["product_type"]))
        if (open_draft and open_draft["status"] == "collecting" and not open_draft["draft"].get("quantity") and not req.get("quantity")
                and (q := parse.bare_quantity(text))):
            req["quantity"] = q  # we asked "how many?" and got "200 please"
        if open_draft and req and same_item:
            if text not in open_draft["draft"].setdefault("raw", []):
                open_draft["draft"]["raw"].append(text)
            if open_draft["status"] == "collecting" and not req.get("specs") and re.search(r"\b(any|no specs?|doesn'?t matter|skip)\b", text, re.I):
                open_draft["draft"]["specs_skipped"] = True
            _merge(open_draft, req)
            _site_from_text(open_draft, text)
            return _continue_intake(open_draft, t)
        if open_draft and open_draft["status"] == "collecting" and re.search(r"\b(any|no specs?|doesn'?t matter|skip)\b", text, re.I):
            open_draft["draft"]["specs_skipped"] = True
            open_draft["draft"].setdefault("raw", []).append(text)
            return _continue_intake(open_draft, t)

        # New deadline for something already out for quotation
        if req.get("deadline") and not req.get("product_type"):
            active = _find_inquiry(user, text, {"rfq_sent", "awaiting_order_approval", "evaluating", "requery"})
            if active:
                return _change_deadline(active, _dt(req["deadline"]), t)

        if it == "plan":
            active = _find_inquiry(user, text, {"rfq_sent", "awaiting_order_approval", "evaluating"})
            if active:
                return _plan(active, t, forced=True)

        if req.get("product_type") or req.get("quantity"):
            return _new_inquiry(actor, req, text, t)

        return _converse(actor, text, t)


def _same_thing(words: str, ptype: Optional[str]) -> bool:
    """Do the user's words name the item of this product type ("switches" / "Modular switch")?"""
    if not ptype:
        return False
    pt = db.product_types().get(ptype) or {}
    known = {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", f"{pt.get('label', '')} {' '.join(pt.get('aliases', []) or [])} {ptype}".lower().replace("_", " "))}
    said = {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", str(words).lower())}
    return bool(said & known) or parse.find_product(str(words)) == ptype


brain_specs: dict[str, dict] = {}


def _resolve_item(text: str, words: str, t: datetime, specific: bool = False) -> tuple[Optional[str], Optional[str], Optional[dict]]:
    """Map something the catalogue doesn't know (e.g. "bulbs") to a product type, learning it if needed.
    Returns (product_type, error, clarify). `clarify` is set when the request is too broad to source without
    asking which type (e.g. "bulbs": LED / CFL / tube light, which wattage and base)."""
    info = brain.identify_item(text, words, db.product_types(), specific=specific)
    if not info:
        return None, (f"I couldn't work out what **{words}** is well enough to source it. Could you describe it a bit more "
                      "(what it is, its main specs)?"), None
    if info["catalogue_key"]:
        return info["catalogue_key"], None, None
    if info["is_generic"] and not specific:
        opts = brain.item_options(words) or info["options"]
        if opts:
            return None, None, {"words": words, "name": info["name"], "options": opts, "domain": info["domain"]}
    key = learned.register(info, db.base_product_types())
    if info["specs"]:
        brain_specs[key] = info["specs"]
    return key, None, None


_FILLER = re.compile(r"\b(in|by|within|before|on|to|at|for|deliver(y|ed)?|site|needed|need|it|we|the|a|next|this|any|anything|no|specs?|"
                     r"standard|whatever|ok|please|weeks?|days?|months?|wks?|mon|tue|wed|thu|fri|sat|sun|jan|feb|mar|apr|may|jun|jul|aug|"
                     r"sep|sept|oct|nov|dec|[a-z]+day|tomorrow|asap|urgent(ly)?|and|budget|rs|inr|lakhs?|k)\b|[\d,./:₹-]+", re.I)


def _details_only(text: str, t: datetime) -> bool:
    """True when a reply carries only a city / deadline / budget ("Mumbai in 4 weeks, any"), not a product type."""
    req = parse.parse_requirement(text, t)
    if not (req.get("city") or req.get("deadline") or req.get("budget")):
        return False
    rest = text
    if req.get("city"):
        rest = re.sub(re.escape(req["city"]), " ", rest, flags=re.I)
    return not re.search(r"[a-z]{3,}", _FILLER.sub(" ", rest), re.I)


def _norm(x: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", x.lower()).strip().rstrip("s")


_UNITS = re.compile(r"\b(units?|nos?|numbers?|pcs|pieces?|pieces|items?|qty|quantity|trucks?|truckloads?|boxes|box|sets?|of|some|more|"
                    r"i|want|order|only|just|about|around|approx|upto|up|till|until|from|our|my|me|us)\b", re.I)


def _type_words(text: str, asked: str) -> set[str]:
    """Words in a reply to "which type?" that could describe a type: what is left after quantities, dates, places, units and
    the word we asked about. "750 bulbs by the next 2 week" and "500 by next month for the Hinjewadi site" leave nothing."""
    rest = _UNITS.sub(" ", _FILLER.sub(" ", text))
    place = {w for p in projects.all_projects() for w in re.findall(r"[a-z]{3,}", f"{p['name']} {p.get('short', '')} {p['city']}".lower())}
    place |= {w for c in db.cities() for w in re.findall(r"[a-z]{3,}", c.lower())}
    asked_w = {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", asked.lower())}
    return {w for w in re.findall(r"[a-z]{3,}", rest.lower()) if w not in place and w.rstrip("s") not in asked_w}


def _option_named(text: str, options: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Pick an option the reply names ("office chair is good") or describes by a word only it has ("the steel one")."""
    low = " " + _norm(text) + " "
    named = [o for o in options if " " + _norm(o["name"]) in low or " " + _norm(o["name"]) + "s " in low]
    if named:
        return max(named, key=lambda o: len(o["name"]))
    words = [set(re.findall(r"[a-z]{3,}", _norm(o["name"]))) for o in options]
    common = set.intersection(*words) if words else set()
    said = set(re.findall(r"[a-z]{3,}", _UNITS.sub(" ", _FILLER.sub(" ", text)).lower()))  # "for", "the", "next" pick nothing
    hits = [o for o, w in zip(options, words) if (w - common) & said]
    return hits[0] if len(hits) == 1 else None


def _clarified(inq: dict[str, Any], text: str, t: datetime) -> None:
    """The user picked a type (a number from the list, or their own description)."""
    d = inq["draft"]
    c = d["clarify"]
    n = None
    if m := re.match(r"^\s*(?:option\s*|no\.?\s*|#)?([1-5])\b(?!\s*(?:w|watt|v|a|mm|m|k)\b)", text, re.I):
        n = int(m.group(1))
    elif m := re.search(r"\b(first|second|third|fourth|fifth)\b", text, re.I):
        n = ["first", "second", "third", "fourth", "fifth"].index(m.group(1).lower()) + 1
    elif m := re.match(r"^\s*(?:the\s+|option\s+)?([1-5])(?:st|nd|rd|th)\b", text, re.I):
        n = int(m.group(1))  # "1st", "the 2nd one"
    opt = c["options"][n - 1] if n and n <= len(c["options"]) else None
    if not opt:
        opt = _option_named(text, c["options"])
    described = None
    said = _type_words(text, c["words"])  # nothing left: the reply only gives quantity / date / site, not a type
    if not opt and said and not _details_only(text, t) and brain.available():
        # "office chair is good", "go with the steel ones", "something like option 2 but with arms": let the model read the intent
        pick = brain.pick_option(text, c["options"], c["words"])
        if pick.get("choice"):
            opt = c["options"][pick["choice"] - 1]
        elif pick.get("description"):
            described = pick["description"]
    if not opt and (_details_only(text, t) or not said):
        # "Mumbai in 4 weeks" while we asked for the type: keep the city/deadline, ask for the type again
        req = parse.parse_requirement(text, t)
        if not req.get("quantity") and (q := parse.bare_quantity(text)):
            req["quantity"] = q  # "500 by next month": the number is how many
        _merge(inq, {k: req.get(k) for k in ("deadline", "city", "budget", "quantity", "unit", "site") if req.get(k)})
        _site_from_text(inq, text)
        if not d.get("site") and (p := projects.mentioned(text)) and p.get("status") in ("Running", "Planned"):
            d.update(site=p["id"], city=p["city"])
        d["raw"].append(text)
        post(inq["user"], "Noted" + (f": **{d['quantity']:,}**" if d.get("quantity") else "")
             + (f", for **{projects.get(d['site'])['name']}**" if d.get("site") else f", delivery to **{d['city']}**" if d.get("city") else "")
             + (f", needed by **{_date(d['deadline'])}**" if d.get("deadline") else "") + ". I still need the type before I can look for suppliers.",
             inquiry_id=inq["id"], at=t)
        return _continue_intake(inq, t)
    # electrical options are concrete ratings the user picks ("LED bulb, 9 W B22"); for other items the AI's example specs
    # ("120 cm seat, mesh back") are only illustrations, so choosing the option chooses the type, not those numbers
    # ...but only when they picked the LINE (a number, "the first one") or named its values; "LED bulbs" picks the type, and
    # the wattage etc. is still theirs to give ("9 W, 3000 K" was only our example)
    concrete = c.get("domain") == "electrical" and (n is not None or bool(opt and _spec_named(text, opt)))
    choice = (f"{opt['name']}, {opt['spec']}" if concrete else opt["name"]) if opt else (described or text)
    known = next((k for k, v in db.product_types().items() if opt and _norm(v["label"]) == _norm(opt["name"])), None)
    ptype, err, _ = (known, None, None) if known else _resolve_item(choice, choice, t, specific=True)
    if err:
        post(inq["user"], err, inquiry_id=inq["id"], at=t)
        return
    req = parse.parse_requirement(choice + ". " + (text if opt else ""), t)
    req.pop("quantity", None)  # "9 W" is not a quantity
    req.pop("product_type", None)
    d.pop("clarify")
    d["product_type"] = ptype
    d["chosen_type"] = choice
    _merge(inq, req)
    extra = brain_specs.pop(ptype, None)
    if extra and (concrete or not opt):  # the model's reading of the specs, minus values the rules already captured ("3000" = 3000 K)
        have = " ".join(str(x) for x in d["specs"].values())
        d["specs"].update({k: v for k, v in extra.items() if str(v) not in have})
    if not d["specs"] and db.product_types()[ptype].get("learned"):
        typ = ((opt["spec"] if concrete and not opt["spec"].startswith("the type we") else opt["name"]) if opt else (described or text).strip()[:80])
        if _norm(typ) != _norm(db.product_types()[ptype]["label"]):  # "office chair (office chair)" says nothing
            d["specs"]["type"] = typ
    det = parse.parse_requirement(text, t)  # "office chairs, 1000 by next month at the data centre"
    if re.search(r"\b(any|no specs?|doesn'?t matter|whatever|standard)\b", text, re.I):
        d["specs_skipped"] = True  # "plastic ones, 200, …, any"
    if not det.get("quantity") and not d.get("quantity") and not parse.CHOICE_ONLY.fullmatch(text) and (q := parse.bare_quantity(text)):
        det["quantity"] = q  # "plastic ones, 200, for chakan" (but "2" / "1st" alone only picks the option)
    _merge(inq, {k: det[k] for k in ("quantity", "deadline", "city", "site", "budget") if det.get(k) and not (k == "quantity" and not opt)})
    _site_from_text(inq, text)
    d["raw"].append(text)
    _timeline(inq, f"Type chosen: {choice}", t)
    _continue_intake(inq, t)


def _context(user: str) -> str:
    """What's in progress for this user, for the language model: only facts from the state, so it has nothing to make up."""
    lines = []
    for i in sorted(state()["inquiries"].values(), key=lambda x: x["created_at"], reverse=True)[:6]:
        if i["user"] != user:
            continue
        counts = {}
        for th in i["threads"].values():
            counts[STATUS_LABEL[th["status"]]] = counts.get(STATUS_LABEL[th["status"]], 0) + 1
        g = i["gates"].get(i.get("gate") or "", {})
        req = i.get("requirement") or {}
        dest = req.get("destination") or {}
        bits = []
        if req:
            bits.append(f"deliver to {dest.get('project_name') or dest.get('city')}" + (f" ({dest['address']})" if dest.get("address") else "")
                        + f" by {_date(req['required_by'])}")
        if i.get("rfq") and i["rfq"].get("response_due"):
            bits.append(f"quotations due {_date(i['rfq']['response_due'])}" + (" (RFQ sent)" if i["rfq"].get("sent_at") else " (RFQ not sent yet)"))
        if i.get("candidates"):
            sel = sum(1 for c in i["candidates"] if c["selectable"])
            reasons = sorted({c["excluded_reason"] for c in i["candidates"] if c.get("excluded_reason")})
            bits.append(f"{len(i['candidates'])} matching vendors, {sel} selectable" + (f"; excluded because: {' | '.join(reasons[:3])}" if reasons else ""))
        lines.append(f"- {i['id']} {i.get('title')}: {INQ_LABEL.get(i['status'], i['status'])}"
                     + (f"; {'; '.join(bits)}" if bits else "")
                     + (f"; vendors: {', '.join(f'{n} {k}' for k, n in counts.items())}" if counts else "")
                     + ("; WAITING FOR APPROVAL: " + g["title"] if g.get("status") == "pending" else "; nothing waiting for approval"))
    orders = _orders_of(user)[:8]
    if orders:
        lines.append("Purchase orders (full records):")
        lines += [_order_record(o) for o in orders]
    return "\n".join(lines)


SHOW_SHORTLIST = re.compile(r"\b(show|see|open|display)\b.{0,20}\b(shortlist|vendor list|rfq)\b", re.I)
WHY_BLOCKED = re.compile(r"\bwhy\b.{0,40}\b(can'?t|cannot|can not|unable|not able|couldn'?t|won'?t|isn'?t|not)\b.{0,50}"
                         r"\b(select|tick|choose|pick|send|approve|rfq|vendors?|order)\b", re.I)


def _why_blocked(actor: dict[str, Any], text: str, t: datetime) -> None:
    user = actor["email"]
    inq = _find_inquiry(user, text, {"awaiting_rfq_approval", "no_match", "collecting", "choosing_sources", "searching_online", "asking_referrals"})
    if not inq:
        post(user, "I don't see a request of yours waiting for vendors to be picked. Tell me what you need (item, quantity, site, deadline).", at=t)
        return
    lines = []
    if inq["status"] == "collecting":
        lines.append(f"**{inq['title']}** isn't screened yet: I'm still waiting for details (see my last question).")
    elif inq["status"] == "choosing_sources":
        lines.append(f"For **{inq['title']}** I'm waiting for you to say where else to look (online, our vendors' suggestions, both, or just our database).")
    elif inq["status"] in ("searching_online", "asking_referrals"):
        lines.append("I'm still " + ("searching online" if inq["status"] == "searching_online" else "waiting for the vendors I messaged to reply")
                     + "; the shortlist comes when that's done. Say **don't wait** to see the options now.")
    else:
        req = inq["requirement"]
        cands = inq["candidates"]
        sel = [c for c in cands if c["selectable"]]
        if not cands:
            lines.append(f"No vendor in the database sells {_lc(req['label'])}" + (f" rated {req['spec_text']}" if req["specs"] else "")
                         + ", so there's nobody to select. Say **search online** or **ask our vendors**.")
        elif not sel:
            lead = min((c["lead_days"] for c in cands), default=None)
            lines.append(f"All {len(cands)} vendors are greyed out because **none can deliver by {_date(req['required_by'])}**"
                         + (f" (the fastest needs about {lead} days for dispatch and transit)" if lead else "") + ". "
                         "Give me a later delivery deadline and they become selectable. A date for **quotations** is set separately: say \"quotes by …\".")
        else:
            ex = [c for c in cands if not c["selectable"]]
            lines.append(f"{len(sel)} of {len(cands)} vendors can be ticked." + (" Greyed-out ones: " + "; ".join(
                f"{c['vendor_name']}: {c['excluded_reason']}" for c in ex[:4]) + "." if ex else ""))
            flagged = [c for c in sel if c.get("excluded_reason")]
            if flagged:
                lines.append(f"{len(flagged)} are selectable but flagged (low trust), so they aren't ticked by default.")
        g = inq["gates"].get(inq.get("gate") or "")
        if sel and not (g and g["status"] == "pending" and g["type"] == "send_rfq"):
            lines.append("The **Approve and send RFQ** button isn't active because a different question is open"
                         + (f" ({_lc(g['title'])})" if g and g["status"] == "pending" else "") + ": answer it, or say **show the shortlist** to get a fresh one.")
        elif sel:
            lines.append("To send: in the **latest** shortlist card, tick the vendors you want and press **Approve and send RFQ** (or reply **yes**). "
                         "Older shortlist cards are locked once a newer one is posted.")
    if actor.get("role") not in APPROVER_ROLES:
        lines.append(f"Also, you're signed in as **{actor.get('role', '').replace('_', ' ')}**: only a Procurement Manager can send an RFQ.")
    post(user, " ".join(lines), inquiry_id=inq["id"], at=t)


def _change_response_due(inq: dict[str, Any], due: datetime, t: datetime) -> None:
    """The date vendors must quote by. Separate from (and before) the delivery deadline."""
    req, rfq = inq["requirement"], inq["rfq"]
    need = _dt(req["required_by"])
    if due.date() <= t.date():
        post(inq["user"], "That date for quotations has already passed. Give me a date in the future.", inquiry_id=inq["id"], at=t)
        return
    if due.date() >= need.date():
        post(inq["user"], f"Quotations must come in before the delivery deadline ({_date(req['required_by'])}), or there's no time to order. "
             f"Pick a date before that, or change the delivery deadline first.", inquiry_id=inq["id"], at=t)
        return
    due = due.replace(hour=18, minute=0, second=0, microsecond=0)
    rfq["response_due"] = _iso(due)
    inq["response_due_set"] = _iso(due)
    rfq["terms"] = [x for x in rfq["terms"] if not x.startswith("Quotations due by")] + [f"Quotations due by {due.strftime('%d %b %Y')}."]
    _timeline(inq, f"Quotation due date set to {_date(_iso(due))}", t)
    if inq["status"] == "rfq_sent":
        state()["events"] = [e for e in state()["events"] if not (e["kind"] == "rfq_deadline" and e.get("inquiry_id") == inq["id"])]
        _schedule(due, "rfq_deadline", inquiry_id=inq["id"])
        for th in inq["threads"].values():
            if th["status"] == "rfq_sent":
                _say(th, "buyer", f"Update to {rfq['id']}: please send your quotation by {due.strftime('%d %b %Y')}.", t, kind="message")
        post(inq["user"], f"Done: vendors who haven't quoted yet now have until **{_date(_iso(due))}**. The delivery deadline stays "
             f"**{_date(req['required_by'])}**.", inquiry_id=inq["id"], at=t)
        return
    g = _open_gate(inq, "send_rfq", t, {"vendor_ids": [c["vendor_id"] for c in inq["candidates"] if c.get("recommended") and c["selectable"]]})
    post(inq["user"], f"Updated the RFQ: quotations due by **{_date(_iso(due))}**. Delivery to site is still required by "
         f"**{_date(req['required_by'])}**. Please check it again below.",
         card={"type": "shortlist", "data": {"requirement": req, "rfq": rfq, "candidates": inq["candidates"]}},
         inquiry_id=inq["id"], gate_id=g["id"], at=t)


SPEND = re.compile(r"\b(invest\w*|spen[dt]\w*|spending|expenditure|expenses?|outlay|budget (?:used|left|remaining|status|utili[sz]\w*)|money (gone|used|spent)|how much (have|did|has) (i|we|it)\b(?! (order|buy)))", re.I)


def project_in_text(text: str) -> Optional[dict[str, Any]]:
    """A project named or described in the text: "Hinjewadi", "Chakan site", or "the data centre project at Pune"."""
    p = projects.match(text, projects.all_projects(), strong=True)
    if p:
        return p
    city = db.find_city(text)
    here = projects.in_city(city) if city else []
    return here[0] if len(here) == 1 else (projects.match(text, here) if here else None)


def project_orders(pid: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    inqs = [i for i in state()["inquiries"].values() if i.get("project_id") == pid or i["draft"].get("site") == pid]
    ids = {i["id"] for i in inqs}
    return inqs, [o for o in state()["orders"].values() if o["inquiry_id"] in ids]


def _rs(x: float) -> str:
    if not x:
        return "₹0"
    return inr(round(x)).replace(".00", "") + (f" (₹{x / 1e7:.2f} Cr)" if x >= 1e7 else f" (₹{x / 1e5:.2f} lakh)" if x >= 1e5 else "")


def _spend(user: str, text: str, t: datetime) -> None:
    """How much has gone into a project: KayaAI's own purchase orders (exact, from our records), next to the budget and
    spend recorded in the project file. Answered from data, never by the language model."""
    p = project_in_text(text)
    if not p:
        rows = []
        for q in projects.all_projects():
            _, os_ = project_orders(q["id"])
            rows.append(f"| {q['short']} ({q['city']}) | {_rs(sum(o['total'] for o in os_))} ({len(os_)}) | {_rs(q['spent_inr'])} of {_rs(q['budget_inr'])} |")
        post(user, "Spending by project. **KayaAI orders** are the purchase orders placed through me (incl. GST & freight); the **project record** is the "
             "budget and spend kept in the project file (all categories, maintained separately).\n\n| Project | KayaAI orders (POs) | Project record: spent of budget |\n|---|---|---|\n"
             + "\n".join(rows) + "\n\nAsk about one project (e.g. \"spend on Hinjewadi DC\") for the breakdown.", at=t)
        return
    inqs, orders = project_orders(p["id"])
    total = sum(o["total"] for o in orders)
    done = [o for o in orders if o["status"] == "delivered"]
    pending = [o for o in orders if o["status"] != "delivered"]
    by_item: dict[str, list] = {}
    for o in orders:
        by_item.setdefault(_lc(o["product"]) if o.get("product") else "items", []).append(o)
    saved = sum((i.get("plan") or {}).get("savings_vs_opening", 0) for i in inqs if i["order_ids"])
    open_reqs = [i for i in inqs if i["status"] in ("awaiting_rfq_approval", "rfq_sent", "awaiting_order_approval", "evaluating", "requery")]
    lines = [f"**{p['name']}** ({p['city']} {p['pincode']})", ""]
    if orders:
        lines.append(f"Through KayaAI you've committed **{_rs(total)}** in **{len(orders)} purchase order{'s' if len(orders) != 1 else ''}** (incl. GST & freight):")
        for item, os_ in sorted(by_item.items(), key=lambda kv: -sum(o["total"] for o in kv[1])):
            lines.append(f"- {item}: {_rs(sum(o['total'] for o in os_))} ({', '.join(o['id'] + ' · ' + o['vendor_name'] for o in os_)})")
        lines.append(f"- Delivered: {_rs(sum(o['total'] for o in done))} ({len(done)}) · still to arrive: {_rs(sum(o['total'] for o in pending))} ({len(pending)})")
        if saved > 0:
            lines.append(f"- Negotiation saved {_rs(saved)} against the vendors' opening quotes")
    else:
        lines.append("No purchase orders have been placed through KayaAI for this project yet.")
    from procureai.market import project_history
    past = project_history.links().get(p["id"], [])
    if past:
        ps = project_history.summary(past)
        lines.append(f"\nEarlier orders for this site (before KayaAI, from the vendors' order history): **{_rs(ps['value_incl_gst'])}** in {ps['orders']} orders "
                     f"from {len(ps['vendors'])} vendors, {ps['on_time']} of {ps['orders']} delivered on time (values at list price + GST, estimated).")
    if open_reqs:
        lines.append(f"\nNot yet committed: {len(open_reqs)} request{'s' if len(open_reqs) != 1 else ''} still in progress ({', '.join(i['title'] for i in open_reqs[:3])}).")
    pct = round(100 * p["spent_inr"] / p["budget_inr"]) if p.get("budget_inr") else 0
    lines.append(f"\nProject record: **{_rs(p['spent_inr'])}** spent of a **{_rs(p['budget_inr'])}** budget ({pct}%), all categories. That figure is "
                 "kept in the project file, separately from KayaAI.")
    lines.append("\n*Committed means the PO is placed. Payments to vendors aren't tracked in KayaAI, so this isn't the amount paid out.*")
    post(user, "\n".join(lines), at=t)


def _reask(user: str) -> Optional[str]:
    """After a bare "yes" with nothing waiting for approval: the user's earlier question, if our last reply asked about it."""
    msgs = _chat(user)
    for i in range(len(msgs) - 2, 0, -1):
        if msgs[i]["role"] == "assistant":
            if msgs[i]["text"].rstrip().endswith("?") and msgs[i - 1]["role"] == "user":
                return msgs[i - 1]["text"]
            return None
    return None


def _converse(actor: dict[str, Any], text: str, t: datetime) -> None:
    user = actor["email"]
    hist = [{"role": m["role"], "text": m["text"]} for m in _chat(user)[-9:-1] if m["text"]]
    cat = [p["label"] for p in db.base_product_types().values()]
    reply = brain.converse(text, user_name=actor["name"], role=actor.get("role", ""), org=ORG, catalogue=cat,
                           context=_context(user), history=hist, now=t.strftime("%d %b %Y"))
    post(user, reply, at=t)


NEW_REQUEST = re.compile(r"\b(i|we)\s*(?:'d|would)?\s*(want|need|would like|wanna|have)\s+to\s+(order|buy|purchase|procure|get|source)\b"
                         r"|\bplease\s+(order|procure|buy|source)\b|\bnew\s+(order|request|requirement)\b|\b(can|could) you\s+(order|buy|procure|source)\b", re.I)


def _new_inquiry(actor: dict[str, Any], req: dict[str, Any], text: str, t: datetime, clarify: Optional[dict] = None) -> None:
    if clarify:
        clarify["words"] = _DETERMINER.sub("", clarify.get("words", "")) or clarify.get("words", "")  # "some bulbs" -> "bulbs"
    if clarify and not req.get("product_type"):
        # "I want to order bulbs" again while the bulb request still waits for its type: carry on with that one, don't open another
        same = [i for i in state()["inquiries"].values() if i["user"] == actor["email"] and i["status"] == "collecting"
                and not i["draft"].get("product_type")
                and _norm((i["draft"].get("clarify") or {}).get("words", "")) == _norm(clarify.get("words", ""))]
        if same:
            inq = max(same, key=lambda i: i["created_at"])
            _merge(inq, {k: v for k, v in req.items() if k not in ("product_type", "specs") and v})
            _site_from_text(inq, text)
            inq["draft"]["clarify"] = clarify
            inq["draft"].setdefault("raw", []).append(text)
            return _continue_intake(inq, t)
    # an unfinished request of the same item is replaced by the new one, so a later "20 chairs" can't land in a stale draft
    for old in state()["inquiries"].values():
        if (old["user"] == actor["email"] and old["status"] == "collecting" and req.get("product_type")
                and old["draft"].get("product_type") in (None, req.get("product_type"))):
            old["status"] = "cancelled"
            _timeline(old, "Replaced by a newer request", t)
    n = _seq("inq")
    inq = {
        "id": f"INQ-{t.year}-{n:03d}", "user": actor["email"], "created_by": actor, "created_at": _iso(t),
        "status": "collecting", "draft": {"specs": {}, "assumptions": [], "raw": []}, "candidates": [], "rfq": None,
        "threads": {}, "plan": None, "gates": {}, "gate": None, "order_ids": [], "timeline": [],
    }
    state()["inquiries"][inq["id"]] = inq
    _timeline(inq, f"Request created by {actor['name']}", t)
    _merge(inq, req)
    _site_from_text(inq, text)
    inq["draft"]["raw"].append(text)
    if (pid := _SITE_HINT["pid"]) and not inq["draft"].get("site") and not inq["draft"].get("city"):
        p = projects.get(pid)
        inq["draft"].update(site=pid, city=p["city"])
        inq["project_id"] = pid
    if clarify:
        inq["draft"]["clarify"] = clarify
    _continue_intake(inq, t)


_PREF = re.compile(
    r"\b(?:pref[a-z]*(?:\s+is|\s+for)?|ideally|if possible|better if|nice to have)\b[:\s]+(?:it\s+is\s+|it'?s\s+|to be\s+|a |an |the |in |for )?"
    r"([a-z0-9][\w\s\-/&]{1,40}?)\s*(?=[,.;!)]|\band\b|\bbut\b|\bby\b|\bfor\b|\bat\b|\bif\b|$)"
    r"|\b([a-z][\w\-]{1,20}(?:\s+[a-z][\w\-]{1,20})?)\s+(?:is\s+|would be\s+)?preferred\b", re.I)


def preferences(texts: list[str]) -> list[str]:
    """Soft wishes next to the hard specs: "any colour, preferably black" keeps "black" as a preference, not a requirement."""
    out: list[str] = []
    for txt in texts:
        for m in _PREF.finditer(txt or ""):
            p = re.sub(r"\s+", " ", (m.group(1) or m.group(2) or "")).strip(" -/").lower()
            if p and p not in ("it", "this", "that", "one", "ones", "to") and p not in out:
                out.append(p)
    return out[:4]


def _merge(inq: dict[str, Any], req: dict[str, Any]) -> None:
    d = inq["draft"]
    old_city = d.get("city")
    if req.get("product_type") and d.get("product_type") and req["product_type"] != d["product_type"]:
        d.pop("unit", None)  # a different item: the old count unit doesn't apply
    for k in ("product_type", "quantity", "deadline", "city", "budget", "unit"):
        if req.get(k) is not None:
            d[k] = req[k]
    _resolve_site(d, req, old_city)
    if req.get("specs"):
        d["specs"].update(req["specs"])
    for a in req.get("assumptions", []):
        if a not in d["assumptions"]:
            d["assumptions"].append(a)


def _resolve_site(d: dict[str, Any], req: dict[str, Any], old_city: Optional[str]) -> None:
    """Deliver to the exact project site: a named project is used as is; a city with one of our projects uses that site;
    a city with several asks which one; a city without a project of ours stays a city (address to be confirmed)."""
    if req.get("site") and (projects.get(req["site"]) or {}).get("status") not in projects.ACTIVE:
        # a completed or on-hold site can't take deliveries: say so and offer the active ones, never deliver there silently
        d["site_blocked"] = req["site"]
        d.pop("site", None)
        same = [p for p in projects.active() if p["city"] == (projects.get(req["site"]) or {}).get("city")]
        d["site_options"] = [p["id"] for p in (same or projects.active())]
        return
    if req.get("site"):
        d["site"] = req["site"]
        d.pop("site_options", None)
        return
    city = d.get("city")
    if req.get("city") and (req["city"] != old_city or not d.get("site")):
        if d.get("site") and (projects.get(d["site"]) or {}).get("city") == req["city"]:
            return
        d.pop("site", None)
        d.pop("site_none", None)
        here = projects.in_city(city)
        if len(here) == 1:
            d["site"] = here[0]["id"]
            d.pop("site_options", None)
        elif len(here) > 1:
            d["site_options"] = [p["id"] for p in here]
        else:
            d.pop("site_options", None)
    elif req.get("site_hint") and not d.get("site") and not d.get("city") and len(projects.active()) > 1:
        d["site_options"] = [p["id"] for p in projects.active()]


def _site_answer(inq: dict[str, Any], text: str, t: datetime) -> bool:
    """The user answered "which site?". Returns True if handled."""
    d = inq["draft"]
    pid = projects.pick(text, d["site_options"])
    other = re.search(r"\b(other|different|another|none of (these|them)|not (a|any) (project|site)|city only)\b", text, re.I)
    if not pid and not other and brain.available() and not _details_only(text, t):
        # "the one near the airport", "where the cooling work is": let the model read which site is meant
        opts = [projects.get(x) for x in d["site_options"]]
        ch = brain.pick_option(text, [{"name": p["name"], "spec": f"{p['type']}, {p['address']} {p['pincode']}, site manager {p['site_manager']}"}
                                      for p in opts], "delivery site")
        if ch.get("choice"):
            pid = opts[ch["choice"] - 1]["id"]
    if not pid and not other:
        return False
    req = parse.parse_requirement(text, t)
    req.pop("site", None)
    req.pop("city", None) if pid else None
    if pid:
        p = projects.get(pid)
        d.update(site=pid, city=p["city"])
        _timeline(inq, f"Delivery site: {p['name']}", t)
    else:
        d["site_none"] = True
    d.pop("site_options", None)
    _merge(inq, {k: v for k, v in req.items() if k in ("deadline", "budget", "quantity")})
    d["raw"].append(text)
    _continue_intake(inq, t)
    return True


OPEN_STATUSES = {"collecting", "choosing_sources", "awaiting_rfq_approval", "no_match", "searching_online", "asking_referrals", "rfq_sent", "requery",
                 "evaluating", "awaiting_order_approval", "ordered"}
EDITABLE = {"collecting", "awaiting_rfq_approval", "no_match"}
CANCEL = re.compile(r"\bcancel\b|\bforget (about )?(it|this|that|the)\b|\bdrop (it|this|that|the request)\b|\bno longer (want|need)"
                    r"|\b(don'?t|dont|do not) (want|need)\b[^.?!]{0,30}\bany ?more\b|\bnot (needed|required) any ?more|\bchanged my (plan|mind)", re.I)
NEGATION = re.compile(r"\b(don'?t|dont|do not|not|no|never|wait|hold|stop|cancel|later|yet)\b", re.I)


def _waiting(user: str, gated: Optional[dict[str, Any]]) -> str:
    """What KayaAI asked the user and is still waiting for, in words the model can match the reply against."""
    n = len(_chat(user))
    out = []
    if (p := state().get("pending_issue", {}).get(user)) and 0 <= n - p.get("n", -99) <= 3:
        o = state()["orders"].get(p.get("order_id") or "")
        out.append(f"what to do about the problem with {o['id']} ({o['vendor_name']}): refund, replacement or just a complaint" if p.get("ask") == "remedy" and o
                   else f"how many units of {o['id']} are affected" if o else "which purchase order the problem is about: " + ", ".join(p.get("choices") or []))
    if (p := state().get("pending_recall", {}).get(user)) and 0 <= n - p["n"] <= 3:
        out.append("which of these requests they mean (site, number or both): " + ", ".join(p["choices"]))
    for i in state()["inquiries"].values():
        if i["user"] != user or i["status"] != "collecting":
            continue
        d = i["draft"]
        if d.get("clarify"):
            out.append(f"which type of {d['clarify']['words']} for {i['id']}: " + "; ".join(f"{k}. {o_['name']}" for k, o_ in enumerate(d["clarify"]["options"], 1)))
        elif d.get("site_options") and not d.get("site"):
            out.append(f"which site {i['id']} goes to")
    if gated:
        g = gated["gates"][gated["gate"]]
        out.append("whether to search online, ask our vendors for suggestions, both, or just use our database" if g["type"] == "sourcing_choice"
                   else f"approval (yes/no): {g['title']}")
    return "\n".join(f"- {x}" for x in out) or "nothing"


def _claims_context(user: str) -> str:
    rows = [f"- {c['id']} on {o['id']} ({o['vendor_name']}): {c['qty']} units {c['issue']}, asked for {c['remedy']}, status {c['status']}"
            + (f", vendor agreed {c.get('agreed_remedy') or ''} for {c.get('agreed_qty')} units" if c.get("agreed_qty") else "")
            for o in _orders_of(user) for c in o.get("claims", []) if c["status"] not in ("draft", "rejected", "superseded")]
    return "\n".join(rows[-6:]) or "none"


CLAIM_LABEL = {"raised": "sent, waiting for their reply", "evidence_sent": "evidence sent, waiting for their reply", "accepted": "accepted by the vendor",
               "counter_replacement": "vendor offered a replacement instead", "partial": "partly accepted", "evidence_needed": "vendor asked for evidence",
               "disputed": "disputed by the vendor"}


def _agreed_remedy(c: dict[str, Any]) -> Optional[str]:
    """What the vendor agreed to: recorded since; for older claims a plain complaint was settled by replacement."""
    if c.get("agreed_remedy"):
        return c["agreed_remedy"]
    if c["status"] in ("accepted", "partial"):
        return c["remedy"] if c["remedy"] in ("refund", "credit_note", "discount") else "replacement"
    return "replacement" if c["status"] == "counter_replacement" else None


def _claim_about(user: str, text: str, u: dict[str, Any]) -> Optional[tuple[dict[str, Any], dict[str, Any]]]:
    """The complaint already raised that this message describes again (same order, same number of units if one is given)."""
    o, cands = _match_order(user, text, u)
    pool = [o] if o else cands or _orders_of(user)
    nums = {int(x) for x in re.findall(r"\b\d+\b", parse.no_money(text))}
    hits = [(x, c) for x in pool for c in x.get("claims", []) if c["status"] not in ("draft", "rejected", "superseded")
            and (not nums or c["qty"] in nums or c.get("agreed_qty") in nums)]
    return max(hits, key=lambda h: h[1].get("answered_at") or h[1].get("created_at") or "") if hits else None


def _llm_route(actor: dict[str, Any], text: str, u: dict[str, Any], meant: str, gated: Optional[dict[str, Any]], t: datetime) -> bool:
    """Act on the model's reading when it's sure. Returns False to let the rules handle it (answers to our own questions,
    details of a request being set up, approvals): those need exact parsing, which the rules do."""
    user = actor["email"]
    n = len(_chat(user))
    pend_issue = (p := state().get("pending_issue", {}).get(user)) and 0 < n - p.get("n", -99) <= 3
    pend_recall = (p := state().get("pending_recall", {}).get(user)) and 0 < n - p["n"] <= 3
    req0 = parse.parse_requirement(text, t)
    if meant in ("clear_chat", "restore_chat", "open_page", "app_request"):
        _app_action(actor, text, meant, u, t)
        return True
    if meant == "spend" and not req0.get("quantity"):
        _spend(user, text, t)
        return True
    if meant == "recall" and not pend_recall:
        past = RECALL.search(text) or re.search(r"\b(we|our|us|i)\b.{0,40}\b(order\w*|bought|purchas\w*|paid|deliver\w*|received|got)\b|\b(PO|po)-?\d|"
                                                 r"\b(vendor|supplier|delivery|order)s?\b.{0,30}\b(was|were|did|late|on time)\b|\b(which|who)\b.{0,30}\b(vendor|supplier)\b", text, re.I)
        if not past and not (_focus_ids(user, recent=4) and _same_items(user, parse.find_product(text))):
            _converse(actor, text, t)  # a general question ("fly ash vs red bricks?"), not about our past orders
            return True
        _recall(actor, text, u, t)
        return True
    if meant in ("order_issue", "complaint_followup") and not pend_issue:
        if oc := _remedy_change(user, text, u):
            _claim_followup(actor, oc, text, t)
            return True
        if (oc := _open_claim(user)) and (meant == "complaint_followup" or CLAIM_FOLLOWUP.search(text) or _ATTACH["now"]):
            _claim_followup(actor, oc, text, t)
            return True
        if meant == "complaint_followup" and (known := _claim_about(user, text, u)):
            o, c = known  # about a complaint already raised, asking nothing new: say where it stands, don't open a second one
            agreed = (f"{o['vendor_name']} agreed to {REMEDY_WORDS.get(_agreed_remedy(c), 'settle')} of {c['agreed_qty']:,} units"
                      + (f" within {c['days']} days" if c.get("days") else "") if c.get("agreed_qty") else "")
            post(user, f"You already raised this: complaint **{c['id']}** on **{o['id']}** ({o['vendor_name']}, delivered {_date(o['delivered_at'])}): "
                 f"{c['qty']:,} units {c['issue'].replace('_', ' ')}, asked for {REMEDY_WORDS.get(c['remedy'], c['remedy'])}. "
                 f"Status: **{CLAIM_LABEL.get(c['status'], c['status'])}**" + (f"; {agreed}" if agreed else "") + ".\n\n"
                 "Are these **new** defects (I'll raise a separate complaint), or do you want something changed on this one "
                 "(e.g. \"ask for a refund instead\", or attach photos)?", inquiry_id=o["inquiry_id"], at=t)
            _focus(user, [o["id"]])
            nums = [int(x) for x in re.findall(r"\b\d+\b", parse.no_money(text))]
            state().setdefault("pending_issue", {})[user] = {"order_id": o["id"], "claim_id": c["id"], "ask": "new_or_existing", "text": text,
                                                             "qty": nums[0] if len(nums) == 1 and nums[0] <= o["quantity"] else None, "n": len(_chat(user))}
            return True
        if meant == "order_issue":
            if parse.is_question(text) and not (_wanted_remedy(text) or re.search(r"\b(complain\w*|raise|claim|tell (them|the vendor)|ask (them|the vendor))\b", text, re.I)) \
                    and _orders_of(user):
                _recall(actor, text, u, t)  # "which vendor was late?" asks for information, it doesn't report a problem
                return True
            _order_issue(actor, text, u, t)
            return True
        return False
    if meant == "message_vendor" and not pend_issue:
        _message_vendor(actor, text, u, t)
        return True
    if meant in ("status", "vendor_trust", "delivery", "negotiation_chat") and not req0.get("quantity") and not pend_issue:
        if _focus_ids(user, recent=6) and _same_items(user, parse.find_product(text)) and meant != "negotiation_chat":
            _recall(actor, text, u, t)  # a follow-up about the orders we were just discussing
        else:
            _answer(user, {"vendor_trust": "trust", "negotiation_chat": "thread"}.get(meant, meant), text)
        return True
    if meant in ("question", "small_talk") and not req0.get("quantity") and not pend_issue and not pend_recall:
        _converse(actor, text, t)
        return True
    return False


def _understand(user: str, text: str, gated: Optional[dict[str, Any]]) -> dict[str, Any]:
    """The local model's reading of the whole message, given what's open and what we last asked."""
    if not brain.available():
        return {}
    rows = []
    for i in sorted(state()["inquiries"].values(), key=lambda x: x["created_at"], reverse=True):
        if i["user"] != user or i["status"] not in OPEN_STATUSES or len(rows) >= 6:
            continue
        d = i["draft"]
        wait = ("which type" if d.get("clarify") else "which site" if d.get("site_options") and not d.get("site") else
                ", ".join(k for k, ok in (("quantity", d.get("quantity")), ("delivery date", d.get("deadline")),
                                          ("delivery place", d.get("city") or d.get("site"))) if not ok)) if i["status"] == "collecting" else ""
        rows.append(f"- {i['id']}: {i.get('title') or 'new request'}, {INQ_LABEL.get(i['status'], i['status'])}" + (f", we asked for: {wait}" if wait else ""))
    g = None
    if gated:
        g = next((x["gates"][gated["gate"]] for x in state()["inquiries"].values() if gated["gate"] in x["gates"]), None)
    last = next((m["text"] for m in reversed(_chat(user)[:-1]) if m["role"] == "assistant" and m["text"]), "")
    hist = [{"role": m["role"], "text": m["text"]} for m in _chat(user)[-11:-1] if m.get("text")]
    return brain.understand(text, "\n".join(rows), f"{g['title']} ({g['inquiry_id']})" if g else "", last, _orders_context(user), hist,
                            waiting=_waiting(user, gated), claims=_claims_context(user))


def _orders_of(user: str) -> list[dict[str, Any]]:
    return sorted((o for o in state()["orders"].values() if o["user"] == user), key=lambda o: o["placed_at"], reverse=True)


def _site_of(o: dict[str, Any]) -> str:
    inq = state()["inquiries"].get(o["inquiry_id"]) or {}
    p = projects.get(inq.get("project_id") or (inq.get("draft") or {}).get("site"))
    return f"{p['short']} ({p['city']})" if p else ((inq.get("requirement") or {}).get("destination") or {}).get("city", "")


def _orders_context(user: str) -> str:
    return "\n".join(f"- {o['id']}: {o['quantity']:,} x {o['product']}, {o['vendor_name']}, {_site_of(o)}, "
                     + (f"delivered {_date(o['delivered_at'])}" if o.get("delivered_at") else STAGE_LABEL.get(o.get("stage"), o["status"]).lower())
                     for o in _orders_of(user)[:10])


COMPLAINT = re.compile(r"\b(damaged?|broken|break|cracked|torn|scratched|dented|defect\w*|faulty|not working|doesn'?t work|stopped working|poor quality|bad quality|short(?:-| )?suppl\w*|missing|wrong (?:item|product|model|size)"
                       r"|complain\w*|refund|repay\w*|money back|reimburs\w*|replace(?:ment)?|credit note|overcharg\w*)\b", re.I)
_ISSUE_RULES = [("damaged", r"damag|broken|cracked"), ("defective", r"defect|faulty|not working|doesn'?t work|stopped working|poor quality|bad quality"), ("damaged", r"torn|scratched|dented|break"), ("short_supply", r"short|missing"),
                ("wrong_item", r"wrong"), ("overcharged", r"overcharg"), ("late", r"\blate\b|delay")]
_REMEDY_RULES = [("refund", r"refund|repay|money back|reimburs"), ("replacement", r"replace"), ("credit_note", r"credit note"), ("discount", r"discount")]


AGREE = re.compile(r"\b(go|going|proceed|do|follow|take|accept|agree)\b.{0,25}\b(your|that|the|this)\b.{0,12}\b(suggestion|advice|recommendation|one|way|option)\b"
                   r"|^\s*(ok|okay|yes|yep|sure|fine|agreed|sounds good|do that|do it)\b[\s.!]*$", re.I)


def _remedy_answer(text: str, u: dict[str, Any], suggested: Optional[str] = None) -> Optional[str]:
    """Answer to "refund, replacement or just a complaint?"."""
    if suggested and AGREE.search(text):
        return suggested
    if re.match(r"^\s*(1|one|first|option 1)\b", text, re.I):
        return "refund"
    if re.match(r"^\s*(2|two|second|option 2)\b", text, re.I):
        return "replacement"
    if re.match(r"^\s*(3|three|third|option 3)\b", text, re.I) or re.search(r"\b(just|only)\b.{0,20}\bcomplain|\bcomplaint (only|first)\b|\bexplanation\b", text, re.I):
        return "complaint_only"
    rule = next((k for k, rx in _REMEDY_RULES if re.search(rx, text, re.I)), None)
    if rule:
        return rule
    if u.get("remedy") in ("refund", "replacement", "credit_note", "discount") and \
            re.search(r"\b(money|pay\w*|return|exchange|new ones?|send (us )?(new|fresh)|swap|back)\b", text, re.I):
        return u["remedy"]  # the model's reading, but only when they said something about it
    if re.search(r"\b(raise|file|lodge|register)\b.{0,15}\bcomplain", text, re.I):
        return "complaint_only"
    return None


GO_AHEAD = re.compile(r"^\s*(go ahead|proceed|do (it|that|so)|send (it|that)|ok(ay)?|yes|yeah|yep|sure|fine|agreed|sounds good)\b", re.I)
ADVICE = re.compile(r"\b(suggest|recommend|advi[cs]e|what should (i|we)|which (is|would be) better|your (view|opinion)|what do you think)\b", re.I)


def _claim_in_play(user: str) -> Optional[tuple[dict[str, Any], dict[str, Any]]]:
    """A complaint the vendor has answered and that we were just talking about (its id in the last few messages)."""
    recent = " ".join(m.get("text") or "" for m in _chat(user)[-5:])
    for o in _orders_of(user):
        for c in reversed(o.get("claims", [])):
            if c["status"] in ("counter_replacement", "accepted", "partial", "disputed", "evidence_needed") and c["id"] in recent \
                    and not c.get("closed_by_user"):
                return o, c
    return None


def _claim_advice(actor: dict[str, Any], text: str, oc: tuple[dict[str, Any], dict[str, Any]], t: datetime) -> None:
    """"What do you suggest?" after the vendor answered a complaint: advise refund or their replacement from the record,
    remember it, and act only when the user says go ahead. Never claims anything was sent."""
    user = actor["email"]
    o, c = oc
    th = state()["inquiries"][o["inquiry_id"]]["threads"][o["vendor_id"]]
    theirs = next((m["text"] for m in reversed(th["messages"]) if m["from"] != "buyer"), "")
    ours = next((m["text"] for m in reversed(th["messages"]) if m["from"] == "buyer"), "")
    facts = (_order_record(o) + f"\n- complaint {c['id']}: {c['qty']} units {voice.ISSUE_WORDS.get(c['issue'], c['issue'])}, worth {inr(c['amount'])} incl. GST"
             + f"\n- our last message to them: {ours[:400]}\n- their latest reply: {theirs[:400]}"
             + (f"\n- their CURRENT offer: replace the units within {c['days']} days (older day counts no longer apply)" if c.get("days") else "")
             + "\n- options: insist on the refund, or accept their replacement")
    reply = brain.converse(f"{text}\n(Recommend ONE option, refund or replacement, and why, in 2-3 sentences, using only these facts. "
                           "Do not write a message to the vendor and do not say anything was sent.)", user_name=actor["name"], role=actor.get("role", ""),
                           org=ORG, catalogue=[], context=facts, history=[{"role": m["role"], "text": m["text"]} for m in _chat(user)[-5:-1] if m["text"]],
                           now=t.strftime("%d %b %Y"))
    first = re.split(r"(?<=[.!?])\s", reply or "", maxsplit=1)[0]
    suggested = ("replacement" if re.search(r"replac", first, re.I) and not re.search(r"refund", first, re.I) else
                 "refund" if re.search(r"refund", first, re.I) else None)
    if not suggested:  # the model didn't commit: what the user last asked the vendor for stands
        suggested = "refund" if c.get("remedy") == "refund" else "replacement"
        reply = (f"I'd stick with the **{suggested}**: " + ("you already told them you can't wait for a replacement." if suggested == "refund"
                 else "it keeps the site supplied."))
    act = f"ask **{o['vendor_name']}** again for the refund of {inr(c['amount'])}" if suggested == "refund" else f"accept **{o['vendor_name']}**'s replacement"
    state().setdefault("pending_claim_advice", {})[user] = {"order_id": o["id"], "claim_id": c["id"], "suggested": suggested, "n": len(_chat(user)) + 1}
    post(user, f"{reply}\n\nSay **go ahead** and I'll {act} on complaint **{c['id']}**. Nothing is sent until you do.", inquiry_id=o["inquiry_id"], at=t)


def _remedy_advice(actor: dict[str, Any], text: str, pend: dict[str, Any], t: datetime) -> None:
    """'What would you suggest?' while we wait for refund / replacement / complaint: the local model advises from the
    order's record (the vendor's history included); the choice stays with the user."""
    user = actor["email"]
    o = state()["orders"][pend["order_id"]]
    v = db.vendor_private(o["vendor_id"]) or {}
    tr = vendor_trust(o["vendor_id"])
    facts = (_order_record(o) + f"\n- problem now: {pend['qty']} units {voice.ISSUE_WORDS.get(pend['issue'], pend['issue'])}"
             + f"\n- vendor trust score {tr['score']}/100, {tr['orders_with_us']} past orders with us; {'; '.join((tr['reasons'] + tr['concerns'])[:3])}"
             + ("\n- options: 1 refund, 2 replacement, 3 complaint first and decide after their reply"))
    reply = brain.converse(f"{text}\n(Advise which option fits and why, in 2-4 sentences, using only these facts.)", user_name=actor["name"],
                           role=actor.get("role", ""), org=ORG, catalogue=[], context=facts,
                           history=[{"role": m["role"], "text": m["text"]} for m in _chat(user)[-5:-1] if m["text"]], now=t.strftime("%d %b %Y"))
    pend["n"] = len(_chat(user)) + 1  # still waiting for their choice
    if reply:  # remember what we advised, so "go with your suggestion" means it
        m_ = re.search(r"option\s*\**\s*([123])", reply, re.I)
        pend["suggested"] = ({"1": "refund", "2": "replacement", "3": "complaint_only"}[m_.group(1)] if m_ else
                             next((k for k, rx in (("complaint_only", r"complain"), ("replacement", r"replac"), ("refund", r"refund"))
                                   if re.search(rx, reply.split(".")[0] + reply.split(".")[1] if "." in reply else reply, re.I)), None))
    post(user, (reply or "It depends on whether you still need those units on site: a replacement keeps the site supplied, a refund closes it out.")
         + "\n\nReply **1** (refund), **2** (replacement) or **3** (just a complaint for now), or tell me in your own words.", at=t)


def _focus(user: str, ids: list[str]) -> None:
    """The order(s) we're talking about right now, so "3 of them were broken" knows what "them" is."""
    state().setdefault("focus_orders", {})[user] = {"ids": ids, "n": len(_chat(user))}


def _related_to_question(text: str, c: dict[str, Any]) -> bool:
    """Does a reply share a word with what we asked about or with the options we listed? "LED tube light" relates to the
    bulb question (LED bulb, fluorescent tube), not to the brick question."""
    def words(s: str) -> set[str]:
        return {w.rstrip("s") for w in re.findall(r"[a-z]{3,}", s.lower())} - {"the", "and", "with", "for", "type", "one"}
    pool = words(c.get("words", "")) | {w for o in c.get("options", []) for w in words(f"{o.get('name', '')} {o.get('use', '')}")}
    return bool(words(text) & pool)


def _spec_named(text: str, opt: dict[str, Any]) -> bool:
    """Does the reply repeat a value of the option's spec ("the 9W one")?"""
    vals = {re.sub(r"\s+", "", v.lower()) for v in re.findall(r"\d+(?:\.\d+)?\s*[a-z%°]*", opt.get("spec", ""))}
    said = {re.sub(r"\s+", "", v.lower()) for v in re.findall(r"\d+(?:\.\d+)?\s*[a-z%°]*", text)}
    return bool(vals & said)


_DETERMINER = re.compile(r"^\s*(?:some|a few|few|a|an|the|more|any|several|many)\s+", re.I)


def _just_asked_type(user: str, inq: dict[str, Any]) -> bool:
    """Was our last message (before this one) the "which type?" question of this request?"""
    last = next((m for m in reversed(_chat(user)[:-1]) if m["role"] == "assistant"), None)
    return bool(last and last.get("inquiry_id") == inq["id"] and inq["draft"].get("clarify"))


def _answers_our_question(user: str, inq: dict[str, Any], req: dict[str, Any]) -> bool:
    """Can this message be the answer to the question we asked on `inq` ("which type?", "which site?")? Only if we asked it
    within the last two exchanges, and the message isn't about a different item (then it's a new request)."""
    recent = any(m["role"] == "assistant" and m.get("inquiry_id") == inq["id"] for m in _chat(user)[-5:-1])
    other = req.get("product_type") and inq["draft"].get("product_type") and req["product_type"] != inq["draft"]["product_type"]
    return recent and not other


def _same_items(user: str, ptype: Optional[str]) -> bool:
    """No item named, or the item of the orders we're discussing (so "all the chairs" is about them, not a new purchase)."""
    if not ptype:
        return True
    return any((state()["inquiries"].get(o["inquiry_id"], {}).get("requirement") or {}).get("product_type") == ptype
               for o in state()["orders"].values() if o["id"] in _focus_ids(user))


def _focus_ids(user: str, recent: int = 0) -> list[str]:
    """recent > 0: only if we talked about them within the last `recent` messages."""
    f = state().get("focus_orders", {}).get(user)
    if isinstance(f, list):
        return [] if recent else f
    if not f or (recent and len(_chat(user)) - f["n"] > recent):
        return []
    return f["ids"]


_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _date_hit(text: str, o: dict[str, Any]) -> bool:
    """The message names a day this order was delivered, ordered or due ("17th jan", "Jan 17", "17/01")."""
    days = set()
    for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(?:of\s+)?([a-z]{3})[a-z]*\.?(?:\s*,?\s*(\d{4}))?|\b([a-z]{3})[a-z]*\.?\s*(\d{1,2})(?:st|nd|rd|th)?\b(?:\s*,?\s*(\d{4}))?", text.lower()):
        d, mo, y = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(5), m.group(4), m.group(6))
        if mo in _MONTHS and 1 <= int(d) <= 31:
            days.add((int(d), _MONTHS[mo], int(y) if y else None))
    if not days:
        return False
    for k in ("delivered_at", "placed_at", "required_by"):
        if o.get(k):
            x = _dt(o[k]).date()
            if any(d == x.day and mo == x.month and (y is None or y == x.year) for d, mo, y in days):
                return True
    return False


def _match_order(user: str, text: str, u: dict[str, Any]) -> tuple[Optional[dict[str, Any]], list[dict[str, Any]]]:
    """The order a message is about: the PO id the model read, else the best match on item, quantity, vendor and city.
    Returns (order or None, candidates when it's ambiguous)."""
    mine = _orders_of(user)
    if not mine:
        return None, []
    if (pid := str(u.get("order") or "")) and (o := next((x for x in mine if x["id"].lower() == pid.lower()), None)):
        # the model's pick is trusted only if the message points at it: a split order has sibling POs it can't tell apart
        named = pid.lower() in text.lower() or ((fv := parse.find_vendor(text)) and fv["id"] == o["vendor_id"])
        if named or not any(x["inquiry_id"] == o["inquiry_id"] and x["id"] != o["id"] for x in mine):
            return o, []
    if m := re.search(r"PO-\d{4}-\d+", text, re.I):
        if o := next((x for x in mine if x["id"].lower() == m.group(0).lower()), None):
            return o, []
    ptype = parse.find_product(text)
    v = parse.find_vendor(text) or (parse.find_vendor(u["vendor"]) if u.get("vendor") else None)
    nums = {int(x.replace(",", "")) for x in re.findall(r"(?<![\d.])\d[\d,]*(?![\d.])", text)}
    low = text.lower()
    scored = []
    for o in mine:
        inq = state()["inquiries"].get(o["inquiry_id"]) or {}
        s = 0
        s += 4 if v and v["id"] == o["vendor_id"] else 0
        s += 3 if o["quantity"] in nums else 0
        s += 2 if ptype and (inq.get("requirement") or {}).get("product_type") == ptype else 0
        s += 2 if any(w in low for w in re.findall(r"[a-z]{4,}", o["product"].lower())) else 0
        s += 1 if (o.get("vendor_city") or "").lower() in low or _site_of(o).split(" (")[0].lower() in low or \
            ((inq.get("requirement") or {}).get("destination") or {}).get("city", "").lower() in low else 0
        s += 1 if o["status"] == "delivered" else 0
        s += 5 if _date_hit(text, o) else 0  # "the one delivered on 17th Jan"
        scored.append((s, o))
    scored.sort(key=lambda x: -x[0])
    best = [o for s, o in scored if s == scored[0][0] and s >= 3]
    if len(best) == 1:
        return best[0], []
    near = [o for s, o in scored if s >= 2][:5]
    focus = [x for x in mine if x["id"] in _focus_ids(user)]
    if focus:  # what we were just talking about
        cands = [x for x in (best or near) if x in focus] or focus
    else:
        cands = best if len(best) > 1 else near
    if len(cands) == 1:
        return cands[0], []
    if (o := _llm_pick_order(user, text, cands or mine[:8])):
        return o, []
    return None, cands


_PICKED: dict[tuple, Optional[str]] = {}


def _llm_pick_order(user: str, text: str, cands: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """The rules couldn't tell which order is meant ("the one delivered on 17th Jan"): the local model reads every
    candidate's full record and the recent chat and picks one. Only a real candidate, picked with confidence, counts."""
    if len(cands) < 2 or not brain.available():
        return None
    key = (user, text, tuple(sorted(x["id"] for x in cands)))
    if key not in _PICKED:
        hist = [{"role": m["role"], "text": m["text"]} for m in _chat(user)[-7:] if m.get("text")]
        pid, conf, why = brain.pick(text, {x["id"]: _order_record(x)[2:] for x in cands}, hist, "purchase order")
        _PICKED[key] = pid if conf >= 0.6 else None
        if pid:
            log.info("order picked by the model: %s (%.2f) %s", pid, conf, why)
        if len(_PICKED) > 200:
            _PICKED.clear()
    return next((x for x in cands if x["id"] == _PICKED[key]), None)


RECALL = re.compile(r"\b(remember|recall|remind me|did (we|i) (order|buy|place|get|purchase)|(have|had) (we|i) (ever )?(ordered|bought|placed|purchased)"
                    r"|(we|i) (had )?(ordered|placed|bought|purchased)|last time|who (supplied|delivered|sent)|what happened (to|with))\b", re.I)


def _timeliness(o: dict[str, Any]) -> str:
    """Was the vendor late? Only if they missed a date they could have met: a PO placed after the needed-by date
    can't be delivered by it, so then it's measured from the PO, and the late ordering is said plainly."""
    got, placed = _dt(o["delivered_at"]).date(), _dt(o["placed_at"]).date()
    need = _dt(o["required_by"]).date() if o.get("required_by") else None
    took = (got - placed).days
    if need and placed > need:
        return (f"vendor NOT late: delivered {took} day{'s' if took != 1 else ''} after receiving the PO. The goods still reached site after the "
                f"needed-by date {_date(o['required_by'])} because OUR PO was placed late, on {_date(o['placed_at'])} ({(placed - need).days} days after that date)")
    late = (got - need).days if need else 0
    vs_need = f"{late} days after our needed-by date {_date(o['required_by'])}" if late > 0 else (
        f"{-late} days before our needed-by date {_date(o['required_by'])}" if need and late < 0 else "on our needed-by date" if need else "")
    if o.get("promised"):
        slip = (got - _dt(o["promised"]).date()).days
        if slip > 0:  # both dates matter: the one they committed to, and the one we needed
            return (f"late by {slip} day{'s' if slip != 1 else ''} against the date they committed to ({_date(o['promised'])})"
                    + (f", but {vs_need}, so the site was not held up" if late <= 0 and need else f"; {vs_need}" if vs_need else ""))
        return f"on time: {'on' if slip == 0 else f'{-slip} days before'} the {_date(o['promised'])} they committed to" + (f", {vs_need}" if vs_need else "")
    return f"{late} days late" if late > 0 else "on time"


def _order_record(o: dict[str, Any]) -> str:
    """One order, as facts the language model may use (nothing else)."""
    inq = state()["inquiries"].get(o["inquiry_id"]) or {}
    req = inq.get("requirement") or {}
    dest = req.get("destination") or {}
    bits = [f"{o['id']}: {o['quantity']:,} x {o['product']} from {o['vendor_name']}" + (f" ({o['vendor_city']})" if o.get("vendor_city") else ""),
            f"part of request {o['inquiry_id']} for {req.get('quantity', o['quantity']):,} units in total" if req.get("quantity") and req["quantity"] != o["quantity"] else f"request {o['inquiry_id']}",
            f"for {dest.get('project_name') or _site_of(o)}" + (f", {dest['address']}" if dest.get("address") else ""),
            f"ordered on {_date(o['placed_at'])}" if o.get("placed_at") else "",
            f"needed by {_date(o['required_by'])}" if o.get("required_by") else "",
            (f"price {inr(o['unit_price'])} per unit EXCLUDING GST (GST {o['gst_pct']}% is added on top)" if o.get("unit_price") else ""),
            (f"total paid {inr(o['total'])} including GST" + (f" and {inr(o['freight'])} freight" if o.get("freight") else " (freight included)")
             if o.get("total") else ""),
            f"status: {STAGE_LABEL.get(o.get('stage'), o.get('stage'))}"]
    if o.get("delivered_at"):
        bits.append(f"delivered on {_date(o['delivered_at'])}, " + _timeliness(o))
    elif o.get("eta"):
        bits.append(f"expected {_date(o['eta'])}")
    if o.get("damaged"):
        bits.append(f"vendor's delivery note reported {o['damaged']} damaged units")
    for c in o.get("claims", []):
        bits.append(f"complaint {c['id']}: {c['qty']} units {c['issue']}, asked for {'an explanation first' if c.get('remedy') in (None, 'complaint_only') else c['remedy']}, status {c.get('status')}")
    th = (inq.get("threads") or {}).get(o["vendor_id"]) or {}
    last = next((m for m in reversed(th.get("messages", [])) if m.get("from") != "buyer"), None)
    if last:
        bits.append(f"last message from the vendor ({_date(last['at'])}): \"{last['text'][:160]}\"")
    return "- " + "; ".join(b for b in bits if b)


def _other_request_followup(user: str, text: str) -> Optional[list[str]]:
    """Right after talking about some orders, "and the one at Pune?" / "what about BKC?" asks about the same item's
    other request. Only a question naming a site, request, PO or quantity of a request of that same item counts."""
    focus = [o_ for o_ in (state()["orders"].get(i) for i in _focus_ids(user, recent=6)) if o_]
    if not focus or NEW_REQUEST.search(text) or COMPLAINT.search(text):
        return None
    if not (parse.is_question(text) or re.match(r"\s*(and|what about|how about|tell me about|same for|also)\b", text, re.I)):
        return None
    ptype = (state()["inquiries"].get(focus[0]["inquiry_id"]) or {}).get("requirement", {}).get("product_type")
    reqs: dict[str, list[dict[str, Any]]] = {}
    for x in _orders_of(user):
        inq = state()["inquiries"].get(x["inquiry_id"]) or {}
        if x["product"] == focus[0]["product"] or (ptype and (inq.get("requirement") or {}).get("product_type") == ptype):
            reqs.setdefault(x["inquiry_id"], []).append(x)
    named = _requests_named(text, reqs) if len(reqs) > 1 else []
    return named if named and set(named) != {o_["inquiry_id"] for o_ in focus} else None


def _recall_choice(user: str, text: str, choices: list[str]) -> Optional[list[str]]:
    """The answer to "which one do you mean?": a number, "both", the site/quantity/vendor, or (failing those) the model's pick."""
    if re.search(r"\b(both|all|each|every|everything|all of them|the two)\b", text, re.I):
        return choices
    reqs = {i: [x for x in _orders_of(user) if x["inquiry_id"] == i] for i in choices}
    if (m := re.fullmatch(r"\s*(?:no\.?|number|option|#)?\s*(\d)\s*[.)]?\s*", text, re.I)) and 1 <= int(m.group(1)) <= len(choices):
        return [choices[int(m.group(1)) - 1]]
    if named := _requests_named(text, reqs):
        return named
    if re.search(r"\b(first|1st)\b", text, re.I):
        return choices[:1]
    if re.search(r"\b(second|2nd|last|latest|recent)\b", text, re.I):
        return [choices[1] if re.search(r"second|2nd", text, re.I) else choices[-1]]
    if brain.available():
        hist = [{"role": m["role"], "text": m["text"]} for m in _chat(user)[-4:] if m.get("text")]
        pid, conf, _ = brain.pick(text, {i: _request_line(0, i, p)[3:] for i, p in reqs.items()}, hist, "purchase request")
        if pid in choices and conf >= 0.6:
            return [pid]
    return None


RECALL_OPENER = re.compile(r"\b(remember|recall|remind me|did (we|i)|have (we|i)|(we|i) (had )?(ordered|bought|purchased|placed))\b", re.I)


def _site_words(inq: dict[str, Any]) -> list[str]:
    p = projects.get(inq.get("project_id") or (inq.get("draft") or {}).get("site"))
    if p:
        return [w.lower() for w in [p["short"], p["name"], p["city"], *p.get("aliases", [])]]
    city = ((inq.get("requirement") or {}).get("destination") or {}).get("city")
    return [city.lower()] if city else []


def _requests_named(text: str, reqs: dict[str, list[dict[str, Any]]]) -> list[str]:
    """The requests the message itself points at: by id, PO, quantity, site/city, or a vendor only that request used."""
    low = text.lower()
    nums = {int(x.replace(",", "")) for x in re.findall(r"(?<![\d.])\d[\d,]*(?![\d.])", parse.no_money(text))} - _durations(text)
    out = []
    for iid, part in reqs.items():
        inq = state()["inquiries"].get(iid) or {}
        total = (inq.get("requirement") or {}).get("quantity") or sum(x["quantity"] for x in part)
        others = {x["vendor_id"] for j, p2 in reqs.items() if j != iid for x in p2}
        v = parse.find_vendor(text)
        if (iid.lower() in low or any(x["id"].lower() in low for x in part) or total in nums or any(x["quantity"] in nums for x in part)
                or any(re.search(rf"\b{re.escape(w)}\b", low) for w in _site_words(inq))
                or (v and v["id"] in {x["vendor_id"] for x in part} and v["id"] not in others)):
            out.append(iid)
    return out


def _request_line(n: int, iid: str, part: list[dict[str, Any]]) -> str:
    inq = state()["inquiries"].get(iid) or {}
    total = (inq.get("requirement") or {}).get("quantity") or sum(x["quantity"] for x in part)
    when = sorted(x["placed_at"] for x in part)[0]
    return (f"{n}. **{_site_of(part[0])}**: {total:,} x {part[0]['product']} ({iid}, ordered {_date(when)}), from "
            + " and ".join(f"{x['vendor_name']} ({x['quantity']:,})" for x in part))


def _which_requests(user: str, text: str, mine: list[dict[str, Any]]) -> Optional[list[str]]:
    """None: no ambiguity, carry on as usual. []: asked the user which one. Otherwise the requests meant."""
    ptype = parse.find_product(text)
    words = {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", text.lower())}
    reqs: dict[str, list[dict[str, Any]]] = {}
    for x in mine:
        inq = state()["inquiries"].get(x["inquiry_id"]) or {}
        if (ptype and (inq.get("requirement") or {}).get("product_type") == ptype) or any(w in x["product"].lower() for w in words):
            reqs.setdefault(x["inquiry_id"], []).append(x)
    if len(reqs) < 2:
        return None
    named = _requests_named(text, reqs)
    if named:
        return named
    focus = {o_["inquiry_id"] for o_ in (state()["orders"].get(i) for i in _focus_ids(user, recent=6)) if o_}
    if focus and focus <= set(reqs) and not RECALL_OPENER.search(text):
        return sorted(focus)  # a follow-up about the request we were just discussing
    item = _plural(_lc(next(iter(reqs.values()))[0]["product"]))
    sites = {_site_of(p[0]) for p in reqs.values()}
    lines = [_request_line(n, iid, p) for n, (iid, p) in enumerate(sorted(reqs.items(), key=lambda kv: min(x["placed_at"] for x in kv[1])), 1)]
    post(user, (f"We've ordered {item} for {len(sites)} different sites" if len(sites) > 1 else f"We've ordered {item} {len(reqs)} times")
         + ". Which one do you mean?\n\n" + "\n".join(lines) + "\n\nReply with the site, the number, or \"both\".")
    state().setdefault("pending_recall", {})[user] = {"text": text, "choices": sorted(reqs, key=lambda i: min(x["placed_at"] for x in reqs[i])), "n": len(_chat(user))}
    return []


def _recall(actor: dict[str, Any], text: str, u: dict[str, Any], t: datetime, iids: Optional[list[str]] = None) -> None:
    """'Do you remember the 800 chairs we ordered?': answer from our records, in natural language. When the same item was
    bought in several requests (e.g. chairs for two sites) and nothing in the message says which, ask instead of guessing."""
    user = actor["email"]
    mine = _orders_of(user)
    if iids is None and (iids := _which_requests(user, text, mine)) == []:
        return
    if iids:
        hits = [x for x in mine if x["inquiry_id"] in iids]
        return _recall_answer(actor, text, hits, t)
    nums = {int(x.replace(",", "")) for x in re.findall(r"(?<![\d.])\d[\d,]*(?![\d.])", parse.no_money(text))}
    o, cands = _match_order(user, text, u)
    ptype = parse.find_product(text)
    words = set(re.findall(r"[a-z]{4,}", text.lower()))

    def same_item(x):
        inq = state()["inquiries"].get(x["inquiry_id"]) or {}
        return (ptype and (inq.get("requirement") or {}).get("product_type") == ptype) or \
            any(w.rstrip("s") in x["product"].lower() for w in words)
    # "the 800 chairs" may have been split across vendors: take every order of that request
    whole = [x for x in mine if (state()["inquiries"].get(x["inquiry_id"]) or {}).get("requirement", {}).get("quantity") in nums and same_item(x)]
    hits = whole or ([o] if o else cands)
    if not hits:
        if not mine:
            post(user, "I don't have any order placed through KayaAI on record for you yet.", at=t)
            return
        post(user, "I don't find an order like that in our records. The ones I have:\n\n"
             + "\n".join(f"- **{x['id']}**: {x['quantity']:,} x {x['product']} from {x['vendor_name']} ({_site_of(x)})" for x in mine[:6])
             + "\n\nWhich one do you mean?", at=t)
        return
    # an order is remembered with its whole request: a split order brings every vendor's PO, never just one of them
    ids = {x["inquiry_id"] for x in hits}
    return _recall_answer(actor, text, [x for x in mine if x["inquiry_id"] in ids or x in hits], t)


def _recall_answer(actor: dict[str, Any], text: str, hits: list[dict[str, Any]], t: datetime) -> None:
    user = actor["email"]
    ids = {x["inquiry_id"] for x in hits}
    hits.sort(key=lambda x: (x["inquiry_id"], -x["quantity"]))
    _focus(user, [x["id"] for x in hits])
    heads = []
    for iid in sorted(ids):
        part = [x for x in hits if x["inquiry_id"] == iid]
        inq = state()["inquiries"].get(iid) or {}
        total = (inq.get("requirement") or {}).get("quantity") or sum(x["quantity"] for x in part)
        heads.append(f"Request {iid}: {total:,} x {part[0]['product']} in total, bought from {len(part)} vendor{'s' if len(part) != 1 else ''}: "
                     + ", ".join(f"{x['quantity']:,} from {x['vendor_name']}" for x in part)
                     + (f"; all vendors together: {inr(sum(x.get('total') or 0 for x in part))} paid including GST and freight" if len(part) > 1 else ""))
    records = "\n".join(heads) + "\n" + "\n".join(_order_record(x) for x in hits)
    hist = [{"role": m["role"], "text": m["text"]} for m in _chat(user)[-5:-1] if m["text"]]
    reply = brain.recall_answer(text, records, actor["name"].split()[0], ORG, hist)
    if not reply:  # the model is off or its answer didn't match our records: say it plainly from the records
        first = hits[0]
        inq = state()["inquiries"].get(first["inquiry_id"]) or {}
        total = (inq.get("requirement") or {}).get("quantity")
        parts = []
        for x in hits:
            when = (f"delivered {_date(x['delivered_at'])}" if x.get("delivered_at") else f"now {STAGE_LABEL.get(x.get('stage'), x.get('stage'))}")
            parts.append(f"**{x['quantity']:,}** from **{x['vendor_name']}** ({x['id']}, {inr(x['unit_price'])}/unit + GST), {when}"
                         + (f", {_timeliness(x)}" if x.get("delivered_at") else ""))
        reply = (f"Yes, I remember. " + (f"The {total:,} {_plural(_lc(first['product']))} ({first['inquiry_id']}) for **{_site_of(first)}** were ordered on "
                                         f"{_date(first['placed_at'])}" + (" and split between vendors: " if len(hits) > 1 else ": ") if total else "")
                 + "; ".join(parts) + ". Was there a problem with it, or anything you'd like me to do?")
    post(user, reply, card={"type": "delivery", "data": [view_order(x) for x in hits]}, at=t)


def _order_issue(actor: dict[str, Any], text: str, u: dict[str, Any], t: datetime) -> None:
    """A problem with goods already ordered (damage, short supply, wrong item...): work out the order, the units affected and
    what the user wants, draft the complaint (local model, numbers checked against our records), and send it only after the
    user approves it."""
    user = actor["email"]
    pend = state().setdefault("pending_issue", {}).pop(user, None)
    photos = ((pend or {}).get("photos") or []) + _take_photos(user)
    if pend and (o := state()["orders"].get(pend.get("order_id") or "")):
        cands = []
    else:
        o, cands = _match_order(user, text, u)
    if not o:
        mine = cands or _orders_of(user)[:5]
        if not mine:
            post(user, "I don't see any purchase orders placed through KayaAI for you, so there's nothing to raise a complaint on yet.", at=t)
            return
        state()["pending_issue"][user] = {"photos": photos, "text": text, "u": u, "choices": [x["id"] for x in mine]}
        post(user, "Which order is this about?\n\n" + "\n".join(f"- **{x['id']}**: {x['quantity']:,} x {x['product']} from {x['vendor_name']} ({_site_of(x)})"
                                                               for x in mine) + "\n\nReply with the PO number or the vendor's name.", at=t)
        state()["pending_issue"][user]["n"] = len(_chat(user))  # only the very next message can answer it
        return
    base_text = (pend or {}).get("text", "") + " " + text
    # the user's own word wins ("broken" is damage); the model's label fills in when no rule word is there
    issue = next((k for k, rx in _ISSUE_RULES if re.search(rx, base_text, re.I)), None) or u.get("issue") or (pend or {}).get("issue") or "other"
    remedy = u.get("remedy") or (pend or {}).get("remedy") or next((k for k, rx in _REMEDY_RULES if re.search(rx, base_text, re.I)), None)
    qty = u.get("affected_qty") or (pend or {}).get("qty")
    if qty and qty in _durations(text) and len(re.findall(rf"(?<![\d,]){qty}(?![\d,])", text)) == 1:
        qty = None  # the model read "I don't have 12 days" as 12 units
    if not qty:
        nums = [int(x.replace(",", "")) for x in re.findall(r"(?<![\d.\w-])\d[\d,]*(?![\d.])", DURATION.sub(" ", parse.no_money(text)))]
        nums = [n for n in nums if 0 < n < o["quantity"]]
        qty = nums[0] if len(nums) == 1 else None
    if not qty or qty > o["quantity"]:
        state()["pending_issue"][user] = {"photos": photos, "order_id": o["id"], "issue": issue, "remedy": remedy, "text": base_text}
        post(user, f"Noted: a problem with **{o['id']}** ({o['quantity']:,} x {o['product']} from {o['vendor_name']}). "
             f"**How many units** are {voice.ISSUE_WORDS.get(issue, 'affected')}?", at=t)
        state()["pending_issue"][user]["n"] = len(_chat(user))  # only the very next message can answer it
        return
    inq = state()["inquiries"][o["inquiry_id"]]
    th = inq["threads"][o["vendor_id"]]
    unit_total = round(o["unit_price"] * (1 + o["gst_pct"] / 100), 2)
    amount = round(qty * unit_total)
    _focus(user, [o["id"]])
    if not remedy:  # don't decide for them: ask what they want done, then act on it
        state()["pending_issue"][user] = {"photos": photos, "order_id": o["id"], "issue": issue, "qty": qty, "text": base_text, "ask": "remedy"}
        post(user, f"Sorry to hear that. So **{qty:,} of {o['quantity']:,}** {o['product']} on **{o['id']}** from **{o['vendor_name']}** "
             f"({_site_of(o)}) were {voice.ISSUE_WORDS.get(issue, 'not acceptable')}; they're worth {inr(amount)} incl. GST.\n\n"
             "What would you like me to do?\n"
             f"1. **Ask {o['vendor_name']} for a refund** of {inr(amount)}\n"
             f"2. **Ask for a replacement** of the {qty:,} units\n"
             "3. **Just raise a complaint**: tell them what happened and ask for an explanation; we decide on refund or replacement after they reply\n\n"
             "I'll draft the message for you to check; nothing is sent until you approve it.", at=t)
        state()["pending_issue"][user]["n"] = len(_chat(user))  # only the very next message can answer it
        return
    remedy = None if remedy == "complaint_only" else remedy
    complaint_only = remedy is None
    me, them = _people(inq, o["vendor_id"])
    facts = {"PO": o["id"], "item": o["product"], "quantity ordered": f"{o['quantity']:,}", "delivered on": _date(o["delivered_at"]) if o.get("delivered_at") else "not yet delivered",
             "problem": f"{qty:,} units {voice.ISSUE_WORDS.get(issue, 'not acceptable')}", "what we want": ("an explanation of what went wrong and how you will make it right; we will decide on refund or replacement after your reply"
                      if complaint_only else voice.REMEDY_WORDS.get(remedy, "a replacement or refund of") + f" {qty:,} units"),
             "value of those units incl. GST": inr(amount)}
    if qty < o["quantity"]:  # given, so the model can say "87 arrived on time" without working it out (worked-out numbers are rejected)
        facts[{"late": "units delivered on time", "short_supply": "units received"}.get(issue, "units without this problem")] = f"{o['quantity'] - qty:,}"
    if photos:  # never claim evidence we don't have
        facts["evidence"] = f"{len(photos)} photo{'s' if len(photos) != 1 else ''} attached"
    purpose = ("raise a complaint about a delivery and ask for an explanation and their proposal. Do NOT ask for a refund or replacement yet: "
               "say we will decide after their reply" if complaint_only else "raise a complaint about a delivery and ask for the remedy, asking them to confirm the timeline")
    draft = brain.draft_message(purpose, facts,
                                greet="Dear Sir/Madam" if them.name == "Sales Team" else f"Dear {them.first}", sign=f"{me.name}, {me.company}")
    drafted_by = "local AI model (qwen), numbers checked" if draft else "template"
    draft = draft or voice.buyer_complaint(me, them, voice.rng_for(o["id"], "complaint"), {"po_id": o["id"], "qty": o["quantity"], "item": o["product"],
                                                                                        "delivered": o.get("delivered_at"), "affected": qty, "issue": issue,
                                                                                        "remedy": remedy, "amount": amount, "photos": len(photos)})
    claim = {"id": f"CLM-{uuid4().hex[:6].upper()}", "order_id": o["id"], "issue": issue, "qty": qty,
             "remedy": "complaint_only" if complaint_only else remedy, "amount": amount,
             "unit_total": unit_total, "status": "draft", "created_at": _iso(t), "by": actor["name"]}
    card = {"kind": "complaint", "vendor_id": o["vendor_id"], "vendor_name": o["vendor_name"], "order_id": o["id"], "draft": draft, "attachments": photos,
            "drafted_by": drafted_by, "claim": claim, "facts": facts, "vendor_reported_damage": o.get("damaged") or 0}
    g = _open_gate(inq, "vendor_message", t, card)
    _timeline(inq, f"Complaint drafted on {o['id']}: {qty} units {issue}", t)
    rem = {"refund": "a **refund**", "replacement": "a **replacement**", "credit_note": "a **credit note**", "discount": "a **discount**"}.get(remedy)
    post(user, f"Understood: **{qty:,} of {o['quantity']:,}** {o['product']} on **{o['id']}** from **{o['vendor_name']}** were "
         f"{voice.ISSUE_WORDS.get(issue, 'not acceptable')}. "
         + ((f"You want {rem} of {inr(amount)} (incl. GST). " if remedy in ("refund", "credit_note") else
             f"You want {rem} of the {qty:,} units (worth {inr(amount)} incl. GST). ") if rem else
            f"You want to raise the complaint first and decide on refund or replacement after their reply ({inr(amount)} incl. GST at stake). ")
         + (f"Their delivery note already mentioned {o['damaged']} damaged units. " if o.get("damaged") else "")
         + (f"\n\nYour {len(photos)} photo{'s' if len(photos) != 1 else ''} will be attached as evidence." if photos else
            "" if issue in ("late", "overcharged") else  # nothing to photograph
            "\n\nYou can attach photos of the problem (📎 below); they'll go with the complaint as evidence.")
         + "\n\nHere's the complaint I'll send. Edit it if you like; **nothing goes out until you approve it**.",
         card={"type": "vendor_message", "data": card}, inquiry_id=inq["id"], gate_id=g["id"], at=t)


def _message_vendor(actor: dict[str, Any], text: str, u: dict[str, Any], t: datetime) -> None:
    """Tell or ask a vendor something on the user's behalf: draft it, show it, send after approval."""
    user = actor["email"]
    o, _ = _match_order(user, text, u)
    v = parse.find_vendor(text) or (parse.find_vendor(u["vendor"]) if u.get("vendor") else None)
    inq = th = None
    if o:
        inq = state()["inquiries"][o["inquiry_id"]]
        th = inq["threads"][o["vendor_id"]]
    elif v:
        inq = next((i for i in sorted(state()["inquiries"].values(), key=lambda x: x["created_at"], reverse=True)
                    if i["user"] == user and v["id"] in i["threads"]), None)
        th = inq["threads"][v["id"]] if inq else None
    if not th:
        post(user, "Which vendor should I write to? Name them (or the PO number); I can only write to vendors we're already talking to.", at=t)
        return
    me, them = _people(inq, th["vendor_id"])
    what = u.get("instruction") or text
    facts = {"what to tell or ask them": what, "about": f"PO {o['id']}, {o['quantity']:,} x {o['product']}" if o else f"{inq['title']} ({(inq.get('rfq') or {}).get('id', inq['id'])})"}
    draft = brain.draft_message("pass on the user's message to the supplier", facts,
                                greet="Dear Sir/Madam" if them.name == "Sales Team" else f"Dear {them.first}", sign=f"{me.name}, {me.company}")
    card = {"kind": "message", "vendor_id": th["vendor_id"], "vendor_name": th["vendor_name"], "order_id": o["id"] if o else None,
            "attachments": _take_photos(user),
            "draft": draft or what, "drafted_by": "local AI model (qwen), numbers checked" if draft else "your words", "facts": facts}
    g = _open_gate(inq, "vendor_message", t, card)
    post(user, f"Here's the message for **{th['vendor_name']}**. Edit it if you like; nothing goes out until you approve it.",
         card={"type": "vendor_message", "data": card}, inquiry_id=inq["id"], gate_id=g["id"], at=t)


def _send_vendor_message(actor: dict[str, Any], inq: dict[str, Any], g: dict[str, Any], text: str, t: datetime) -> None:
    c = g["data"]
    th = inq["threads"][c["vendor_id"]]
    o = state()["orders"].get(c.get("order_id") or "")
    if c["kind"] != "complaint":
        _buyer_message(actor, inq["id"], c["vendor_id"], text, c.get("attachments") or [])
        post(inq["user"], f"Sent to **{th['vendor_name']}**. Their reply will show in the conversation and I'll tell you here.", inquiry_id=inq["id"], at=t)
        return
    claim = dict(c["claim"], status="raised", raised_at=_iso(t), text=text)
    o.setdefault("claims", []).append(claim)
    photos = c.get("attachments") or []
    _say(th, "buyer", text, t, kind="complaint", data={"claim_id": claim["id"], "qty": claim["qty"], "amount": claim["amount"], "photos": len(photos)})
    th["messages"][-1].update(name=actor.get("name"), by_user=True)
    if photos:
        th["messages"][-1]["attachments"] = photos
        claim["photos"] = photos
    _timeline(inq, f"Complaint {claim['id']} sent to {th['vendor_name']}: {claim['qty']} units {claim['issue']}", t)
    _ask_vendor(inq, th, {"type": "complaint", "po_id": o["id"], "claim_id": claim["id"], "qty": claim["qty"], "issue": claim["issue"],
                          "remedy": None if claim["remedy"] == "complaint_only" else claim["remedy"], "unit_total": claim["unit_total"], "hidden": o.get("hidden"),
                          "photos": len(photos)}, t, order_id=o["id"])
    post(inq["user"], f"Complaint **{claim['id']}** sent to **{th['vendor_name']}**" + (f" with {len(photos)} photo{'s' if len(photos) != 1 else ''}" if photos else "")
         + ". I'll tell you their answer and follow up.", inquiry_id=inq["id"], at=t)


def _on_complaint_reply(o: dict[str, Any], inq: dict[str, Any], data: dict[str, Any], at: datetime) -> None:
    claim = next((c for c in reversed(o.get("claims", [])) if c["status"] in ("raised", "evidence_sent")), None)
    if not claim:
        return
    d = data["decision"]
    claim.update(status=d, answered_at=_iso(at), agreed_qty=data["qty"], agreed_amount=data["amount"], days=data["days"],
                 agreed_remedy=data.get("remedy") if d == "accepted" and claim["remedy"] in ("refund", "credit_note", "discount") else "replacement" if d in ("accepted", "counter_replacement") else None)
    # the outcome becomes part of the vendor's record, so it moves their rating
    for h in state()["history_overlay"].get(o["vendor_id"], []):
        if h["order_ref"] == o["id"]:
            h["issue"] = f"{claim['qty']} units {claim['issue'].replace('_', ' ')} reported; " + {
                "accepted": "vendor accepted the claim", "counter_replacement": "vendor offered a replacement", "partial": f"vendor accepted {data['qty']} units",
                "evidence_needed": "vendor asked for evidence", "disputed": "vendor disputed the claim"}[d]
            if d == "disputed":
                h["dispute"] = True
    nxt = {"accepted": f"They accepted: {data['qty']:,} units, " + (f"{inr(data['amount'])} back within {data['days']} days." if claim["remedy"] in ("refund", "credit_note", "discount")
                                                                    else f"replacement within {data['days']} days."),
           "counter_replacement": f"They offered to **replace** the {data['qty']:,} units within {data['days']} days instead of refunding. Tell me if that's OK, or insist on the refund (e.g. \"tell them we want the refund\").",
           "partial": f"They accepted only **{data['qty']:,} of {claim['qty']:,}** units ({inr(data['amount'])}). You can send photos/GRN remarks for the rest.",
           "evidence_needed": "They asked for **photos and the GRN remarks**. Attach the photos with 📎 below (or in their conversation in Chats) and add the GRN note "
                               "(e.g. \"GRN notes 3 broken\"); I'll send them together.",
           "disputed": "They **disputed** the claim. If you have photos or GRN remarks, tell me and I'll send them; this counts against their rating."}[d]
    post(o["user"], f"**{o['vendor_name']}** replied on complaint **{claim['id']}** ({o['id']}). {nxt}", inquiry_id=inq["id"], at=at, proactive=True)


CLAIM_FOLLOWUP = re.compile(r"\b(photo\w*|pictures?|images?|grn|evidence|proof|video|insist|want (?:the |a )?refund|refund only|"
                            r"replacement (?:is )?(?:ok|fine)|ok(?:ay)? (?:to |with )?replace|accept (?:the )?replacement|go with (?:the )?replacement)\b", re.I)


DURATION = re.compile(r"(\d[\d,]*)\s*(?:more\s+|extra\s+|working\s+)?(?:days?|weeks?|wks?|months?|hours?|hrs?)\b", re.I)


def _durations(text: str) -> set[int]:
    """Numbers that are lengths of time ("I don't have 12 days"): never a count of units."""
    return {int(m.group(1).replace(",", "")) for m in DURATION.finditer(text)}


def _wanted_remedy(text: str) -> Optional[str]:
    return next((k for k, rx in _REMEDY_RULES if re.search(rx, text, re.I)), None)


def _remedy_change(user: str, text: str, u: dict[str, Any]) -> Optional[tuple[dict[str, Any], dict[str, Any]]]:
    """"Ask them for a refund, I can't wait 12 days for the replacement": the user changes what they want on a complaint
    that's already with the vendor. No new problem is described (no damage/defect/short words), only a remedy, so it
    belongs to the existing claim, not a new one."""
    if not _wanted_remedy(text) or NEW_REQUEST.search(text):
        return None
    live = [(o, c) for o in _orders_of(user) for c in o.get("claims", [])
            if c["status"] not in ("draft", "rejected", "superseded") and not c.get("closed_by_user")]
    if not live:
        return None
    named = [(o, c) for o, c in live if o["id"].lower() in text.lower() or c["id"].lower() in text.lower()
             or _norm(o["vendor_name"]).split()[0] in _norm(text).split()]
    focus = set(_focus_ids(user, recent=8))
    pool = named or [(o, c) for o, c in live if o["id"] in focus] or live
    o, c = max(pool, key=lambda oc: oc[1].get("answered_at") or oc[1].get("created_at") or "")
    # A problem word is a NEW problem only if it's a different problem or comes with a new count of units:
    # "send this photo as proof of the defect" still refers to the defect already claimed.
    issues = {k for k, rx in _ISSUE_RULES if k != "late" and re.search(rx, text, re.I)}
    counts = [int(x) for x in re.findall(r"(?<![\d.,])\d[\d,]*(?![\d.])", DURATION.sub(" ", parse.no_money(text)).replace(",", ""))]
    if issues and (issues - {c["issue"]} or any(n != c["qty"] for n in counts)):
        return None
    return o, c


def _open_claim(user: str) -> Optional[tuple[dict[str, Any], dict[str, Any]]]:
    for o in _orders_of(user):
        for c in reversed(o.get("claims", [])):
            if c["status"] in ("evidence_needed", "partial", "disputed", "counter_replacement"):
                return o, c
    return None


def _claim_followup(actor: dict[str, Any], oc: tuple[dict[str, Any], dict[str, Any]], text: str, t: datetime,
                    photos: Optional[list] = None) -> None:
    """Next step on a complaint the vendor answered: send the evidence they asked for, insist on the refund, or accept their replacement."""
    o, claim = oc
    photos = photos if photos is not None else _take_photos(o["user"])
    inq = state()["inquiries"][o["inquiry_id"]]
    th = inq["threads"][o["vendor_id"]]
    me, them = _people(inq, o["vendor_id"])
    r = voice.rng_for(o["id"], claim["id"], len(th["messages"]))
    if claim["status"] == "counter_replacement" and re.search(r"replacement (?:is )?(?:ok|fine)|ok(?:ay)? (?:to |with )?replace|accept (?:the )?replacement|go with", text, re.I):
        claim.update(status="accepted", remedy="replacement", answered_at=_iso(t), closed_by_user=True)
        msg = voice._wrap(f"Replacement of the {claim['agreed_qty']:,} units on PO {o['id']} is fine with us. Please share the dispatch date.", me, them, r)
        _say(th, "buyer", msg, t, kind="message")
        th["messages"][-1].update(name=actor.get("name"), by_user=True)
        post(o["user"], f"Told **{o['vendor_name']}** the replacement is fine. Complaint **{claim['id']}** is settled: {claim['agreed_qty']:,} units to be replaced.",
             inquiry_id=inq["id"], at=t)
        return
    if claim["status"] in ("counter_replacement", "accepted", "raised"):  # a photo can come with "ask for a refund instead"
        wanted = _wanted_remedy(text)
        current = claim.get("remedy")
        if claim["status"] == "accepted":  # what they agreed to; a plain complaint is settled by replacement unless money was asked for
            current = claim.get("agreed_remedy") or (current if current in ("refund", "credit_note", "discount") else "replacement")
        if claim["status"] == "counter_replacement":
            current = "replacement"  # what they offered
        if wanted and wanted != current:
            return _switch_remedy(actor, o, claim, wanted, current, text, t, photos)
        if wanted and claim["status"] == "accepted" and not photos:
            post(o["user"], f"**{o['vendor_name']}** already agreed to a {wanted.replace('_', ' ')} on complaint **{claim['id']}** "
                 f"({claim.get('agreed_qty') or claim['qty']:,} units). Nothing more to ask for; I'll keep an eye on it.", inquiry_id=inq["id"], at=t)
            return
    if not photos and re.search(r"\b(photo|picture|image|pic)s?\b", text, re.I) and not re.search(r"\bgrn\b|\bnote", text, re.I):
        # "I do have photos": the photos themselves have to go, not the sentence
        state().setdefault("user_photos", {})  # nothing taken; the next photos they attach go as this evidence
        post(o["user"], f"Please attach the photos with 📎 below (or in **{o['vendor_name']}**'s conversation in Chats). "
             f"I'll send them to {o['vendor_name']} as evidence on complaint **{claim['id']}**; you can add the GRN note in the same message.",
             inquiry_id=inq["id"], at=t)
        return
    evidence = bool(photos) or bool(re.search(r"photo|picture|image|grn|evidence|proof|video", text, re.I))
    said = re.sub(r"\s+", " ", text).strip()
    shown = f"{len(photos)} photo{'s' if len(photos) != 1 else ''} attached" if photos else ""
    note = said if re.search(r"\bgrn\b|\bnote|\bremark", said, re.I) else ""  # pass on a GRN note, never our chat instructions
    body = ((f"As requested on PO {o['id']} (claim {claim['id']}, {claim['qty']:,} units): " if claim["status"] == "evidence_needed" else
             f"On PO {o['id']} (claim {claim['id']}, {claim['qty']:,} units {voice.ISSUE_WORDS.get(claim['issue'], 'affected')}): ")
            + (f"{shown} as evidence. " if photos else "")
            + (f"Our site team's note: \"{note[:300]}\". " if note else "") if evidence else
            f"On PO {o['id']}: we would like the refund for the {claim['qty']:,} units as raised, not a replacement. ") + "Please confirm the settlement."
    msg = voice._wrap(body, me, them, r)
    _say(th, "buyer", msg, t, kind="complaint", data={"claim_id": claim["id"], "evidence": evidence, "photos": len(photos)})
    th["messages"][-1].update(name=actor.get("name"), by_user=True)
    if photos:
        th["messages"][-1]["attachments"] = photos
        claim["photos"] = claim.get("photos", []) + photos
    claim.update(status="evidence_sent" if evidence else "raised", round=claim.get("round", 0) + 1)
    if not evidence:
        claim["remedy"] = "refund"
    _ask_vendor(inq, th, {"type": "complaint_evidence" if evidence else "complaint", "po_id": o["id"], "claim_id": claim["id"], "qty": claim["qty"],
                          "issue": claim["issue"], "remedy": claim["remedy"], "unit_total": claim["unit_total"], "hidden": o.get("hidden"),
                          "round": claim["round"], "photos": len(photos)}, t, order_id=o["id"])
    post(o["user"], f"Sent to **{o['vendor_name']}** on complaint **{claim['id']}**"
         + (f" with your {shown}." if photos else " with your evidence." if evidence else ", insisting on the refund.")
         + " I'll tell you their answer.", inquiry_id=inq["id"], at=t)


REMEDY_WORDS = {"refund": "a refund", "replacement": "a replacement", "credit_note": "a credit note", "discount": "a discount", "complaint_only": "an explanation"}


def _switch_remedy(actor: dict[str, Any], o: dict[str, Any], claim: dict[str, Any], wanted: str, current: Optional[str], text: str, t: datetime,
                   photos: Optional[list] = None) -> None:
    """Ask the vendor to settle the same claim differently (e.g. refund instead of the replacement they agreed to)."""
    inq = state()["inquiries"][o["inquiry_id"]]
    th = inq["threads"][o["vendor_id"]]
    me, them = _people(inq, o["vendor_id"])
    qty = claim.get("agreed_qty") or claim["qty"]
    amount = round(qty * claim["unit_total"])
    days = sorted(_durations(text))
    why = (f" We can't wait {days[0]} days for a replacement." if days and current == "replacement" else
           " A replacement doesn't work for us any more." if current == "replacement" else "")
    ask = f"{REMEDY_WORDS[wanted]} for the {qty:,} units" + (f" ({inr(amount)} incl. GST)" if wanted in ("refund", "credit_note") else "")
    instead = f" instead of {REMEDY_WORDS.get(current, 'what was agreed')}" if current and current != "complaint_only" else ""
    photos = photos or []
    shown = f"{len(photos)} photo{'s' if len(photos) != 1 else ''} of the {voice.ISSUE_WORDS.get(claim['issue'], 'affected')} units" if photos else ""
    body = (f"On PO {o['id']}, claim {claim['id']}: we would like {ask}{instead}.{why}"
            + (f" {shown[0].upper() + shown[1:]} {'are' if len(photos) != 1 else 'is'} attached as evidence." if photos else "")
            + " Please confirm the settlement and the timeline.")
    msg = voice._wrap(body, me, them, voice.rng_for(o["id"], claim["id"], len(th["messages"])))
    _say(th, "buyer", msg, t, kind="complaint", data={"claim_id": claim["id"], "remedy": wanted, "photos": len(photos)})
    th["messages"][-1].update(name=actor.get("name"), by_user=True)
    if photos:
        th["messages"][-1]["attachments"] = photos
        claim["photos"] = claim.get("photos", []) + photos
    claim.setdefault("history", []).append({"at": _iso(t), "status": claim["status"], "remedy": current, "agreed_qty": claim.get("agreed_qty")})
    claim.update(status="raised", remedy=wanted, qty=qty, amount=amount, round=claim.get("round", 0) + 1)
    _timeline(inq, f"Complaint {claim['id']}: asked {th['vendor_name']} for {REMEDY_WORDS[wanted]} instead of {REMEDY_WORDS.get(current or '', 'the earlier remedy')}", t)
    _ask_vendor(inq, th, {"type": "complaint", "po_id": o["id"], "claim_id": claim["id"], "qty": qty, "issue": claim["issue"], "remedy": wanted,
                          "unit_total": claim["unit_total"], "hidden": o.get("hidden"), "round": claim["round"], "photos": len(claim.get("photos") or [])},
                t, order_id=o["id"])
    _focus(o["user"], [o["id"]])
    post(o["user"], f"Asked **{o['vendor_name']}** for {ask}{instead} on complaint **{claim['id']}** ({o['id']})"
         + (f", saying you can't wait {days[0]} days" if why.startswith(" We can't") else "")
         + (f", with your {len(photos)} photo{'s' if len(photos) != 1 else ''} attached as evidence" if photos else "") + ".\n\n"
         f"> {body}\n\nI'll tell you their answer.", inquiry_id=inq["id"], at=t)


def _cancel(inq: dict[str, Any], t: datetime) -> None:
    """The user dropped a request. Vendors who already have the RFQ are told it's withdrawn; placed POs can't be undone here."""
    if inq["status"] in ("ordered", "completed"):
        pos = ", ".join(inq["order_ids"])
        post(inq["user"], f"Purchase orders for **{inq['title']}** are already placed ({pos}). A PO is a commitment, so I can't cancel it from here: "
             "it needs the vendor's agreement. Tell your procurement manager, or contact the vendor directly.", inquiry_id=inq["id"], at=t)
        return
    if inq.get("gate") and inq["gates"][inq["gate"]]["status"] == "pending":
        inq["gates"][inq["gate"]]["status"] = "superseded"
    told = []
    for th in inq["threads"].values():
        if th["status"] in ("rfq_sent", "quoted", "negotiating", "final"):
            _say(th, "buyer", f"Update on {inq['rfq']['id']}: we've cancelled this requirement, so please don't proceed. Thank you for your time.", t)
            th["status"] = "not_selected"
            th["awaiting"] = None
            told.append(th["vendor_name"])
    state()["events"] = [e for e in state()["events"] if e.get("inquiry_id") != inq["id"]]
    inq["status"] = "cancelled"
    _timeline(inq, "Cancelled by the user", t)
    post(inq["user"], f"OK, I've cancelled **{inq.get('title') or 'that request'}** ({inq['id']}). "
         + (f"I've told the {len(told)} vendor{'s' if len(told) != 1 else ''} who had the RFQ that it's withdrawn." if told
            else "Nothing had been sent to vendors, so no one else is affected.")
         + " Tell me whenever you need something else.", inquiry_id=inq["id"], at=t)


def _change_item(inq: dict[str, Any], item: str, text: str, t: datetime) -> None:
    """"Not office chairs, plastic ones": same request (quantity, site, date kept), different item."""
    d = inq["draft"]
    gen = parse.generic_match(item)
    if gen:
        ptype, err, clarify = None, None, None
    else:
        ptype, err, clarify = _resolve_item(text, item, t)
    if err:
        post(inq["user"], err, inquiry_id=inq["id"], at=t)
        return
    for k in ("product_type", "clarify", "chosen_type", "specs_skipped"):
        d.pop(k, None)
    d["specs"] = {}
    if inq.get("gate") and inq["gates"][inq["gate"]]["status"] == "pending":
        inq["gates"][inq["gate"]]["status"] = "superseded"
    inq.update(status="collecting", candidates=[], rfq=None)
    if gen:
        pt = db.product_types()[gen[0]]
        opts = brain.item_options(gen[1]) if brain.available() else []
        if not any(_norm(pt["label"]) in _norm(o["name"]) for o in opts):
            opts = [{"name": pt["label"], "spec": "the type we've sourced before", "use": ""}] + opts
        d["clarify"] = {"words": gen[1], "name": gen[1], "options": opts[:5], "domain": pt.get("domain", "other")}
    elif clarify:
        d["clarify"] = clarify
    else:
        d["product_type"] = ptype
    d["raw"].append(text)
    _timeline(inq, f"Item changed to: {item}", t)
    _continue_intake(inq, t)


def _saved_suppliers(words: str, city: Optional[str] = None, shop: Optional[str] = None) -> list[dict[str, Any]]:
    """Suppliers saved from earlier online searches that fit this item: same trade (shop type) or an item with the same name."""
    head = re.sub(r"s$", "", words.lower().split()[-1]) if words.strip() else ""
    out = []
    for v in online.load():
        labels = [(db.product_types().get(p["type"]) or {}) for p in v["products"]]
        if any((shop and t.get("osm_shop") == shop) or (head and head in t.get("label", "").lower()) for t in labels):
            if not city or v["city"] == city:
                out.append(v)
    return out


CORRECTION = re.compile(r"\b(not|no|instead|actually|correction|i said|i meant|i mean|sorry|wrong)\b|n't\b", re.I)


def _saved_note(c: dict[str, Any], d: dict[str, Any]) -> str:
    shop = next((t.get("osm_shop") for t in db.product_types().values() if t.get("learned") and
                 re.sub(r"s$", "", c["words"].lower().split()[-1]) in t["label"].lower()), None) if c.get("words") else None
    here = _saved_suppliers(c.get("words", ""), d.get("city"), shop)
    anywhere = here or _saved_suppliers(c.get("words", ""), None, shop)
    if here and d.get("city"):
        names = ", ".join(v["name"] for v in here[:3])
        where = d["city"] if d.get("city") else ", ".join(sorted({v["city"] for v in here}))
        return (f"\n\n*We already have **{len(here)} suppliers in {where}** saved from earlier online searches "
                f"({names}{'…' if len(here) > 3 else ''}). I'll check them first; whether they stock the exact type is confirmed when they quote. "
                "I can also search online for more.*")
    if anywhere:
        cities = sorted({v["city"] for v in anywhere})
        return (f"\n\n*We have {len(anywhere)} saved suppliers for this from earlier searches, in {', '.join(cities)}. "
                + ("If the site is near there I'll check them first; otherwise " if not d.get("city") else "If you need it elsewhere, ")
                + "I'll offer to search online near the site once the details are clear.*")
    return "\n\n*Our own vendor database has electrical suppliers only, so for this I'll offer to search online once the details are clear.*"


def _ask_type(actor: dict[str, Any], req: dict[str, Any], text: str, t: datetime, gen: tuple[str, str],
              open_draft: Optional[dict[str, Any]]) -> None:
    """A broad word ("chairs") that only partly names something we've sourced before: list the kinds and let the user choose."""
    key, word = gen
    pt = db.product_types()[key]
    opts = brain.item_options(word) if brain.available() else []
    if not any(_norm(pt["label"]) in _norm(o["name"]) for o in opts):
        opts = [{"name": pt["label"], "spec": "the type we've sourced before", "use": ""}] + opts
    clarify = {"words": word, "name": word, "options": opts[:5], "domain": pt.get("domain", "other")}
    req = {k: v for k, v in req.items() if k not in ("product_type", "specs")}
    if open_draft and open_draft["status"] == "collecting" and not open_draft["draft"].get("product_type"):
        _merge(open_draft, req)
        _site_from_text(open_draft, text)
        open_draft["draft"]["clarify"] = clarify
        open_draft["draft"]["raw"].append(text)
        return _continue_intake(open_draft, t)
    _new_inquiry(actor, req, text, t, clarify=clarify)


def _site_from_text(inq: dict[str, Any], text: str) -> None:
    """While we're unsure which site, any message that points at one ("at the data centre site") settles it."""
    d = inq["draft"]
    if d.get("site_blocked"):
        return  # this message named a closed site: its words must not pick a different one ("office" ≠ BKC office)
    if d.get("site_options") and not d.get("site"):
        if pid := projects.pick(parse.strip_item(text), d["site_options"], strong=True):
            p = projects.get(pid)
            d.update(site=pid, city=p["city"])
            d.pop("site_options", None)


def _title(d: dict[str, Any]) -> str:
    pt = db.product_types()[d["product_type"]] if d.get("product_type") else None
    return f"{d.get('quantity', '?'):,} × {pt['label'] if pt else 'item'}" if d.get("quantity") else (pt["label"] if pt else "New request")


def _continue_intake(inq: dict[str, Any], t: datetime) -> None:
    d = inq["draft"]
    inq["title"] = _title(d)
    user = inq["user"]
    if d.get("clarify") and d.get("product_type"):
        d.pop("clarify")  # the type is known now: asking "which type?" again would forget what the user chose
        inq["title"] = _title(d)
    if c := d.get("clarify"):
        inq["status"] = "collecting"
        word = c["words"]
        counted = f"{d['quantity']:,} {d['unit'] + ' of ' if d.get('unit') else ''}{word}" if d.get("quantity") else word
        inq["title"] = (f"{d['quantity']:,} × " if d.get("quantity") else "") + word
        where = f"to {projects.get(d['site'])['name']}" if d.get("site") else f"to {d['city']}" if d.get("city") else ""
        got = " ".join(x for x in (counted, where,
                                   (f"by {_date(d['deadline'])}" if d.get("deadline") else "")) if x)
        eg = "" if c.get("domain") == "electrical" else "e.g. "  # for furniture etc. the specs are only examples; we'll ask
        lines = [f"{i}. **{o['name']}**: {'' if o['spec'].startswith('the type we') else eg}{o['spec']}" + (f" ({o['use']})" if o.get("use") else "")
                 + (f" · approx. {o['price']} each" if o.get("price") else "") for i, o in enumerate(c["options"], 1)]
        post(user, f"Got it: {got}. **Which type of {word.rstrip('s') if word.endswith('s') and not word.endswith('ss') else word} do you need?** "
             f"They differ a lot in fitting and price, so I'd rather ask than assume. Common options:\n\n" + "\n".join(lines)
             + "\n\nReply with a number, or describe exactly what you need (type, rating, size, fitting)."
             + ("" if c.get("domain") == "electrical" else _saved_note(c, d)),
             inquiry_id=inq["id"], at=t)
        return
    asks = []
    if not d.get("product_type"):
        asks.append("**what product** you need (I can source: " + ", ".join(_lc(p["label"]) for p in db.product_types().values()) + ")")
    if not d.get("quantity"):
        asks.append("**how many** you need")
    if d.get("product_type") and not d["specs"] and not d.get("specs_skipped"):
        pt = db.product_types()[d["product_type"]]
        keys = list(pt["rules"]) or pt.get("spec_hints", [])
        if keys:
            asks.append("the **key specs** (" + ", ".join(k.replace("_", " ") for k in keys) + "), or say \"any\"")
    if not d.get("deadline"):
        asks.append("**by when** you need it on site (for example \"in 6 weeks\" or \"by 15 Jan\")")
    elif _dt(d["deadline"]) < t + timedelta(days=2):
        asks.append("a **deadline at least 2 days away** (the one given has passed or is too close)")
        d.pop("deadline")
    if not d.get("city") and not d.get("site_options"):
        here = projects.active()
        asks.append("**where** to deliver: one of our project sites (" + ", ".join(f"{p['short']}, {p['city']}" for p in here[:6])
                    + ") or a city")
    site_q = ""
    if (b := d.pop("site_blocked", None)) and (bp := projects.get(b)):
        site_q += (f"\n\n**{bp['name']}** is marked **{bp['status']}**, so deliveries can't go there. Pick one of the active sites below, "
                   f"or reopen the project on its page (Projects → {bp['short']}) if work has restarted.")
    if d.get("site_options") and not d.get("site"):
        opts = [projects.get(x) for x in d["site_options"]]
        local = d.get("city") and all(o and o["city"] == d["city"] for o in opts)
        where = f"in {d['city']}" if local else "running or planned"
        site_q += (f"\n\nWe have **{len(opts)} projects {where}**. Which site should it be delivered to?\n\n"
                  + "\n".join(f"{i}. {projects.label(p)}" for i, p in enumerate(opts, 1))
                  + "\n\nReply with a number or the project name" + (f", or say **other address** to deliver elsewhere in {d['city']}." if d.get("city") else "."))
    if asks or site_q:
        inq["status"] = "collecting"
        got = _summary(d)
        post(user, (f"Got it: {got}." if got else "") + (("\n\nTo find the right vendors I need " + _join(asks) + ".") if asks else "") + site_q,
             inquiry_id=inq["id"], at=t)
        return
    _screen(inq, t)


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _summary(d: dict[str, Any]) -> str:
    bits = []
    if d.get("quantity"):
        unit = d.get("unit") or (db.product_types()[d["product_type"]]["unit"] if d.get("product_type") else "units")
        bits.append(f"{d['quantity']:,} {unit}")
    if d.get("product_type"):
        bits.append(_lc(db.product_types()[d["product_type"]]["label"]))
    if d.get("specs"):
        bits.append(f"({db.spec_text(d['specs'])})")
    if prefs := preferences(d.get("raw", [])):
        bits.append(f"(preferably {', '.join(prefs)})")
    if d.get("site"):
        p = projects.get(d["site"])
        bits.append(f"to {p['name']} ({p['city']} {p['pincode']})")
    elif d.get("city"):
        bits.append(f"to {d['city']}")
    if d.get("deadline"):
        bits.append(f"by {_date(d['deadline'])}")
    return " ".join(bits)


# ═════════════════════════════ screening & RFQ ═════════════════════════════

def _requirement(inq: dict[str, Any]) -> dict[str, Any]:
    d = inq["draft"]
    city = db.cities()[d["city"]]
    pt = db.product_types()[d["product_type"]]
    prefs = preferences(d.get("raw", []))
    base = db.spec_text(d["specs"]) if d["specs"] else ("Any rating" if pt.get("domain", "electrical") == "electrical" else "Any type")
    return {"product_type": d["product_type"], "label": pt["label"], "unit": d.get("unit") or pt["unit"], "quantity": int(d["quantity"]),
            "specs": d["specs"], "preferences": prefs, "spec_text": base + (f"; preferably {', '.join(prefs)}" if prefs else ""),
            "required_by": d["deadline"],
            "destination": projects.destination(projects.get(d["site"])) if d.get("site") else
                           {"city": d["city"], "lat": city["lat"], "lon": city["lon"], "state": city["state"], "address": None,
                            "project_id": None, "project_name": None},
            "budget": d.get("budget"), "assumptions": d["assumptions"]}


TRUST_KEYS = ("score", "level", "trusted", "avg_rating", "review_rating", "review_count", "on_time_rate", "orders_with_us",
              "vendor_rating", "rating_basis", "coverage")


def factor_summary(tr: dict[str, Any]) -> list[dict[str, Any]]:
    return [{k: f[k] for k in ("key", "label", "score", "known", "source", "weight")} | {"evidence": f["evidence"][:2]}
            for f in tr["factors"] if f["applicable"]]


def _none_in_time(inq: dict[str, Any], rows: list[dict[str, Any]], req: dict[str, Any], t: datetime) -> None:
    """Vendors exist but none can get it to site by the date: say so, with the earliest date that works. Nothing to approve yet."""
    inq["status"] = "no_match"
    inq["candidates"] = sorted(rows, key=lambda r: r["lead_days"])
    inq["rfq"] = None
    live = [r for r in rows if not (r["excluded_reason"] or "").startswith("Blacklisted")]
    fast = min(live, key=lambda r: r["lead_days"]) if live else None
    by = _date(req["required_by"])
    if fast:
        earliest = (t + timedelta(days=fast["lead_days"] + 1)).date()
        txt = (f"**None of the {len(rows)} vendors selling {_lc(req['label'])} can get it to "
               f"{req['destination'].get('project_name') or req['destination']['city']} by {by}.** The fastest is **{fast['vendor_name']}** "
               f"({fast['city']}): about {fast['dispatch_days']} days to dispatch plus {fast['transit_days']} in transit, so the earliest "
               f"realistic delivery is around **{earliest.strftime('%d %b %Y')}** (stock is only known once vendors reply, so it may be later).\n\n"
               f"Tell me a later deadline, for example \"deadline {(earliest + timedelta(days=5)).strftime('%d %b')}\", and I'll redo the shortlist. "
               "If you meant the date for **quotations**, say \"quotes by …\" instead.")
    else:
        txt = f"Every vendor selling {_lc(req['label'])} is blacklisted, so I can't send an RFQ."
    if online.sources() and not inq.get("online"):
        txt += " I can also **search online** for suppliers nearer the site."
    post(inq["user"], txt, card={"type": "shortlist", "data": {"requirement": req, "rfq": None, "candidates": inq["candidates"]}},
         inquiry_id=inq["id"], at=t)
    _timeline(inq, f"No vendor can deliver by {by}", t)


def _size(v: dict[str, Any]) -> str:
    """Public size of a firm: from its headcount, or for a shop found online, from how many people have rated it."""
    if v.get("online"):
        n = (v.get("public_stats") or {}).get("rating_count") or 0
        return "large" if n >= 500 else "medium" if n >= 50 else "small"
    e = v.get("employees") or 0
    return "large" if e >= 100 else "medium" if e >= 25 else "small"


def _screen(inq: dict[str, Any], t: datetime) -> None:
    req = _requirement(inq)
    inq["requirement"] = req
    inq["project_id"] = req["destination"].get("project_id")
    qty = req["quantity"]
    days_left = (_dt(req["required_by"]) - t).total_seconds() / 86400
    rows = []
    for v in db.vendors_private():
        p = db.best_variant(v, req["product_type"], req["specs"])
        if not p:
            continue
        pub = vendor_public(v["id"])
        tr = trust_report(pub, t.date())
        km = db.road_km(v, req["destination"])
        fr = db.freight(qty * p["unit_weight_kg"], km)
        reasons = []
        on = v.get("online")
        if v.get("blacklisted"):
            reasons.append("Blacklisted by our organisation")
        elif not tr["trusted"] and not on:  # found-online vendors are unverified by definition: shown, flagged, not excluded
            reasons.append(f"Low trust score ({tr['score']}/100): " + "; ".join(tr["concerns"][:2]))
        if fr["transit_days"] + p["dispatch_days"] > days_left:
            reasons.append(f"Can't reach {req['destination']['city']} in time ({fr['transit_days']} days in transit)")
        rows.append({
            "vendor_id": v["id"], "vendor_name": v["name"], "type": v["type"], "city": v["city"], "state": v["state"],
            "sku": p["sku"], "product": p["name"], "specs": p["specs"], "list_price": p["list_price"],
            "dispatch_days": p["dispatch_days"], "lead_days": fr["transit_days"] + p["dispatch_days"], "size": _size(v),
            "moq": p["moq"], "distance_km": fr["km"], "transit_days": fr["transit_days"], "freight_estimate": fr["cost"],
            "landed_estimate": round(p["list_price"] * qty + fr["cost"]), "landed_per_unit": round(p["list_price"] + fr["cost"] / qty, 2),
            "trust": {k: tr[k] for k in TRUST_KEYS},
            "trust_note": (tr["reasons"] + tr["concerns"])[:3], "excluded_reason": "; ".join(reasons) or None,
            "selectable": not v.get("blacklisted") and fr["transit_days"] + p["dispatch_days"] <= days_left,
            "online": ({"found_via": on["found_via"], "source_url": on.get("source_url"), "website": v["contact"].get("website"),
                        "phone": v["contact"].get("phone"), "price_real": p.get("price_source") not in (None, "simulated"),
                        "sells_item": None if p.get("inferred") else on.get("sells_item"), "unconfirmed_from": p.get("inferred_from"), "review_count": len(v["reviews"]),
                        "review_rating": tr.get("review_rating"), "public_rating": v.get("public_rating"),
                        "referred_by": [x["name"] for x in on.get("referred_by", [])], "references": len(v.get("references") or [])} if on else None),
        })
    if ASK_SOURCING and not inq.get("sourcing") and _offer_sourcing(inq, rows, t):
        return
    if not rows:
        inq["status"] = "no_match"
        inq["candidates"] = []
        variants = sorted({db.spec_text(p["specs"]) for v in db.vendors_private() for p in v["products"] if p["type"] == req["product_type"] and p["specs"]})
        chose = (inq.get("sourcing") or {}).get("at")
        if online.sources() and not inq.get("online") and not chose:
            return _offer_online(inq, t, "none", variants)
        searched = inq.get("online")
        post(inq["user"], f"No vendor in the database sells **{_lc(req['label'])}**" + (f" rated **{req['spec_text']}**" if req["specs"] else "") + "."
             + (f" I also searched online ({'; '.join(searched['searched'])}) and found no supplier I could use." if searched else
                " You chose not to search online; say **search online** or **ask our vendors** if you change your mind." if chose and online.sources() else
                " Online search is switched off, so I won't guess.")
             + ("\n\nRatings available in the database: " + "; ".join(variants[:10]) + "." if variants else ""),
             inquiry_id=inq["id"], at=t)
        return
    if not any(r["selectable"] for r in rows):
        return _none_in_time(inq, rows, req, t)
    ok = [r for r in rows if not r["excluded_reason"]]
    best_unit = min((r["landed_per_unit"] for r in ok), default=1)
    for r in rows:
        # stock isn't known before we ask; size and type (public) say how likely they can cover the quantity
        coverage = {"large": 1.0, "medium": 0.7, "small": 0.45}[r["size"]] + (0.25 if r["type"] == "manufacturer" else 0)
        r["fit_score"] = round(100 * (0.45 * best_unit / r["landed_per_unit"] + 0.35 * r["trust"]["score"] / 100 + 0.2 * min(1, coverage)), 1)
        if r.get("online"):  # found online: does their own site show the item?
            r["fit_score"] += {True: 8, None: -8, False: -30}[r["online"]["sells_item"]]
    ok.sort(key=lambda r: r["fit_score"], reverse=True)
    rec = ok[:8]
    # Large orders: also invite manufacturers and big firms, since stock is only known once vendors answer the RFQ.
    big_order = qty * (rows[0]["list_price"] if rows else 0) > 2_500_000 or qty >= 5000
    if big_order:
        extra = sorted(ok[8:], key=lambda r: (r["type"] == "manufacturer", r["size"] == "large", r["fit_score"]), reverse=True)
        for r in extra:
            if len(rec) >= 14 or not (r["type"] == "manufacturer" or r["size"] == "large"):
                break
            rec.append(r)
    rec_ids = {r["vendor_id"] for r in rec}
    for r in rows:
        r["recommended"] = r["vendor_id"] in rec_ids
    rows.sort(key=lambda r: (not r["recommended"], bool(r["excluded_reason"]), -r["fit_score"]))
    inq["candidates"] = rows

    n = _seq("rfq")
    due = min(t + timedelta(days=RFQ_RESPONSE_DAYS), _dt(req["required_by"]) - timedelta(days=1))
    if inq.get("response_due_set") and t < _dt(inq["response_due_set"]) < _dt(req["required_by"]):
        due = _dt(inq["response_due_set"])  # the date the manager asked for survives a re-screen
    inq["rfq"] = {
        "id": f"RFQ-{t.year}-{n:04d}", "issued_by": ORG, "prepared_at": _iso(t), "item": req["label"],
        "specs": req["specs"], "spec_text": req["spec_text"], "quantity": qty, "unit": req["unit"],
        "deliver_to": (f"{req['destination']['project_name']}, {req['destination']['address']}" if req["destination"].get("address")
                       else f"{req['destination']['city']}, {req['destination']['state']} (exact site address to be confirmed on the PO)"),
        "site_receiving": req["destination"].get("receiving"), "required_by": req["required_by"],
        "response_due": _iso(due), "budget_internal": req.get("budget"),
        "terms": [
            "Quote unit price ex-GST, GST rate, and freight to site separately (or state 'freight included').",
            "State the quantity you can deliver to site by the required date, and the date for the full quantity.",
            "Products must meet or exceed every stated rating; state make and model.",
            "Payment terms, warranty (min 12 months) and quote validity (min 15 days) to be stated.",
            f"Quotations due by {due.strftime('%d %b %Y')}.",
        ],
    }
    inq["status"] = "awaiting_rfq_approval"
    _timeline(inq, f"Screened {len(rows)} matching vendors; drafted {inq['rfq']['id']}", t)
    excluded = [r for r in rows if r["excluded_reason"]]
    pt = db.product_types()[req["product_type"]]
    n_on = sum(1 for r in rows if r.get("online"))
    learned_note = ""
    if pt.get("learned") and n_on == len(rows):
        learned_note = (f"\n\n*{pt['label']} isn't in our standard catalogue.* HSN {pt['hsn']} and GST {pt['gst_pct']}% are the local AI model's "
                        f"estimates. Rates come from the suppliers' websites where shown; otherwise from their simulated agents, around a typical "
                        f"{inr(pt['reference_price'])}/{pt['unit'].rstrip('s') or 'unit'}, so treat them as indicative.")
    elif pt.get("learned"):
        learned_note = (f"\n\n*{pt['label']} isn't in our standard catalogue.* I identified it with the local AI model "
                        f"(HSN {pt['hsn']}, GST {pt['gst_pct']}%, typical price about {inr(pt['reference_price'])}/{pt['unit'].rstrip('s') or 'unit'}: "
                        "all estimates) and picked vendors who trade in related items and can source it. Their prices are simulated around "
                        "that estimate, so treat them as indicative.")
    note = (" It's a large order and stock is only known once vendors reply, so I've also invited manufacturers and large firms."
            if big_order and len(rec) > 8 else "")
    if n_on:
        note += (f" **{n_on}** of them {'were' if n_on > 1 else 'was'} found online: real businesses, represented by simulated agents "
                 "(they won't be contacted); their trust is unverified, so check them before ordering.")
    elif online.sources() and not inq.get("online"):
        note += "\n\nWant more options? Say **search online** and I'll also look for suppliers outside our database."
    gate = _open_gate(inq, "send_rfq", t, {"vendor_ids": [r["vendor_id"] for r in rec]})
    post(inq["user"],
         f"I checked all {len(db.vendors_private())} vendors{' (including the ones found online)' if n_on else ' in the database'}. **{len(rows)}** sell {_lc(req['label'])} meeting "
         f"**{req['spec_text']}**. **{len(rec)}** are the best fit on price, trust and size; {len(excluded)} are excluded "
         f"(listed with reasons).{note}{learned_note}\n\nPlease verify the RFQ below. Once you approve, I'll send it to the ticked vendors.",
         card={"type": "shortlist", "data": {"requirement": req, "rfq": inq["rfq"], "candidates": rows}},
         inquiry_id=inq["id"], gate_id=gate["id"], at=t)


# ═════════════════════════════ gates ═════════════════════════════

GATES = {
    "sourcing_choice": {"title": "Where else should I look?", "approve": "Go ahead", "reject": "Just our database",
                        "why": "Online search sends only the item and delivery city to the search services listed. Suggestions are asked from the "
                               "simulated agents of vendors we already buy from (in other trades, so not competitors). No real business is contacted.",
                        "irreversible": False},
    "online_search": {"title": "Search online", "approve": "Search online", "reject": "Not now",
                      "why": "Sends only the search words and delivery city to the search services listed. Nobody is contacted.", "irreversible": False},
    "ask_referrals": {"title": "Ask our vendors for referrals", "approve": "Ask them", "reject": "Not now",
                      "why": "Messages go to the simulated agents of vendors we already buy from. To check the businesses they name, the item and "
                             "city are looked up on OpenStreetMap. No real business or person is contacted.", "irreversible": False},
    "send_rfq": {"title": "Send the RFQ", "approve": "Approve and send RFQ", "reject": "Don't send",
                 "why": "Sending shares your requirement with outside companies. It can't be recalled.", "irreversible": True},
    "place_order": {"title": "Place the order", "approve": "Place order", "reject": "Not yet",
                    "why": "Purchase orders commit the company to pay. They can't be undone from here.", "irreversible": True},
    "vendor_message": {"title": "Send this message to the vendor", "approve": "Send to vendor", "reject": "Don't send",
                       "why": "It goes to the vendor's (simulated) agent in your name and can't be recalled.", "irreversible": True},
}


def _open_gate(inq: dict[str, Any], kind: str, t: datetime, data: dict[str, Any]) -> dict[str, Any]:
    if inq.get("gate"):
        g = inq["gates"][inq["gate"]]
        if g["status"] == "pending":
            g["status"] = "superseded"
    g = {"id": uuid4().hex[:10], "type": kind, "inquiry_id": inq["id"], "status": "pending", "opened_at": _iso(t),
         "data": data, **{k: v for k, v in GATES[kind].items()}}
    inq["gates"][g["id"]] = g
    inq["gate"] = g["id"]
    return g


def decide(actor: dict[str, Any], gate_id: str, decision: str, data: dict[str, Any], via: str = "button") -> None:
    with LOCK:
        tick()
        inq = next((i for i in state()["inquiries"].values() if gate_id in i["gates"]), None)
        if not inq:
            raise GateError(404, "Unknown approval")
        g = inq["gates"][gate_id]
        t = now()
        if g["status"] != "pending":
            raise GateError(409, f"This was already {g['status']}.")
        if actor.get("role") not in APPROVER_ROLES:
            post(inq["user"], f"Only a Procurement Manager can approve **{_lc(g['title'])}**. It's still waiting.", inquiry_id=inq["id"], at=t)
            save()
            raise GateError(403, "Only a Procurement Manager can approve this.")
        if decision == "approve" and g["type"] == "send_rfq":
            chosen = data.get("vendor_ids") or g["data"]["vendor_ids"]
            allowed = {c["vendor_id"] for c in inq["candidates"] if c["selectable"]}
            if not chosen or any(v not in allowed for v in chosen):
                raise GateError(422, "Choose at least one vendor; blacklisted or out-of-reach vendors can't be selected.")
            data = {"vendor_ids": chosen}
        if decision == "approve" and g["type"] == "ask_referrals":
            chosen = data.get("vendor_ids") or g["data"]["vendor_ids"]
            allowed = set(g["data"].get("options") or g["data"]["vendor_ids"])
            if not chosen or any(v not in allowed for v in chosen):
                raise GateError(422, "Tick at least one of the vendors listed.")
            g["data"]["vendor_ids"] = list(chosen)
            data = {"vendor_ids": list(chosen)}
        if decision == "approve" and g["type"] == "sourcing_choice":
            want_online = bool(data.get("online", g["data"]["online"])) and g["data"]["online"]
            want_refs = bool(data.get("referrals", g["data"]["referrals"])) and g["data"]["referrals"]
            chosen = list(data.get("vendor_ids") or g["data"]["vendor_ids"]) if want_refs else []
            if want_refs and (not chosen or any(v not in set(g["data"]["options"]) for v in chosen)):
                raise GateError(422, "Tick at least one of the vendors listed, or untick vendor suggestions.")
            if not want_online and not want_refs:
                decision = "reject"  # nothing ticked: just our database
            data = {"online": want_online, "referrals": want_refs, "vendor_ids": chosen}
        if decision == "approve" and g["type"] == "place_order" and _order_blocked(inq, g, actor, via, t):
            save()
            return
        if via == "button":
            post(inq["user"], g["approve"] if decision == "approve" else g["reject"], role="user", author=actor["name"], at=t)
        g.update(status="approved" if decision == "approve" else "rejected", decided_by=actor["name"], role=actor.get("role"),
                 decided_at=_iso(t), via=via, decision_data=data)
        append_jsonl("approvals.jsonl", {
            "approval_id": f"APR-{uuid4().hex[:10]}", "recorded_at": _iso(t), "subject_type": g["type"],
            "subject_id": inq["rfq"]["id"] if g["type"] == "send_rfq" and inq.get("rfq") else inq["id"], "decision": g["status"],
            "decided_by": actor["name"], "role": actor.get("role"), "comment": None, "agent_run_ids": [],
            "payload": {"inquiry": inq["id"], "via": via, **data},
        })
        if g["type"] == "sourcing_choice":
            _start_sourcing(inq, actor, data, t) if decision == "approve" else _sourcing_db_only(inq, t)
        elif g["type"] == "ask_referrals":
            _start_referrals(inq, actor, t) if decision == "approve" else _referrals_declined(inq, t)
        elif g["type"] == "online_search":
            _start_online(inq, actor, t) if decision == "approve" else _online_declined(inq, t)
        elif g["type"] == "send_rfq":
            _send_rfq(inq, data["vendor_ids"], t) if decision == "approve" else _rfq_declined(inq, t)
        elif g["type"] == "vendor_message":
            if decision == "approve":
                txt = (data.get("text") or g["data"]["draft"]).strip()[:3000]
                g["data"]["sent_text"] = txt
                _send_vendor_message(actor, inq, g, txt, t)
            else:
                post(inq["user"], "OK, not sent. Tell me if you want it worded differently.", inquiry_id=inq["id"], at=t)
        else:
            _place_orders(inq, t) if decision == "approve" else _order_declined(inq, t)
        save()


def _expired_quotes(inq: dict[str, Any], t: datetime) -> list[tuple[dict[str, Any], dict[str, Any], datetime]]:
    """Allocated vendors whose last written offer has passed its validity (vendors re-price expired quotes at dispatch)."""
    out = []
    for a in (inq.get("plan") or {}).get("allocations", []):
        th = inq["threads"].get(a["vendor_id"])
        q = th["quotes"][-1] if th and th["quotes"] else None
        if q and q.get("quoted_at"):
            until = datetime.fromisoformat(q["quoted_at"]) + timedelta(days=int(q.get("validity_days") or 15))
            if t > until:
                out.append((th, q, until))
    return out


def _order_blocked(inq: dict[str, Any], g: dict[str, Any], actor: dict[str, Any], via: str, t: datetime) -> bool:
    """Real-world checks at the moment of approval: the site must still take deliveries, and every rate must still be valid.
    Nothing is placed if either fails; the user is told why and what happens next."""
    p = projects.get(inq.get("project_id") or (inq.get("draft") or {}).get("site"))
    if p and p["status"] not in projects.ACTIVE:
        post(inq["user"], f"I haven't placed the order: **{p['name']}** is now marked **{p['status']}**, so it can't take deliveries. "
             f"Reopen the project (Projects → {p['short']}) and approve again, or tell me another site to deliver to.",
             inquiry_id=inq["id"], at=t)
        return True
    exp = _expired_quotes(inq, t)
    if not exp:
        return False
    if via == "button":
        post(inq["user"], g["approve"], role="user", author=actor["name"], at=t)
    g.update(status="superseded", decided_by=actor["name"], decided_at=_iso(t), via=via)
    for th, q, until in exp:
        th["capacity_pending"] = True
        th["reconfirming"] = True
        _bsay(inq, th, voice.buyer_reconfirm, {"price": q["unit_price"], "quoted": q["quoted_at"], "date": inq["requirement"]["required_by"],
                                               "unit": inq["requirement"]["unit"].rstrip("s") or "unit"}, t, "capacity_query")
        _ask_vendor(inq, th, {"type": "capacity_query", "rfq_id": inq["rfq"]["id"], "required_by": inq["requirement"]["required_by"]}, t)
    inq["status"] = "requery"
    names = ", ".join(f"{th['vendor_name']} (expired {_date(_iso(u))})" for th, _, u in exp)
    _timeline(inq, f"Order held: {len(exp)} quotation(s) past validity; asked to reconfirm", t)
    post(inq["user"], f"Not placed yet: the rate from {names} is past its {int(exp[0][1].get('validity_days') or 15)}-day validity, and a PO on an "
         "expired rate lets the vendor re-price at dispatch. I've asked them to reconfirm in writing; you'll get the order plan "
         "again for approval as soon as they reply.", inquiry_id=inq["id"], at=t)
    return True


class GateError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _rfq_declined(inq, t):
    inq["status"] = "awaiting_rfq_approval"
    post(inq["user"], "Not sent; nothing left the company. Change the vendor selection, or tell me what to change "
         "(quantity, ratings, deadline or city) and I'll redo the screening.", inquiry_id=inq["id"], at=t)
    g = _open_gate(inq, "send_rfq", t, inq["gates"][inq["gate"]]["data"])
    post(inq["user"], card={"type": "shortlist", "data": {"requirement": inq["requirement"], "rfq": inq["rfq"], "candidates": inq["candidates"]}},
         inquiry_id=inq["id"], gate_id=g["id"], at=t)


def _order_declined(inq, t):
    inq["status"] = "evaluating"
    post(inq["user"], "No orders placed. Offers stay valid for about 15 days. You can give me a new deadline, ask for the status, "
         "or say \"place the order\" when you're ready.", inquiry_id=inq["id"], at=t)


# ═════════════════════════════ online discovery ═════════════════════════════

ONLINE_ASK = re.compile(r"\b(search|look|find|explore|check)\b.{0,25}\b(online|internet|web|outside)\b|\bonline (vendors?|suppliers?|search)\b", re.I)
CATALOGUE_SHOP = {"led_panel": "lighting", "ups": "electronics", "cable": "electrical"}


def _search_item(inq: dict[str, Any]) -> dict[str, Any]:
    req = inq["requirement"]
    pt = db.product_types()[req["product_type"]]
    words = (inq["draft"].get("chosen_type") or pt["label"]).split(",")[0]
    return {"key": req["product_type"], "label": words, "product_type": pt,
            "osm_shop": pt.get("osm_shop") or CATALOGUE_SHOP.get(req["product_type"], "electrical"),
            "search_terms": pt.get("search_terms") or f"{words} wholesale supplier"}


def _offer_online(inq: dict[str, Any], t: datetime, reason: str, variants: Optional[list] = None) -> None:
    req = inq["requirement"]
    item = _search_item(inq)
    srcs = online.sources()
    if not srcs:
        post(inq["user"], "Online search is switched off on this server (KAYA_ONLINE=off).", inquiry_id=inq["id"], at=t)
        return
    sent = [f"OpenStreetMap: businesses tagged shop={item['osm_shop']} near {req['destination']['city']}"]
    if len(srcs) > 1:
        sent.append(f"{srcs[1]}: “{item['search_terms']} {req['destination']['city']}”")
    head = (f"No vendor in our database sells **{_lc(req['label'])}**" + (f" rated **{req['spec_text']}**" if req["specs"] else "") + ". "
            if reason == "none" else f"Besides the {len(inq['candidates'])} vendors in our database, ")
    head += f"I can look for suppliers online near **{req['destination']['city']}**. May I search?"
    if reason == "none":
        head += (" Or say **ask our vendors** and I'll ask vendors we already buy from (in other trades, so not competitors) "
                 "whether they know a good supplier; I'll show you who I'd ask before sending anything.")
    g = _open_gate(inq, "online_search", t, {"sources": srcs, "sent": sent})
    post(inq["user"], head, card={"type": "online_search", "data": {"item": item["label"], "city": req["destination"]["city"], "sources": srcs,
                                                                    "sent": sent, "reason": reason, "variants": (variants or [])[:8]}},
         inquiry_id=inq["id"], gate_id=g["id"], at=t)


def _online_declined(inq: dict[str, Any], t: datetime) -> None:
    if inq["candidates"]:
        inq["status"] = "awaiting_rfq_approval"
        post(inq["user"], "OK, no online search; nothing was sent. Here's the shortlist from our database again.", inquiry_id=inq["id"], at=t)
        g = _open_gate(inq, "send_rfq", t, {"vendor_ids": [c["vendor_id"] for c in inq["candidates"] if c.get("recommended")]})
        post(inq["user"], card={"type": "shortlist", "data": {"requirement": inq["requirement"], "rfq": inq["rfq"], "candidates": inq["candidates"]}},
             inquiry_id=inq["id"], gate_id=g["id"], at=t)
    else:
        post(inq["user"], "OK, I won't search online; nothing was sent. You can change the item or specs, say **search online** later, "
             "or say **ask our vendors** to get recommendations from vendors we already buy from.",
             inquiry_id=inq["id"], at=t)


def _start_online(inq: dict[str, Any], actor: dict[str, Any], t: datetime) -> None:
    inq.setdefault("sourcing", {"choice": ["online"], "pending": []})
    inq["status"] = "searching_online"
    post(inq["user"], "Searching now. This takes a minute or two; I'll post what I find here.", inquiry_id=inq["id"], at=t)
    threading.Thread(target=_run_online, args=(inq["id"], actor), name="kaya-online", daemon=True).start()


def _run_online(iid: str, actor: dict[str, Any]) -> None:
    """Network work runs without the lock; every chat update and state change takes it."""
    with LOCK:
        inq = state()["inquiries"][iid]
        item, dest, qty, user = _search_item(inq), inq["requirement"]["destination"], inq["requirement"]["quantity"], inq["user"]

    def progress(msg: str) -> None:
        with LOCK:
            post(user, msg, inquiry_id=iid)
            save()

    try:
        res = online.discover(item, dest, progress, chat_json=(lambda m: brain._json(m, max_tokens=900)) if brain.available() else None,
                              review_llm=brain.review_labeller())
    except Exception as e:  # never leave the inquiry hanging
        log.exception("online search failed")
        res = {"vendors": [], "searched": [], "excluded": [], "error": f"The search failed ({type(e).__name__})."}
    for v in res["vendors"]:
        v["online"]["discovery_chat"] = _discovery_chat(v, item["label"], qty, dest["city"], actor)
    with LOCK:
        if res["vendors"]:
            online.save_vendors(res["vendors"])
        t = now()
        inq = state()["inquiries"][iid]
        inq["online"] = {"searched_at": _iso(t), "vendor_ids": [v["id"] for v in res["vendors"]], "searched": res["searched"], "error": res.get("error"),
                         "excluded": res.get("excluded", []), "seconds": res.get("seconds")}
        _timeline(inq, f"Online search: {len(res['vendors'])} supplier(s) found ({'; '.join(res['searched'])})", t)
        exc = res.get("excluded", [])
        exc_note = (f" I left out {len(exc)} listing{'s' if len(exc) > 1 else ''} that {'aren' if len(exc) > 1 else 'isn'}'t really "
                    f"{'suppliers' if len(exc) > 1 else 'a supplier'} of this (e.g. {exc[0]['name']}: {exc[0]['reason']})."
                    if exc else "")
        if res.get("error") or not res["vendors"]:
            post(user, (res.get("error") or "I couldn't find a usable supplier online.") + (f" Searched: {'; '.join(res['searched'])}." if res["searched"] else "")
                 + exc_note, inquiry_id=iid, at=t)
        else:
            rows = [_online_row(v, item, dest, t) for v in res["vendors"]]
            with_reviews = sum(1 for r in rows if r["review_count"])
            post(user, f"I found **{len(rows)}** supplier{'s' if len(rows) > 1 else ''} online near {dest['city']}"
                 + (f" in {res['seconds']} s" if res.get("seconds") else "") + "." + exc_note + " "
                 + (f"{with_reviews} have public reviews, which I've analysed. " if with_reviews else "None has public reviews I could read. ")
                 + "Each one's **rating** also uses evidence that doesn't need reviews: how many people rated them, how long their website "
                 "domain has existed, when the shop was first mapped, whether a GSTIN on their site is valid, and whether their details agree across sources. "
                 + "Their websites didn't state everything, so I asked each one's **simulated agent** for the rest (rate, stock, dispatch, payment). "
                 "Nobody was actually contacted. Details below; click a name for the sources and the conversation."
                 + ("" if "referrals" in (inq.get("sourcing") or {}).get("choice", []) else " To vet them, or find more, say **ask our vendors for referrals**."),
                 card={"type": "online_vendors", "data": {"rows": rows, "searched": res["searched"], "item": item["label"], "city": dest["city"],
                                                          "excluded": exc[:12]}},
                 inquiry_id=iid, at=t)
        _source_done(inq, "online", t)
        save()


def _online_row(v: dict[str, Any], item: dict[str, Any], dest: dict[str, Any], t: datetime) -> dict[str, Any]:
    p = v["products"][0]
    tr = trust_report(db.public_vendor(v), t.date())
    on = v["online"]
    return {"vendor_id": v["id"], "name": v["name"], "city": v["city"], "address": v["contact"].get("address"),
            "distance_km": round(db.haversine_km((v["lat"], v["lon"]), (dest["lat"], dest["lon"])), 1),
            "found_via": on["found_via"], "source_url": on.get("source_url"), "website": v["contact"].get("website"),
            "phone": v["contact"].get("phone"), "email": v["contact"].get("email"), "pages_read": len(on["pages_read"]), "pages_blocked": len(on["pages_blocked"]),
            "sells_item": None if p.get("inferred") else on.get("sells_item"), "item_evidence": None if p.get("inferred") else on.get("item_evidence"),
            "unconfirmed_from": p.get("inferred_from"), "products_seen": on.get("products_seen", [])[:3],
            "price": p["list_price"], "price_real": p.get("price_source") not in (None, "simulated"), "price_quote": p.get("price_quote"),
            "unit": p["unit"], "review_count": len(v["reviews"]), "review_rating": tr.get("review_rating"),
            "review_summary": (on.get("review_analysis") or {}).get("summary"), "public_rating": v.get("public_rating"),
            "trust_score": tr["score"], "trust_level": tr["level"], "real_fields": on["real_fields"],
            "vendor_rating": tr["vendor_rating"], "rating_basis": tr["rating_basis"], "coverage": tr["coverage"], "factors": factor_summary(tr),
            "supplier_check": on.get("supplier_check")}


# ═════════════════════════════ referrals (word of mouth) ═════════════════════════════

REFERRAL_ASK = re.compile(r"\breferr(al|als|ed|ence|ences)\b|\bask (our |existing |current |other )?vendors? (for|about)\b"
                          r"|\b(get|ask for) (some )?(references|recommendations)\b|\bword of mouth\b", re.I)


def _pick_referrers(inq: dict[str, Any], t: datetime, limit: int = 6) -> tuple[list[dict[str, Any]], int]:
    """Vendors we already buy from, trusted, and NOT in the same trade as the item (asking a competitor would hurt the relationship)."""
    req = inq["requirement"]
    label = _search_item(inq)["label"]
    dest = req["destination"]
    rows, competitors = [], 0
    for v in db.vendors_private():
        if v.get("online") or v.get("blacklisted"):
            continue
        if referrals.competes(v, req["product_type"], label):
            competitors += 1
            continue
        tr = vendor_trust(v["id"], t)
        if not tr["trusted"]:
            continue
        asked = state().get("relations", {}).get(v["id"], {}).get("asked", 0)
        rows.append((v, tr, asked))
    rows.sort(key=lambda x: (-min(x[1]["orders_with_us"], 5), x[0]["state"] != dest["state"], x[2], -x[1]["score"]))
    out = []
    for v, tr, asked in rows[:limit]:
        sells = ", ".join(_lc(db.product_types()[c]["label"]) for c in v["categories"][:2] if c in db.product_types())
        out.append({"vendor_id": v["id"], "name": v["name"], "city": v["city"], "orders_with_us": tr["orders_with_us"], "trust_score": tr["score"],
                    "why": f"{tr['orders_with_us']} past orders with us, trust {tr['score']}; sells {sells}, so not a competitor"
                           + (f"; based in {v['state']}" if v["state"] == dest["state"] else "")})
    return out, competitors


def _names(ids: list[str]) -> str:
    n = [f"**{db.vendor_private(x)['name']}**" for x in ids if db.vendor_private(x)]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1] if n else "nobody"


# ═════════════════════════════ where else to look (asked before every shortlist) ═════════════════════════════

ASK_SOURCING = True
SOURCING_WORDS = {
    "both": re.compile(r"\b(both|all of (them|it)|each|1\s*(and|&|,|\+)\s*2|2\s*(and|&|,|\+)\s*1)\b", re.I),
    "online": re.compile(r"\b(online|internet|web|google|search)\b|^\s*(1|one|first)\b", re.I),
    "referrals": re.compile(r"\b(suggest\w*|referr\w*|recommend\w*|ask (our |other |the )?vendors?|vendors?'? (suggestion|advice|reference)\w*|word of mouth)\b"
                            r"|^\s*(2|two|second)\b", re.I),
    "database": re.compile(r"\b(just|only) (our |the )?(database|db|vendors we have|existing)|\b(neither|none of (them|those)|skip( it| that| both)?|"
                           r"no need|don'?t search|database only)\b", re.I),
}
DONT_WAIT = re.compile(r"\b(don'?t|do not|no need to|not) wait\b|\bshow (me )?(the )?(options|shortlist|vendors) now\b|\bgo ahead without\b", re.I)


def _offer_sourcing(inq: dict[str, Any], rows: list[dict[str, Any]], t: datetime) -> bool:
    """Every request, once the details are complete: before showing vendors, ask whether to also look online and/or ask
    the vendors we buy from (in other trades) to suggest someone. Either, both, or neither. Returns False if neither is possible."""
    req = inq["requirement"]
    item = _search_item(inq)
    srcs = online.sources() if not inq.get("online") else []
    picks, competitors = _pick_referrers(inq, t)
    if not srcs and not picks:
        inq["sourcing"] = {"choice": [], "pending": [], "offered": False}
        return False
    city = req["destination"]["city"]
    pre = [p["vendor_id"] for p in picks[:3]]
    for p in picks:
        p["preselected"] = p["vendor_id"] in pre
    usable = sum(1 for r in rows if r["selectable"])
    sent = [f"OpenStreetMap: businesses tagged shop={item['osm_shop']} near {city}"] + (
        [f"{srcs[1]}: “{item['search_terms']} {city}”"] if len(srcs) > 1 else [])
    inq["status"] = "choosing_sources"
    inq["candidates"] = []
    found = (f"**{len(rows)}** vendor{'s' if len(rows) != 1 else ''} in our database sell{'s' if len(rows) == 1 else ''} {_lc(req['label'])}"
             + (f" meeting **{req['spec_text']}**" if req["specs"] else "") + (f" ({usable} can deliver in time)" if usable != len(rows) else "")
             if rows else f"No vendor in our database sells **{_lc(req['label'])}**" + (f" rated **{req['spec_text']}**" if req["specs"] else ""))
    opts = []
    if srcs:
        opts.append(f"**Search online** for suppliers near {city}. Only the item and city go to {', '.join(srcs)}; takes a minute or two.")
    if picks:
        opts.append(f"**Ask our vendors for suggestions.** I'd message {_names(pre)} (we buy from them and they're in other trades, "
                    "so none is a competitor) and ask who they'd recommend for this job. **Vendors take time to reply**, usually a few hours, "
                    "so their suggestions will come in later.")
    text = (f"I have everything I need. {found}. Before I show you the options, do you want me to look further?\n\n"
            + "\n".join(f"{i}. {o}" for i, o in enumerate(opts, 1))
            + "\n\nChoose " + ("either or **both**, " if len(opts) > 1 else "")
            + "or say **just our database**. The people you'd talk to are simulated agents; no real business is contacted.")
    g = _open_gate(inq, "sourcing_choice", t, {"online": bool(srcs), "referrals": bool(picks), "vendor_ids": pre,
                                               "options": [p["vendor_id"] for p in picks]})
    post(inq["user"], text, card={"type": "sourcing_choice", "data": {
        "item": item["label"], "city": city, "in_database": len(rows), "usable": usable, "online": bool(srcs), "sources": srcs, "sent": sent,
        "referrers": picks, "competitors_skipped": competitors}}, inquiry_id=inq["id"], gate_id=g["id"], at=t)
    _timeline(inq, f"{len(rows)} database vendor(s) match; asked where else to look", t)
    return True


def _sourcing_answer(text: str, g: dict[str, Any]) -> Optional[tuple[str, dict[str, Any]]]:
    """'both', 'search online', 'ask the vendors', '1 and 2', 'just our database' -> (decision, data) for the sourcing gate."""
    neg = r"\b(don'?t|do not|no need to|not|without|skip|no)\b[^.,;]{0,25}"
    no_on = bool(re.search(neg + r"\b(online|internet|web|search)", text, re.I))
    no_refs = bool(re.search(neg + r"\b(ask|vendors?|suggest\w*|referr\w*|recommend\w*)", text, re.I))
    if SOURCING_WORDS["database"].search(text) and not (no_on or no_refs) or (no_on and no_refs):
        return "reject", {}
    both = bool(SOURCING_WORDS["both"].search(text)) and not (no_on or no_refs)
    on = (both or bool(SOURCING_WORDS["online"].search(text))) and not no_on
    refs = (both or bool(SOURCING_WORDS["referrals"].search(text))) and not no_refs
    if not (on or refs):
        return None
    if on and not g["data"]["online"] and not refs:
        return None
    return "approve", {"online": on, "referrals": refs}


def _start_sourcing(inq: dict[str, Any], actor: dict[str, Any], data: dict[str, Any], t: datetime) -> None:
    choice = [k for k in ("online", "referrals") if data.get(k)]
    inq["sourcing"] = {"choice": choice, "pending": list(choice), "at": _iso(t)}
    parts = []
    if "online" in choice:
        parts.append("I'm **searching online** now; that takes a minute or two.")
    if "referrals" in choice:
        parts.append(f"I've messaged {_names(data['vendor_ids'])} asking who they'd recommend for {inq['requirement']['quantity']:,} "
                     f"{inq['requirement']['unit']} of {_lc(_search_item(inq)['label'])} near {inq['requirement']['destination']['city']}. Vendors take time to reply "
                     "(usually a few hours), so please give them a while; I'll post their answers here as they come in.")
    parts.append("Once " + ("both are" if len(choice) > 1 else "that's") + " in, I'll show you all the options together"
                 + (" (or say **don't wait** to see what we have now)." if "referrals" in choice else "."))
    inq["status"] = "searching_online" if "online" in choice else "asking_referrals"
    _timeline(inq, "Looking further: " + " and ".join({"online": "online search", "referrals": "asked vendors for suggestions"}[c] for c in choice), t)
    post(inq["user"], " ".join(parts), inquiry_id=inq["id"], at=t)
    if "online" in choice:
        threading.Thread(target=_run_online, args=(inq["id"], actor), name="kaya-online", daemon=True).start()
    if "referrals" in choice:
        threading.Thread(target=_run_referrals, args=(inq["id"], actor, data["vendor_ids"]), name="kaya-referrals", daemon=True).start()


def _sourcing_db_only(inq: dict[str, Any], t: datetime) -> None:
    inq["sourcing"] = {"choice": [], "pending": [], "at": _iso(t)}
    post(inq["user"], "OK, only the vendors in our database; nothing was searched or sent.", inquiry_id=inq["id"], at=t)
    _screen(inq, t)


def _source_done(inq: dict[str, Any], src: str, t: datetime) -> None:
    """One source has finished. Show the options when nothing else is pending (or the manager chose not to wait)."""
    s = inq.get("sourcing") or {}
    waiting = src in s.get("pending", [])
    if waiting:
        s["pending"].remove(src)
    if s.get("pending"):
        inq["status"] = "asking_referrals" if "referrals" in s["pending"] else "searching_online"
        post(inq["user"], "Still waiting for the vendors I messaged to reply; I'll show all the options once they answer. "
             "Say **don't wait** if you'd like to see the options now.", inquiry_id=inq["id"], at=t)
        return
    if inq["status"] in ("choosing_sources", "searching_online", "asking_referrals", "awaiting_rfq_approval", "no_match"):
        if not waiting and inq["status"] == "awaiting_rfq_approval":
            post(inq["user"], "These arrived after I showed you the options, so here's the updated list.", inquiry_id=inq["id"], at=t)
        _screen(inq, t)
    else:
        post(inq["user"], f"These came in after the RFQ for **{inq['title']}** went out, so they aren't part of it. "
             "Their details stay on their vendor pages for next time.", inquiry_id=inq["id"], at=t)


def _dont_wait(inq: dict[str, Any], t: datetime) -> None:
    s = inq.setdefault("sourcing", {"choice": [], "pending": []})
    s["pending"] = [p for p in s.get("pending", []) if p != "referrals"]
    if s["pending"]:
        post(inq["user"], "The online search is still running; I'll show the options as soon as it's done. "
             "The vendors' suggestions will be added when they reply.", inquiry_id=inq["id"], at=t)
        return
    post(inq["user"], "OK, not waiting. Here's what we have now; if the vendors reply later, I'll add their suggestions and show you the updated list.",
         inquiry_id=inq["id"], at=t)
    _screen(inq, t)


def _plural(w: str) -> str:
    return w if w.endswith("s") and not w.endswith("ss") else w + ("es" if re.search(r"(ch|sh|x|ss)$", w) else "s")


def _a(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


def _offer_referrals(inq: dict[str, Any], t: datetime) -> None:
    item = _search_item(inq)
    picks, competitors = _pick_referrers(inq, t)
    if not picks:
        post(inq["user"], f"None of our trusted vendors works outside the {_lc(item['label'])} trade, so there's nobody I can ask without "
             "asking a competitor.", inquiry_id=inq["id"], at=t)
        return
    pre = [p["vendor_id"] for p in picks[:3]]
    for p in picks:
        p["preselected"] = p["vendor_id"] in pre
    g = _open_gate(inq, "ask_referrals", t, {"vendor_ids": pre, "options": [p["vendor_id"] for p in picks]})
    post(inq["user"], f"These are the vendors I'm thinking of asking for {_a(item['label'])} **{_lc(item['label'])}** supplier near "
         f"**{inq['requirement']['destination']['city']}**. I've ticked the {len(pre)} best placed; tick or untick any, then approve. "
         "I'll only write to the ones you tick: ask who they'd recommend, how those suppliers deliver and behave, and talk to their customers. "
         + (f"I left out {competitors} vendors who sell the same or related products: asking a competitor for a competitor isn't fair to them."
            if competitors else "None of them sells this item, so nobody is asked about a competitor."),
         card={"type": "referral_ask", "data": {"item": item["label"], "city": inq["requirement"]["destination"]["city"], "referrers": picks,
                                                "competitors_skipped": competitors}},
         inquiry_id=inq["id"], gate_id=g["id"], at=t)


def _referrals_declined(inq: dict[str, Any], t: datetime) -> None:
    if inq["candidates"]:
        inq["status"] = "awaiting_rfq_approval"
        post(inq["user"], "OK, I won't ask anyone. Here's the shortlist again.", inquiry_id=inq["id"], at=t)
        g = _open_gate(inq, "send_rfq", t, {"vendor_ids": [c["vendor_id"] for c in inq["candidates"] if c.get("recommended")]})
        post(inq["user"], card={"type": "shortlist", "data": {"requirement": inq["requirement"], "rfq": inq["rfq"], "candidates": inq["candidates"]}},
             inquiry_id=inq["id"], gate_id=g["id"], at=t)
    else:
        post(inq["user"], "OK, I won't ask anyone.", inquiry_id=inq["id"], at=t)


def _start_referrals(inq: dict[str, Any], actor: dict[str, Any], t: datetime) -> None:
    inq.setdefault("sourcing", {"choice": ["referrals"], "pending": []})
    inq["status"] = "asking_referrals"
    ids = inq["gates"][inq["gate"]]["data"]["vendor_ids"]
    post(inq["user"], f"I've messaged {_names(ids)}. Vendors take time to reply (usually a few hours), so give them a while; "
         "I'll post the conversations here as soon as they answer.", inquiry_id=inq["id"], at=t)
    threading.Thread(target=_run_referrals, args=(inq["id"], actor, ids), name="kaya-referrals", daemon=True).start()


def _referral_pool(item: dict[str, Any], dest: dict[str, Any]) -> list[dict[str, Any]]:
    """Real businesses near the city that could be recommended: suppliers we've already found plus OpenStreetMap listings."""
    pool: dict[str, dict[str, Any]] = {}
    for v in online.load():
        if any(p["type"] == item["key"] for p in v["products"]) and db.haversine_km((v["lat"], v["lon"]), (dest["lat"], dest["lon"])) < 40:
            pool[v["id"]] = {"name": v["name"], "lat": v["lat"], "lon": v["lon"], "address": v["contact"].get("address"), "city": v["city"],
                             "source": "OpenStreetMap", "source_url": v["online"].get("source_url"), "osm_id": v["online"].get("osm_id"),
                             "website": v["contact"].get("website"), "phone": v["contact"].get("phone"), "email": v["contact"].get("email")}
    try:
        cands = online.osm_search(item.get("osm_shop"), dest["lat"], dest["lon"])
    except Exception:
        try:
            cands = online.nominatim_search(item["label"], dest["city"], dest["lat"], dest["lon"])
        except Exception:
            cands = []
    for c in cands:
        if not online.obviously_not_supplier(c):
            pool.setdefault(online.vendor_id(c["name"], c["lat"], c["lon"]), c)
    return [dict(c, _vid=k) for k, c in sorted(pool.items())]


def _run_referrals(iid: str, actor: dict[str, Any], vendor_ids: list[str]) -> None:
    """The conversations are simulated (no lock held while looking businesses up). Vendors don't answer at once: their
    replies arrive a few (simulated) hours later as an event, and only then is anything recorded or shown."""
    with LOCK:
        inq = state()["inquiries"][iid]
        item, dest, qty, user = _search_item(inq), inq["requirement"]["destination"], inq["requirement"]["quantity"], inq["user"]
        asked = [(db.vendor_private(x), vendor_trust(x)["orders_with_us"]) for x in vendor_ids]
        me = voice.buyer_persona(actor, ORG)
        t0 = now()
        for rv, _ in asked:  # we did ask them, whatever they answer
            rr = state().setdefault("relations", {}).setdefault(rv["id"], {"asked": 0, "referrals": 0})
            rr["asked"] += 1
            rr["last"] = _iso(t0)
        save()
    found_at = _iso(t0)
    try:
        pool = _referral_pool(item, dest)
    except Exception:
        log.exception("referral pool failed")
        pool = []
    known = {v["id"]: v for v in online.load()}
    suppliers: dict[str, dict[str, Any]] = {}
    convs = []
    for rv, n_orders in asked:
        r = voice.rng_for(rv["id"], item["key"], "referral")
        them = voice.vendor_persona(rv)
        picks = []
        if pool and r.random() < 0.8:
            picks = r.sample(pool, min(len(pool), r.choice([1, 1, 2])))
        rels, ops, custs = [], [], []
        for c in picks:
            vid = c["_vid"]
            if vid not in suppliers:
                if vid in known:
                    v = json.loads(json.dumps(known[vid]))
                    new = False
                else:
                    facts = {"pages_read": [], "pages_blocked": [], "reviews": [], "rating": None}
                    try:
                        facts["signals"] = online.collect_signals(c, facts, online.nearest_city(c["lat"], c["lon"])[1]["state"])
                    except Exception:
                        facts["signals"] = {}
                    v = online.build_vendor(c, facts, item["key"], item["product_type"], found_at)
                    v["online"]["found_via"] = f"Referral from {rv['name']} (listed on OpenStreetMap)"
                    v["online"]["simulated_fields"].append("references (simulated conversations)")
                    v["online"]["discovery_chat"] = _discovery_chat(v, item["label"], qty, dest["city"], actor)
                    new = True
                v.setdefault("references", [])
                v["online"].setdefault("referred_by", [])
                suppliers[vid] = {"vendor": v, "new": new, "c": c}
            v = suppliers[vid]["vendor"]
            tier = referrals.ensure_hidden_tier(v)
            rel = r.choices(list(referrals.RELATIONS), weights=[3, 3, 1.5, 2])[0]
            op = referrals.opinion(tier, r, referrals.RELATIONS[rel][2], knows=rel != "heard")
            cs = [] if rel == "heard" and r.random() < 0.5 else [referrals.new_customer(r, c) for _ in range(r.choice([1, 1, 2]))]
            rels.append(rel)
            ops.append(op)
            custs.append(cs)
            v["online"]["referred_by"].append({"vendor_id": rv["id"], "name": rv["name"], "relation": rel, "at": found_at})
            v["references"].append({"kind": "referrer", "name": f"{them.name}, {rv['name']}", "vendor_id": rv["id"], "relation": rel,
                                    "answers": op, "score": referrals.score(op), "at": found_at, "simulated": True})
            for cu in cs:
                rc = voice.rng_for(v["id"], cu["name"], "customer")
                a = referrals.opinion(tier, rc)
                v["references"].append({"kind": "customer", "name": cu["name"], "role": cu["role"], "org": cu["org"], "area": cu["area"],
                                        "via": rv["name"], "answers": a, "score": referrals.score(a), "at": found_at, "simulated": True,
                                        "conversation": referrals.customer_conversation(me, cu, v["name"], item["label"], them.name, a, rc)})
        chat = referrals.referral_conversation(me, rv, them, item["label"], qty, dest["city"], picks, rels, ops, custs, n_orders, r)
        convs.append({"referrer_id": rv["id"], "referrer": rv["name"], "city": rv["city"], "chat": chat,
                      "named": [c["_vid"] for c in picks]})
    with LOCK:
        hours = 3 + voice.rng_for(iid, "referral-wait").random() * 4  # vendors take a few hours to reply
        _schedule(t0 + timedelta(hours=hours), "referral_replies", inquiry_id=iid,
                  payload={"found_at": found_at, "item": item["label"], "city": dest["city"], "asked": [rv["id"] for rv, _ in asked],
                           "convs": convs, "suppliers": {vid: {"vendor": x["vendor"], "new": x["new"]} for vid, x in suppliers.items()}})
        save()


def _referral_replies(inq: dict[str, Any], pl: dict[str, Any], t: datetime) -> None:
    """The vendors we asked have answered: record what they said and show it."""
    iid, user, found_at = inq["id"], inq["user"], pl["found_at"]
    suppliers, convs, asked_ids = pl["suppliers"], pl["convs"], set(pl["asked"])
    item = {"label": pl["item"]}
    dest = {"city": pl["city"]}
    for c in convs:  # their answers carry the time they arrived, not the time we asked
        for m in c["chat"]:
            m["at"] = found_at if m.get("from") == "buyer" else _iso(t)
    if suppliers:
        online.save_vendors([x["vendor"] for x in suppliers.values()])
    if True:
        rels_state = state().setdefault("relations", {})
        chats = state().setdefault("vendor_chats", {})
        for c in convs:  # kept with each referrer, so its vendor page shows the conversation
            if c["chat"]:
                chats.setdefault(c["referrer_id"], []).append({
                    "kind": "referral", "inquiry_id": iid, "title": f"Asked for {_a(item['label'])} {_lc(item['label'])} supplier near {dest['city']}",
                    "status": f"Named {len(c['named'])} supplier{'s' if len(c['named']) != 1 else ''}", "simulated": True,
                    "started_at": c["chat"][0].get("at") or found_at, "updated_at": c["chat"][-1].get("at") or found_at,
                    "messages": [{"from": m.get("from"), "name": m.get("name"), "text": m.get("text"), "at": m.get("at") or found_at, "kind": "message"}
                                 for m in c["chat"]]})
        for rid in asked_ids:
            rr = rels_state.setdefault(rid, {"asked": 0, "referrals": 0})
            rr["referrals"] += sum(1 for c in convs if c["referrer_id"] == rid for _ in c["named"])
            rr["last"] = _iso(t)
        rows = []
        for vid, x in suppliers.items():
            v = db.vendor_private(vid) or x["vendor"]
            tr = trust_report(vendor_public(vid) if db.vendor_private(vid) else db.public_vendor(v), t.date())
            refs = v.get("references") or []
            rf = referrals.references_factor(refs)
            rows.append({"vendor_id": vid, "name": v["name"], "address": v["contact"].get("address"), "new": x["new"],
                         "referred_by": sorted({r_["name"] for r_ in v["online"].get("referred_by", []) if r_["vendor_id"] in asked_ids}),
                         "references": {k: rf[k] for k in ("people", "customers", "on_time", "quality", "behaviour", "extra_money", "score")} if rf else None,
                         "evidence": rf["evidence"][0] if rf else None, "vendor_rating": tr["vendor_rating"], "rating_basis": tr["rating_basis"],
                         "trust_score": tr["score"], "trust_level": tr["level"],
                         "customers": [{"name": c_["name"], "role": c_["role"], "org": c_["org"], "via": c_["via"], "chat": c_["conversation"]}
                                       for c_ in refs if c_["kind"] == "customer" and c_["at"] == found_at]})
        rows.sort(key=lambda r_: -r_["vendor_rating"])
        n_new = sum(1 for r_ in rows if r_["new"])
        n_cust = sum(len(r_["customers"]) for r_ in rows)
        _timeline(inq, f"Referrals: {len(asked_ids)} vendors asked, {len(rows)} supplier(s) named", t)
        if rows:
            text = (f"I asked **{len(asked_ids)}** vendor{'s' if len(asked_ids) != 1 else ''} we buy from (none of them sells {_plural(_lc(item['label']))}, so no competitor was asked). "
                    f"They named **{len(rows)}** supplier{'s' if len(rows) > 1 else ''}" + (f", {n_new} new to us" if n_new else "")
                    + f". I asked each referrer about delivery, behaviour, quality and registration, and spoke to **{n_cust}** of their customers. "
                    "These references now count in each supplier's rating. The conversations and people are **simulated**; the businesses are real "
                    "(OpenStreetMap) and were not contacted. Asking also counts for the referring vendors' relationship with us.")
        else:
            text = (f"I asked **{len(asked_ids)}** vendor{'s' if len(asked_ids) != 1 else ''} we buy from, but none of them knew a {_lc(item['label'])} supplier near {dest['city']} they'd vouch for.")
        post(user, text, card={"type": "referrals", "data": {"item": item["label"], "city": dest["city"], "conversations": convs, "suppliers": rows,
                                                             "names": {vid: x["vendor"]["name"] for vid, x in suppliers.items()}}},
             inquiry_id=iid, at=t)
        _source_done(inq, "referrals", t)


def _discovery_chat(v: dict[str, Any], label: str, qty: int, city: str, actor: dict[str, Any]) -> list[dict[str, Any]]:
    """Our agent asks the vendor's SIMULATED agent for what the web didn't say. Nothing is sent to the real business."""
    p = v["products"][0]
    on = v["online"]
    me = voice.buyer_persona(actor, ORG)
    them = voice.vendor_persona(v)
    r = voice.rng_for(v["id"], "discovery")
    asks = []
    if not on.get("sells_item"):
        asks.append(f"do you deal in {label.lower()}")
    if p.get("price_source") in (None, "simulated"):
        asks.append(f"your rate for about {qty:,} {p['unit']}")
    asks += ["how many you can give from ready stock", f"dispatch time to {city}", "payment terms"]
    if not v.get("gstin_stated"):
        asks.append("whether you give a GST invoice")
    hello = r.choice(["Hello", "Good morning", "Namaste"])
    q = (f"{hello}, this is {me.first} from {me.company} procurement. We came across {v['name']} on {on['found_via']}. "
         f"We need {label.lower()} for a site in {city}. Could you tell me " + ", ".join(asks[:-1]) + f" and {asks[-1]}?")
    stock = f"{p['stock']:,} ready" if p["stock"] else "nothing ready right now, we'll arrange it"
    days = p["dispatch_days"] + (0 if p["stock"] >= qty else p["supply"]["start_lag_days"])
    rate = (f"{db.inr(p['list_price'])} per {p['unit'].rstrip('s') or 'unit'} + {p['gst_pct']}% GST"
            + (" (same as on our website)" if p.get("price_source") not in (None, "simulated") else ""))
    yes = r.choice(["Yes, we deal in that", "Yes sir, we have it", "Haan ji, we supply it regularly"]) if not on.get("sells_item") else r.choice(["Sure", "Thanks for reaching out"])
    a = (f"{yes}. Rate: {rate}. Stock: {stock}; for {qty:,} we need about {days} days to dispatch to {city}. "
         f"Payment: {v['payment_terms']}. " + ("GST invoice will be given. " if not v.get("gstin_stated") else "")
         + r.choice(["Send the PO on mail and we'll confirm.", "Rates are valid for 7 days.", "For a firm order we can look at the rate again."]))
    t0 = now()
    return [{"from": "buyer", "name": me.name, "text": q, "at": _iso(t0), "simulated": True},
            {"from": "vendor", "name": them.name if them.name != "Sales Desk" else f"Sales desk, {v['name']}", "text": a,
             "at": _iso(t0 + timedelta(minutes=r.randint(20, 240))), "simulated": True}]


# ═════════════════════════════ RFQ → quotations → negotiation ═════════════════════════════

def _send_rfq(inq: dict[str, Any], vendor_ids: list[str], t: datetime) -> None:
    req, rfq = inq["requirement"], inq["rfq"]
    rfq["sent_at"] = _iso(t)
    rfq["vendor_ids"] = vendor_ids
    msg = {"type": "rfq", "rfq_id": rfq["id"], "product_type": req["product_type"], "specs": req["specs"],
           "quantity": req["quantity"], "destination": req["destination"], "required_by": req["required_by"],
           "response_due": rfq["response_due"], "preferences": req.get("preferences") or []}
    for vid in vendor_ids:
        cand = next(c for c in inq["candidates"] if c["vendor_id"] == vid)
        th = {"vendor_id": vid, "vendor_name": cand["vendor_name"], "city": cand["city"], "status": "rfq_sent",
              "messages": [], "quotes": [], "buyer_rounds": 0, "private": {}, "updated_at": _iso(t), "manual": _human(vid)}
        inq["threads"][vid] = th
        _bsay(inq, th, voice.buyer_rfq, {"rfq_id": rfq["id"], "item": req["label"], "spec_text": req["spec_text"], "qty": req["quantity"],
                                         "unit": req["unit"], "city": req["destination"]["city"], "state": req["destination"]["state"],
                                         "deliver_to": rfq["deliver_to"] if req["destination"].get("address") else None,
                                         "receiving": rfq.get("site_receiving"), "by": req["required_by"], "due": rfq["response_due"]}, t, "rfq")
        _ask_vendor(inq, th, msg, t)
    _schedule(_dt(rfq["response_due"]), "rfq_deadline", inquiry_id=inq["id"])
    inq["status"] = "rfq_sent"
    _timeline(inq, f"{rfq['id']} sent to {len(vendor_ids)} vendors", t)
    post(inq["user"], f"Sent **{rfq['id']}** to {len(vendor_ids)} vendors. Quotations are due by {_date(rfq['response_due'])}.\n\n"
         "Vendors take a few days to reply. As each quotation arrives I'll negotiate with that vendor's agent. "
         "Ask me **\"status on " + _lc(req["label"]) + "\"** any time; I'll come back to you when the offers are final.",
         card={"type": "rfq_sent", "data": {"rfq_id": rfq["id"], "vendors": [inq["threads"][v]["vendor_name"] for v in vendor_ids], "response_due": rfq["response_due"]}},
         inquiry_id=inq["id"], at=t)


def _say(th: dict[str, Any], who: str, text: str, at: datetime, kind: str = "message", data: Optional[dict] = None,
         style: Optional[dict] = None) -> None:
    m = {"id": uuid4().hex[:10], "from": who, "at": _iso(at), "text": text, "kind": kind, "data": data}
    th["messages"].append(m)
    th["updated_at"] = _iso(at)
    if style and who in ("buyer", "vendor"):
        brain.queue_polish(m, {**style, "role": who})


def _people(inq: dict[str, Any], vid: str) -> tuple[voice.Persona, voice.Persona]:
    """(our buyer, the vendor's sales contact)"""
    return voice.buyer_persona(inq["created_by"], ORG), voice.vendor_persona(db.vendor_private(vid))


def _bsay(inq: dict[str, Any], th: dict[str, Any], fn, facts: Optional[dict], at: datetime, kind: str, data: Optional[dict] = None,
          seed: Any = "") -> None:
    """Our buyer writes to a vendor, in their own voice."""
    me, them = _people(inq, th["vendor_id"])
    r = voice.rng_for(inq["id"], th["vendor_id"], kind, seed, len(th["messages"]))
    text = fn(me, them, r, facts) if facts is not None else fn(me, them, r)
    _say(th, "buyer", text, at, kind=kind, data=data, style={"kind": kind, "facts": facts or {}, "persona": me.describe(), "to": them.describe(),
                                                            "me": {"first": me.first, "name": me.name, "company": me.company},
                                                            "them": {"first": them.first, "name": them.name, "company": them.company}})


def _vmsg(inq: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    return {**body, "buyer": inq["created_by"], "org": ORG}


def _vsay(th: dict[str, Any], reply: dict[str, Any], at: datetime, kind: str, data: Optional[dict]) -> None:
    v = reply.get("voice")
    _say(th, "vendor", reply["text"], at, kind=kind, data=data, style=v)


def _on_vendor_reply(inq: dict[str, Any], vid: str, reply: dict[str, Any], at: datetime) -> None:
    th = inq["threads"].get(vid)
    if th and reply["data"]["type"] == "note_ack":
        _vsay(th, reply, at, "message", reply["data"])  # an answer to a message the user wrote themselves
        body = re.sub(r"\s+", " ", reply["text"]).strip()
        post(inq["user"], f"**{th['vendor_name']}** replied: “{body[:300]}”" + ("" if th.get("manual") else " (their simulated agent only acknowledges messages "
             "like this; for a real document request you'd follow up with them directly)"), inquiry_id=inq["id"], at=at, proactive=True)
        return
    if not th or th["status"] in ("no_response", "ordered", "not_selected"):
        return
    data = reply["data"]
    kind = data["type"]
    if isinstance(data.get("quote"), dict):
        data["quote"].setdefault("quoted_at", _iso(at))  # validity (usually 15 days) runs from here
    _vsay(th, reply, at, kind, data)
    if th.get("user_negotiating") and kind in ("revised_quotation", "accept", "final_offer"):
        # the user made this offer themselves: report the answer, don't counter again on their behalf
        th["quotes"].append(data["quote"])
        th["status"] = "final"
        q = data["quote"]
        verdict = {"accept": "**accepted**", "final_offer": "came back with a **final offer**", "revised_quotation": "came back with a **revised offer**"}[kind]
        post(inq["user"], f"{th['vendor_name']} {verdict} on your offer of {inr(th.get('last_target') or q['unit_price'])}/unit: "
             f"now **{inr(q['unit_price'])}/unit** ({inr(q['total'])} incl. GST{' & freight' if q['freight_included'] else ''}). "
             "You can write to them again from the conversation."
             + (" I've updated the order plan." if inq["status"] in ("awaiting_order_approval", "evaluating") else ""),
             inquiry_id=inq["id"], at=at, proactive=True)
        if inq["status"] in ("awaiting_order_approval", "evaluating"):
            _plan(inq, at)
        else:
            _maybe_plan(inq, at)
        return
    if th.get("closed_by_us") and kind in ("revised_quotation", "final_offer", "accept"):
        better = data["quote"]["unit_price"] < th["quotes"][-1]["unit_price"]
        th["quotes"].append(data["quote"])
        th["status"] = "final"
        if better:
            _timeline(inq, f"{th['vendor_name']} lowered their price to {inr(data['quote']['unit_price'])} on their own", at)
            post(inq["user"], f"**{th['vendor_name']}** came back on their own with **{inr(data['quote']['unit_price'])}/unit** (was "
                 f"{inr(th['quotes'][-2]['unit_price'])}). I've taken it as their final price"
                 + (" and updated the order plan." if inq["status"] in ("awaiting_order_approval", "evaluating") else "."), inquiry_id=inq["id"], at=at, proactive=True)
            if inq["status"] in ("awaiting_order_approval", "evaluating"):
                _plan(inq, at)
        _maybe_plan(inq, at)
        return
    if kind == "regret":
        th["status"] = "declined"
    elif kind == "quotation":
        th["quotes"].append(data["quote"])
        th["opening_unit_price"] = data["quote"]["unit_price"]
        th["status"] = "quoted"
        if len([x for x in inq["threads"].values() if x["quotes"]]) == 1:
            post(inq["user"], f"First quotation in for **{inq['title']}**: {th['vendor_name']} ({th['city']}) at "
                 f"{inr(data['quote']['unit_price'])}/unit. Negotiating now.", inquiry_id=inq["id"], at=at, proactive=True)
        _negotiate(inq, th, at)
    elif kind in ("revised_quotation", "accept", "final_offer"):
        th["quotes"].append(data["quote"])
        if kind == "final_offer":
            th["refusals_after_final"] = th.get("refusals_after_final", -1) + 1  # 0 = they just said final; each later "no" adds one
        if kind == "revised_quotation" or (kind == "final_offer" and brain.available() and th["refusals_after_final"] < 2):
            # after "final" we try up to twice more (different reasons each time); the model may also close earlier
            th["status"] = "negotiating"
            _negotiate(inq, th, at)
        else:
            th["status"] = "final"
            if kind == "final_offer" and th["buyer_rounds"] > 0 and not th.get("closed_by_us") and brain.available():
                th["closed_by_us"] = True  # they held twice: accept it and say so, don't leave them hanging
                _bsay(inq, th, voice.buyer_close, {"price": data["quote"]["unit_price"], "unit": inq["requirement"]["unit"].rstrip("s") or "unit"},
                      at, "message", data={"decision": "close", "reason": "they held their final price twice: accept it"})
    elif kind == "capacity_reply":
        q = th["quotes"][-1]
        q.update(qty_by_required_date=data["qty_by_required_date"], full_qty_days=data["full_qty_days"], full_qty_date=data["full_qty_date"])
        if th.pop("reconfirming", False):
            q["quoted_at"] = _iso(at)  # they restated the same rate in writing, so the offer is current again
            _timeline(inq, f"{th['vendor_name']} reconfirmed {inr(q['unit_price'])}/unit", at)
        th["capacity_pending"] = False
    _maybe_plan(inq, at)


_MONEY = re.compile(r"(?:₹|\brs\.?|\binr)\s*([\d,]+(?:\.\d+)?)|([\d,]+(?:\.\d+)?)\s*(?:/-|\brs\b|rupees|₹|/\s*(?:unit|pc|piece|chair|item)|per\s+(?:unit|pc|piece|chair|item)|each)", re.I)


def _offer_in(text: str, cur: float) -> Optional[float]:
    """A price the user offers in their own words ("can you do ₹3,400?", "3400 per chair is my last price"). Only a value
    near the current quote counts, so quantities and dates aren't taken for prices."""
    vals = [float((m.group(1) or m.group(2)).replace(",", "")) for m in _MONEY.finditer(text)]
    if not vals and re.search(r"\b(price|rate|offer|can you do|final|best|match|last|at)\b", text, re.I):
        vals = [float(x.replace(",", "")) for x in re.findall(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w.])", text)]
    vals = [v for v in vals if 0.4 * cur <= v <= 1.1 * cur]
    return vals[0] if vals else None


def buyer_message(actor: dict[str, Any], inquiry_id: str, vid: str, text: str, attachments: Optional[list[str]] = None) -> dict[str, Any]:
    """The user writes to a vendor themselves, in the same conversation (e.g. one last price of their own after our
    negotiation, or photos of damaged goods). A price in it goes to the vendor as the user's counter-offer; a delivery
    question asks for an update; photos on an order with an open complaint go as evidence for it."""
    with LOCK:
        return _buyer_message(actor, inquiry_id, vid, text, uploads.resolve(attachments or [], actor["email"]))


def _buyer_message(actor: dict[str, Any], inquiry_id: str, vid: str, text: str, photos: list[dict[str, Any]]) -> dict[str, Any]:
    text = (text or "").strip()[:3000]
    if not text and not photos:
        raise GateError(400, "Write a message or attach a photo first.")
    with LOCK:
        tick()
        inq = state()["inquiries"].get(inquiry_id)
        if not inq or vid not in inq["threads"]:
            raise GateError(404, "No conversation with that vendor on this request.")
        th, t = inq["threads"][vid], now()
        if th["status"] in ("declined", "no_response"):
            raise GateError(409, f"{th['vendor_name']} {'declined' if th['status'] == 'declined' else 'did not respond'}; they're no longer on this request.")
        order = next((state()["orders"][o] for o in inq["order_ids"] if state()["orders"][o]["vendor_id"] == vid), None)
        claim = next((c for c in reversed((order or {}).get("claims", [])) if c["status"] in ("evidence_needed", "partial", "disputed")), None)
        if photos and claim:  # they asked for evidence: these photos are it
            _claim_followup(actor, (order, claim), text or "photos attached", t, photos=photos)
            save()
            return {"ok": True, "note": f"Sent as evidence on complaint {claim['id']}. Their answer will show here.", "thread": thread_view(inq, vid)}
        _say(th, "buyer", text or f"Photo{'s' if len(photos) != 1 else ''} attached.", t, kind="message", data={"by_user": actor.get("name"), "photos": len(photos)})
        th["messages"][-1].update(name=actor.get("name"), by_user=True)
        if photos:
            th["messages"][-1]["attachments"] = photos
        cur = th["quotes"][-1]["unit_price"] if th["quotes"] else None
        offer = _offer_in(text, cur) if cur and not order and th["status"] in ("quoted", "negotiating", "final", "not_selected") else None
        if offer:
            target = round(offer, 2 if cur < 100 else 0)
            th["messages"][-1].update(kind="counter_offer", data={"target_unit_price": target, "by_user": actor.get("name")})
            th.update(status="negotiating", user_negotiating=True, buyer_rounds=th["buyer_rounds"] + 1, last_target=target)
            _ask_vendor(inq, th, {"type": "counter_offer", "rfq_id": inq["rfq"]["id"], "target_unit_price": target, "ask_freight_included": False}, t)
            _timeline(inq, f"{actor.get('name', 'User')} offered {inr(target)}/unit to {th['vendor_name']}", t)
            note = (f"Sent as your offer of {inr(target)}/unit. {th['vendor_name']} will reply in the conversation; "
                    "I'll tell you their answer and update the plan.")
        elif order and order.get("hidden") and order["status"] != "delivered" and \
                re.search(r"\b(deliver|dispatch|eta|when|status|where|arriv|reach|update|track|truck)", text, re.I):
            _ask_vendor(inq, th, {"type": "delivery_status_query", "po_id": order["id"], "hidden": order["hidden"],
                                  "extra_raised": bool(order.get("extra_demand"))}, t, order_id=order["id"])
            note = "Sent. Their answer will update the delivery status and my forecast."
        else:
            _ask_vendor(inq, th, {"type": "buyer_note", "rfq_id": (inq.get("rfq") or {}).get("id"), "text": text, "photos": len(photos)}, t)
            note = "Sent." + ("" if th.get("manual") else " Their simulated agent understands price offers and delivery questions; "
                                                          "anything else gets an acknowledgement.")
        save()
        return {"ok": True, "note": note, "thread": thread_view(inq, vid)}


def _comparable_offers(inq: dict[str, Any], th: dict[str, Any]) -> list[float]:
    """Other vendors' current prices for the SAME specification (a 4-pole MCB is not undercut by a 1-pole one)."""
    mine = th["quotes"][-1].get("specs") or {}
    return [x["quotes"][-1]["unit_price"] for x in inq["threads"].values()
            if x is not th and x["quotes"] and (x["quotes"][-1].get("specs") or {}) == mine]


NEGOTIATION_CAP = 6  # safety cap on our counters per vendor; qwen usually closes well before


def _negotiate(inq: dict[str, Any], th: dict[str, Any], at: datetime) -> None:
    """Our side of the negotiation. The local model reads the conversation with this vendor and decides: counter (at what
    price, with which lever) or close. Its price is checked (only up from our last offer, below theirs, not insulting) and its
    wording checked (real numbers only); the fixed schedule below is only used when the model is off or its answer fails."""
    if brain.available() and _negotiate_llm(inq, th, at):
        return
    q = th["quotes"][-1]
    price = q["unit_price"]
    others = _comparable_offers(inq, th)
    best_other = min(others) if others else None
    r = th["buyer_rounds"]
    target = price * (1 - [0.10, 0.06, 0.03][min(r, 2)])
    if best_other and best_other < price:
        target = min(target, best_other * 0.99)
    target = round(max(target, price * 0.82, th.get("last_target", 0)), 2 if price < 100 else 0)  # never below our own last offer
    said_final = next((m.get("kind") for m in reversed(th["messages"]) if m["from"] == "vendor"), "") == "final_offer"
    if r >= MAX_BUYER_ROUNDS or (r > 0 and price <= th.get("last_target", 0) * (1.02 if said_final else 1.01)) or target >= price:
        th["status"] = "final"
        th["closed_by_us"] = True
        _bsay(inq, th, voice.buyer_close, {"price": price, "unit": inq["requirement"]["unit"].rstrip("s") or "unit"}, at, "message")
        return
    ask_freight = q["freight"] > 0.02 * q["subtotal"] and not th.get("asked_freight")
    th["asked_freight"] = th.get("asked_freight") or ask_freight
    # mention a competing offer only if it's real, and not in every single round
    comp = best_other if best_other and best_other < price and (r == 0 or th.get("cited") != best_other) else None
    if comp:
        th["cited"] = comp
    _bsay(inq, th, voice.buyer_counter, {"round": r, "price": price, "target": target, "competing": comp, "qty": inq["requirement"]["quantity"],
                                         "big": inq["requirement"]["quantity"] >= 500 or q["subtotal"] >= 300000,
                                         "unit": inq["requirement"]["unit"], "ask_freight": ask_freight}, at, "counter_offer",
          data={"target_unit_price": target, "ask_freight_included": ask_freight})
    th["buyer_rounds"] = r + 1
    th["last_target"] = target
    th["status"] = "negotiating"
    _ask_vendor(inq, th, {"type": "counter_offer", "rfq_id": inq["rfq"]["id"], "target_unit_price": target, "ask_freight_included": ask_freight}, at)


def _negotiate_llm(inq: dict[str, Any], th: dict[str, Any], at: datetime) -> bool:
    q = th["quotes"][-1]
    price = q["unit_price"]
    req = inq["requirement"]
    r = th["buyer_rounds"]
    opening = th.get("opening_unit_price", price)
    others = _comparable_offers(inq, th)
    best_other = min(others) if others else None
    ours = [m["data"]["target_unit_price"] for m in th["messages"] if m["from"] == "buyer" and (m.get("data") or {}).get("target_unit_price")]
    theirs = [x["unit_price"] for x in th["quotes"]]
    last_kind = next((m.get("kind") for m in reversed(th["messages"]) if m["from"] == "vendor"), "")
    facts = {
        "item": f"{req['quantity']:,} {req['unit']} of {req['label']} ({req.get('spec_text') or ''})",
        "their prices so far, per unit, oldest first": ", ".join(inr(x) for x in theirs),
        "their current price per unit": inr(price),
        "our offers so far, per unit": ", ".join(inr(x) for x in ours) or "none yet (this is our first reply)",
        "their last reply was": {"quotation": "their opening quotation", "revised_quotation": "a revised (lower) offer",
                                 "final_offer": "what they call their FINAL / best price"}.get(last_kind, last_kind),
        "freight": "included in the price" if q["freight_included"] else f"charged extra: {inr(q['freight'])} for the whole order",
        "we already asked them to include freight": "yes" if th.get("asked_freight") else "no",
        "their answer on freight": (None if not th.get("asked_freight") else "they now include freight (settled, don't ask again)" if q["freight_included"]
                                    else f"they agreed to share it; now {inr(q['freight'])} (settled, don't ask again)" if q["freight"] < th["quotes"][0]["freight"] - 1
                                    else "they did not agree to include it"),
        "you are": f"{_people(inq, th['vendor_id'])[0].name} (buyer); you are writing TO {_people(inq, th['vendor_id'])[1].name} of {th['vendor_name']}",
        "lowest competing offer (real, from another supplier)": inr(best_other) if best_other and best_other < price else None,
        "order value at their price, before GST": inr(q["subtotal"]),
        "payment terms they quoted": q.get("payment_terms") + (" (improved during negotiation)" if q.get("payment_terms") != th["quotes"][0].get("payment_terms") else ""),
        "warranty": f"{q.get('warranty_months')} months" + (" (extended during negotiation)" if q.get("warranty_months", 0) > th["quotes"][0].get("warranty_months", 0) else ""),
        "rounds we have countered so far": r,
        "unit of sale": req["unit"].rstrip("s") or "unit",
        "volume": f"{req['quantity']:,} {req['unit']}" + (" (a bulk order)" if req["quantity"] >= 10 and (req["unit"] not in ("units", "pcs", "nos") or req["quantity"] >= 500
                                                                                                        or q["subtotal"] >= 300000) else ""),
        "refusals after their final": max(0, th.get("refusals_after_final", -1)) if th.get("refusals_after_final") is not None else "they haven't said final",
    }
    conv = [{"role": m["from"], "text": m["text"]} for m in th["messages"] if m["from"] in ("buyer", "vendor")]
    mv = brain.negotiate(facts, conv, ORG, NEGOTIATION_CAP, me=_people(inq, th["vendor_id"])[0].first)
    if not mv:
        return False
    target = mv.get("target_unit_price")
    floor_ok = max(opening * 0.8, (ours[-1] if ours else 0))
    if mv["decision"] == "counter" and last_kind == "final_offer" and ours and price <= ours[-1] * 1.02:
        mv = {**mv, "decision": "close", "message": None,
              "reason": f"their final {inr(price)} is within 2% of our last offer {inr(ours[-1])}: accept it rather than squeeze further"}
    if mv["decision"] == "counter" and (r >= NEGOTIATION_CAP or not target or not (floor_ok <= target < price)
                                         or (ours and price <= ours[-1] * 1.01)):
        if r >= NEGOTIATION_CAP or (ours and price <= ours[-1] * 1.01) or (target and target >= price):
            why = (f"stopped after {r} rounds" if r >= NEGOTIATION_CAP else
                   f"they're at {inr(price)}, within 1% of our last offer {inr(ours[-1])}: not worth another round" if ours and price <= ours[-1] * 1.01 else
                   "nothing lower to ask for")
            mv = {**mv, "decision": "close", "message": None, "reason": why}  # nothing left to ask for: take their price as their best
        else:
            return False  # an unusable price: use the fixed schedule this round
    me, them = _people(inq, th["vendor_id"])
    rr = voice.rng_for(inq["id"], th["vendor_id"], "llm-neg", len(th["messages"]))
    reason = re.sub(r"\s+", " ", str(mv.get("reason") or "")).strip()[:200]
    if mv["decision"] == "close":
        th["status"] = "final"
        th["closed_by_us"] = True
        body = mv.get("message") if mv.get("message") and not set(brain._nums(mv["message"])) - set(brain._nums(f"{price} {price:,.0f} {inr(price)}")) \
            and not brain.SHOPPING.search(mv["message"]) else None
        unit_s = req["unit"].rstrip("s") or "unit"
        if body and unit_s != "unit":
            body = re.sub(r"\bper unit\b", f"per {unit_s}", re.sub(r"/unit\b", f"/{unit_s}", body))
        if body:
            _say(th, "buyer", voice._wrap(body, me, them, rr), at, kind="message", data={"decision": "close", "reason": reason, "by": "qwen"})
        else:
            _bsay(inq, th, voice.buyer_close, {"price": price, "unit": inq["requirement"]["unit"].rstrip("s") or "unit"}, at, "message", data={"decision": "close", "reason": reason})
        _timeline(inq, f"Negotiation with {th['vendor_name']} closed at {inr(price)}/unit" + (f" ({reason})" if reason else ""), at)
        return True
    target = round(target, 2 if price < 100 else 0)
    ask_freight = bool(mv.get("ask_freight")) and not q["freight_included"] and not th.get("asked_freight")
    th["asked_freight"] = th.get("asked_freight") or ask_freight
    if mv.get("message"):  # the greeting is added when it's wrapped: drop the model's own "Sneha," at the start
        mv["message"] = re.sub(rf"^\s*(?:dear\s+|hi\s+|hello\s+)?{re.escape(them.first)}\s*(?:ji)?\s*[,!.:-]\s*", "", mv["message"], flags=re.I)
        mv["message"] = mv["message"][:1].upper() + mv["message"][1:]
    unit_s = req["unit"].rstrip("s") or "unit"
    if mv.get("message") and unit_s != "unit":
        mv["message"] = re.sub(r"\bper unit\b", f"per {unit_s}", re.sub(r"/unit\b", f"/{unit_s}", mv["message"]))
    data = {"target_unit_price": target, "ask_freight_included": ask_freight, "reason": reason, "by": "qwen" if mv.get("message") else "template"}
    if mv.get("message") and (str(int(target)) in brain._nums(mv["message"]) or f"{target:,.0f}".replace(",", "") in brain._nums(mv["message"])):
        _say(th, "buyer", voice._wrap(mv["message"], me, them, rr), at, kind="counter_offer", data=data)
    else:
        comp = best_other if best_other and best_other < price else None
        _bsay(inq, th, voice.buyer_counter, {"round": r, "price": price, "target": target, "competing": comp, "qty": req["quantity"],
                                             "big": req["quantity"] >= 500 or q["subtotal"] >= 300000, "unit": req["unit"], "ask_freight": ask_freight},
              at, "counter_offer", data=data)
    th["buyer_rounds"] = r + 1
    th["last_target"] = target
    th["status"] = "negotiating"
    _timeline(inq, f"Countered {th['vendor_name']} at {inr(target)}/unit (they're at {inr(price)})" + (f": {reason}" if reason else ""), at)
    _ask_vendor(inq, th, {"type": "counter_offer", "rfq_id": inq["rfq"]["id"], "target_unit_price": target, "ask_freight_included": ask_freight}, at)
    return True


def _on_rfq_deadline(inq: dict[str, Any], at: datetime) -> None:
    late = [th for th in inq["threads"].values() if th["status"] == "rfq_sent"]
    for th in late:
        th["status"] = "no_response"
        _say(th, "system", f"No quotation received by the due date ({_date(inq['rfq']['response_due'])}).", at, kind="system")
    if late:
        _timeline(inq, f"{len(late)} vendor(s) did not respond by the due date", at)
    _maybe_plan(inq, at)


def _maybe_plan(inq: dict[str, Any], at: datetime) -> None:
    if inq["status"] not in ("rfq_sent", "requery"):
        return
    ths = list(inq["threads"].values())
    waiting = [th for th in ths if th["status"] in ("rfq_sent", "quoted", "negotiating") or th.get("capacity_pending")]
    if waiting:
        return
    _plan(inq, at)


# ═════════════════════════════ planning (single or split order) ═════════════════════════════

def _negotiation_summary(inq: dict[str, Any]) -> str:
    """Every vendor's final price after negotiation, so the user sees the outcome without reading each conversation."""
    unit_s = inq["requirement"]["unit"].rstrip("s") or "unit"
    rows = []
    for th in sorted(inq["threads"].values(), key=lambda x: x["quotes"][-1]["unit_price"] if x["quotes"] else 1e18):
        if not th["quotes"]:
            rows.append(f"| {th['vendor_name']} | – | – | {'declined' if th['status'] == 'declined' else 'no quotation'} |")
            continue
        q0, q = th["quotes"][0], th["quotes"][-1]
        last_v = next((m.get("kind") for m in reversed(th["messages"]) if m["from"] == "vendor"), "")
        how = ("agreed to our offer" if last_v == "accept" else "their final price" if last_v == "final_offer" or th.get("refusals_after_final", -1) >= 0
               else "still negotiating" if th["status"] == "negotiating" else "best offer")
        cut = q0["unit_price"] - q["unit_price"]
        rows.append(f"| {th['vendor_name']} | {inr(q0['unit_price'])} | **{inr(q['unit_price'])}**" + (f" (−{inr(cut).replace('.00', '')})" if cut > 0 else "")
                    + f" | {how}, {th['buyer_rounds']} round{'s' if th['buyer_rounds'] != 1 else ''}"
                    + (", freight included" if q["freight_included"] else f", freight {inr(q['freight'])}") + " |")
    return (f"**Final prices after negotiation** (per {unit_s}, before GST):\n\n| Vendor | Opening | Final | Outcome |\n|---|---|---|---|\n"
            + "\n".join(rows))


def _plan(inq: dict[str, Any], at: datetime, forced: bool = False) -> None:
    req = inq["requirement"]
    qty = req["quantity"]
    rows = []
    for th in inq["threads"].values():
        if not th["quotes"] or th["status"] in ("declined", "no_response", "not_selected"):
            continue
        q = th["quotes"][-1]
        lst = _listing(th["vendor_id"], q["sku"])
        tr = vendor_trust(th["vendor_id"], at)
        rows.append({"th": th, "q": q, "cap": int(q.get("qty_by_required_date") or 0), "trust": tr, "weight": lst["unit_weight_kg"]})
    if not rows:
        inq["status"] = "evaluating"
        post(inq["user"], f"No usable quotations for **{inq['title']}** yet. Every vendor declined or didn't respond.", inquiry_id=inq["id"], at=at, proactive=True)
        return

    def unit_landed(r, n):
        if n <= 0:
            return float("inf")
        fr = 0 if r["q"]["freight_included"] else db.freight(n * r["weight"], r["q"]["distance_km"] or 1)["cost"]
        return r["q"]["unit_price"] + fr / n

    for r in rows:
        risk = max(0, (75 - r["trust"]["score"]) / 100 * 0.10)  # up to ~7% penalty for lower-trust vendors
        missed = [p for p in r["q"].get("preferences") or [] if not p["can_meet"]]
        r["effective"] = unit_landed(r, max(1, min(r["cap"], qty))) * (1 + risk + 0.03 * len(missed))  # a preference is a tie-breaker, not a must
    rows.sort(key=lambda r: r["effective"])
    remaining = qty
    alloc = []
    for r in rows:
        if remaining <= 0 or r["cap"] <= 0:
            continue
        n = min(r["cap"], remaining)
        if n < max(1, int(qty * 0.01)) and remaining > n:
            continue  # avoid adding a vendor for a token quantity
        alloc.append((r, n))
        remaining -= n
    allocations = []
    for r, n in alloc:
        q = r["q"]
        sub = q["unit_price"] * n
        gst = sub * q["gst_pct"] / 100
        fr = 0 if q["freight_included"] else db.freight(n * r["weight"], q["distance_km"] or 1)["cost"]
        allocations.append({
            "vendor_id": r["th"]["vendor_id"], "vendor_name": r["th"]["vendor_name"], "city": r["th"]["city"],
            "sku": q["sku"], "product": q["product"], "quantity": n, "unit_price": q["unit_price"],
            "opening_unit_price": r["th"].get("opening_unit_price", q["unit_price"]), "subtotal": round(sub),
            "gst_pct": q["gst_pct"], "gst": round(gst), "freight": round(fr), "freight_included": q["freight_included"],
            "total": round(sub + gst + fr), "deliver_by": req["required_by"], "payment_terms": q["payment_terms"],
            "warranty_months": q["warranty_months"], "trust_level": r["trust"]["level"], "trust_score": r["trust"]["score"],
            "preferences": q.get("preferences") or [],
        })
    full_options = sorted(
        ({"vendor_id": r["th"]["vendor_id"], "vendor_name": r["th"]["vendor_name"], "type": db.vendor_private(r["th"]["vendor_id"])["type"],
          "full_qty_date": r["q"].get("full_qty_date"), "unit_price": r["q"]["unit_price"]} for r in rows if r["q"].get("full_qty_date")),
        key=lambda x: x["full_qty_date"])[:3]
    covered = qty - max(0, remaining)
    totals = {k: sum(a[k] for a in allocations) for k in ("quantity", "subtotal", "gst", "freight", "total")}
    savings = round(sum((a["opening_unit_price"] - a["unit_price"]) * a["quantity"] for a in allocations))
    single = next((r for r in rows if r["cap"] >= qty), None)
    inq["plan"] = {"created_at": _iso(at), "required_by": req["required_by"], "allocations": allocations, "totals": totals,
                   "shortfall": max(0, remaining), "covered": covered, "full_qty_options": full_options,
                   "savings_vs_opening": savings, "single_vendor_possible": bool(single),
                   "considered": len(rows), "provisional": forced and any(th["status"] in ("rfq_sent", "quoted", "negotiating") for th in inq["threads"].values())}
    _timeline(inq, f"Plan ready: {len(allocations)} vendor(s), {covered:,} of {qty:,} by {_date(req['required_by'])}", at)
    if not allocations:
        inq["status"] = "evaluating"
        opt = full_options[0] if full_options else None
        post(inq["user"], f"None of the {len(rows)} vendors can deliver any **{inq['title']}** by **{_date(req['required_by'])}**."
             + (f" The earliest full supply is **{opt['vendor_name']}** by **{_date(opt['full_qty_date'])}**." if opt else "")
             + "\n\nWhat deadline can you work with? Tell me (e.g. \"deadline 3 months\") and I'll ask every vendor what they can deliver by then.",
             card={"type": "plan", "data": inq["plan"]}, inquiry_id=inq["id"], at=at, proactive=True)
        return
    inq["status"] = "awaiting_order_approval"
    gate = _open_gate(inq, "place_order", at, {"plan_created_at": inq["plan"]["created_at"]})
    by = _date(req["required_by"])
    if remaining > 0:
        opt = full_options[0] if full_options else None
        head = (f"**No vendor can supply all {qty:,} by {by}.** Even combined, the vendors can deliver **{covered:,}** by then "
                f"(short by {remaining:,}).")
        if opt:
            head += f" {opt['vendor_name']} ({opt['type']}) says it can supply the full {qty:,} by **{_date(opt['full_qty_date'])}**."
        head += ("\n\nYou can order the available quantity now (split below), or tell me a later deadline and I'll ask every vendor "
                 "how much they can deliver by then.")
    elif len(allocations) > 1:
        head = (f"No single vendor can deliver all {qty:,} by {by}, so I've split the order across **{len(allocations)} vendors**, "
                "cheapest landed cost first, weighted for trust.")
    else:
        head = f"Best option: **{allocations[0]['vendor_name']}** can supply all {qty:,} by {by}."
    for a in allocations:
        for p in a["preferences"]:
            head += f"\n- {a['vendor_name']}: {p['wish']} " + ("✓ available" if p["can_meet"] else "**not available** (preferred, not required)")
    head += "\n\n" + _negotiation_summary(inq)
    if (bl := _budget_line(inq, totals["total"])):
        head += "\n\n" + bl
    head += f"\n\nNegotiation saved **{inr(savings)}** against the opening quotations. Shall I place the order?"
    if inq["plan"]["provisional"]:
        head = "Some vendors are still negotiating, so this plan is **provisional**.\n\n" + head
    post(inq["user"], head, card={"type": "plan", "data": inq["plan"]}, inquiry_id=inq["id"], gate_id=gate["id"], at=at, proactive=True)


def _budget_line(inq: dict[str, Any], po_total: float) -> str:
    """What this order does to the site budget: project-file spend plus POs already placed through KayaAI. Figures only from records."""
    p = projects.get(inq.get("project_id") or (inq.get("draft") or {}).get("site"))
    if not p or not p.get("budget_inr"):
        return ""
    ours = sum(o["total"] for o in project_orders(p["id"])[1])
    left = p["budget_inr"] - p.get("spent_inr", 0) - ours
    after = left - po_total
    line = (f"**Budget, {p['short']}:** this order {_rs(po_total)}; {_rs(left)} of the {_rs(p['budget_inr'])} budget is left "
            f"(project-file spend {_rs(p.get('spent_inr', 0))}" + (f" + {_rs(ours)} in KayaAI orders" if ours else "") + ").")
    if after < 0:
        return line + f" **This order would take the site {_rs(-after)} over budget**: check with the project manager before approving."
    if after < 0.1 * p["budget_inr"]:
        return line + f" After it, only {_rs(after)} ({round(100 * after / p['budget_inr'])}%) remains."
    return line


def _change_deadline(inq: dict[str, Any], new: datetime, t: datetime) -> None:
    if new < t + timedelta(days=2):
        post(inq["user"], "That deadline is too close. Give me a date at least 2 days away.", inquiry_id=inq["id"], at=t)
        return
    inq["requirement"]["required_by"] = _iso(new)
    inq["draft"]["deadline"] = _iso(new)
    if inq.get("gate") and inq["gates"][inq["gate"]]["status"] == "pending":
        inq["gates"][inq["gate"]]["status"] = "superseded"
    asked = []
    for th in inq["threads"].values():
        if th["quotes"] and th["status"] in ("final", "negotiating", "quoted"):
            th["capacity_pending"] = True
            _bsay(inq, th, voice.buyer_capacity, {"date": _iso(new)}, t, "capacity_query")
            _ask_vendor(inq, th, {"type": "capacity_query", "rfq_id": inq["rfq"]["id"], "required_by": _iso(new)}, t)
            asked.append(th["vendor_name"])
    inq["status"] = "requery"
    _timeline(inq, f"Deadline changed to {_date(_iso(new))}; asked {len(asked)} vendors for capacity", t)
    post(inq["user"], f"New deadline **{_date(_iso(new))}**. I'm asking the {len(asked)} vendors with offers how much each can deliver by then. "
         "I'll come back with a revised plan.", inquiry_id=inq["id"], at=t)


# ═════════════════════════════ orders & delivery follow-up ═════════════════════════════

def _place_orders(inq: dict[str, Any], t: datetime) -> None:
    plan = inq["plan"]
    placed = []
    chosen = {a["vendor_id"] for a in plan["allocations"]}
    for a in plan["allocations"]:
        th = inq["threads"][a["vendor_id"]]
        po_id = f"PO-{t.year}-{_seq('po')}"
        order = {
            "id": po_id, "inquiry_id": inq["id"], "user": inq["user"], "vendor_id": a["vendor_id"], "vendor_name": a["vendor_name"],
            "vendor_city": a["city"], "product": a["product"], "sku": a["sku"], "quantity": a["quantity"], "unit": inq["requirement"]["unit"],
            "unit_price": a["unit_price"], "subtotal": a["subtotal"], "gst_pct": a["gst_pct"], "gst": a["gst"], "freight": a["freight"],
            "total": a["total"], "required_by": a["deliver_by"], "deliver_to": inq["rfq"]["deliver_to"], "payment_terms": a["payment_terms"],
            "placed_at": _iso(t), "placed_by": inq["gates"][inq["gate"]].get("decided_by"), "status": "placed", "stage": "placed",
            "promised": None, "eta": None, "checkins": [], "alerts": [], "delivered_at": None, "damaged": 0, "hidden": None,
        }
        state()["orders"][po_id] = order
        inq["order_ids"].append(po_id)
        th["status"] = "ordered"
        _bsay(inq, th, voice.buyer_po, {"po_id": po_id, "qty": a["quantity"], "unit": order["unit"], "price": a["unit_price"], "gst": a["gst_pct"],
                                        "freight_text": "included" if a["freight_included"] else inr(a["freight"]), "city": order["deliver_to"],
                                        "by": a["deliver_by"], "item": a["product"],
                                        "agreed": [p["wish"] for p in a.get("preferences") or [] if p["can_meet"]]}, t, "purchase_order")
        _ask_vendor(inq, th, {"type": "purchase_order", "po_id": po_id, "quantity": a["quantity"], "unit_price": a["unit_price"],
                              "destination_city": inq["requirement"]["destination"]["city"]}, t, order_id=po_id)
        placed.append(order)
    for vid, th in inq["threads"].items():
        if vid not in chosen and th["status"] in ("final", "negotiating", "quoted"):
            th["status"] = "not_selected"
            _bsay(inq, th, voice.buyer_not_selected, None, t, "message")
    inq["status"] = "ordered"
    _timeline(inq, f"{len(placed)} purchase order(s) placed", t)
    post(inq["user"], f"Placed **{len(placed)} purchase order{'s' if len(placed) != 1 else ''}** for {inq['title']}. "
         "Each vendor agent will acknowledge with a committed date. I'll check on every delivery myself and tell you if anything slips.",
         card={"type": "orders", "data": [view_order(o) for o in placed]}, inquiry_id=inq["id"], at=t)


def _on_order_reply(o: dict[str, Any], reply: dict[str, Any], at: datetime) -> None:
    inq = state()["inquiries"][o["inquiry_id"]]
    th = inq["threads"][o["vendor_id"]]
    _vsay(th, reply, at, reply["data"]["type"], reply["data"])
    data = reply["data"]
    if data["type"] == "order_ack":
        o.update(status="confirmed", promised=data["promised"], eta=data["promised"], hidden=reply.get("hidden"))
        stage = _stage_from_conversation(o, inq, th, {**data, "stage": "confirmed", "eta": data["promised"]}, reply["text"], at)
        o["checkins"].append({"at": _iso(at), "stage": stage, "eta": data["promised"], "text": reply["text"]})
        _schedule(at + timedelta(days=1), "delivery_checkin", order_id=o["id"])
        h = reply.get("hidden")
        if h and not th.get("manual"):
            # a real supplier writes on its own when the truck leaves and when it reaches site (most of them, anyway)
            r = voice.rng_for(o["id"], "notices")
            if r.random() < 0.85:
                _schedule(_dt(h["dispatch"]) + timedelta(hours=r.randint(1, 8)), "vendor_notice", order_id=o["id"])
            _schedule(_dt(h["actual"]) + timedelta(hours=r.randint(1, 6)), "vendor_notice", order_id=o["id"])
    elif data["type"] == "delivery_status":
        _on_delivery_status(o, inq, data, reply["text"], at)
    elif data["type"] == "complaint_reply":
        _on_complaint_reply(o, inq, data, at)


STAGE_LABEL = {"placed": "Placed", "confirmed": "Confirmed", "in_production": "In production", "in_transit": "In transit", "delivered": "Delivered"}


def _stage_from_conversation(o: dict[str, Any], inq: dict[str, Any], th: dict[str, Any], data: dict[str, Any], text: str, at: datetime) -> str:
    """An order's stage changes only through the conversation: the vendor's message has to state the new stage in words
    ("dispatched on 22 Jan"), and we reply to acknowledge it before the tag moves. A message that doesn't say (\"on track
    for 11 Feb\") changes nothing, and the next check-in asks them plainly. Stages never move backwards."""
    cur = o.get("stage") or "placed"
    said = data.get("stage") if data.get("by_person") else brain.stage_said(text)  # a person in the portal picks the stage themselves
    rank = brain.STAGES.index
    if not said or said not in brain.STAGES or rank(said) <= rank(cur):
        if not said and data.get("stage") in brain.STAGES and rank(data["stage"]) > rank(cur):
            o["stage_unclear"] = True
        return cur
    ack_at = at + timedelta(minutes=15)
    _bsay(inq, th, voice.buyer_stage_ack, {"po_id": o["id"], "stage": said, "eta": data.get("eta") or o.get("eta") or o.get("promised")},
          ack_at, "stage_ack", seed=said)
    o["stage"], o["stage_unclear"] = said, False
    excerpt = re.sub(r"\s+", " ", text).strip()
    o["stage_basis"] = {"stage": said, "vendor_said_at": _iso(at), "said": excerpt[:200], "acknowledged_at": _iso(ack_at)}
    _timeline(inq, f"{o['id']}: {STAGE_LABEL[said].lower()}, as {o['vendor_name']} told us (acknowledged)", at)
    return said


def _vendor_notice(o: dict[str, Any], at: datetime) -> None:
    """The vendor writes first: dispatch details, or that the material has reached site."""
    if o["status"] == "delivered" or not o.get("hidden"):
        return
    inq = state()["inquiries"][o["inquiry_id"]]
    th = inq["threads"][o["vendor_id"]]
    if th.get("manual"):
        return
    reply = _agent(o["vendor_id"]).handle(_vmsg(inq, {"type": "delivery_status_query", "po_id": o["id"], "hidden": o["hidden"],
                                                      "extra_raised": bool(o.get("extra_demand"))}), th["private"], at)
    if reply and brain.STAGES.index(reply["data"]["stage"]) > brain.STAGES.index(o.get("stage") or "placed"):
        reply["data"]["proactive"] = True
        _on_order_reply(o, reply, at)


def _delivery_checkin(o: dict[str, Any], at: datetime) -> None:
    if o["status"] == "delivered":
        return
    inq = state()["inquiries"][o["inquiry_id"]]
    th = inq["threads"][o["vendor_id"]]
    if th.get("manual") and (th.get("awaiting") or {}).get("type") == "delivery_status_query":
        return  # already asked the person running this vendor; waiting for their update
    _bsay(inq, th, voice.buyer_stage_question if o.get("stage_unclear") else voice.buyer_status, {"po_id": o["id"]}, at,
          "delivery_status_query", seed=_iso(at))
    _ask_vendor(inq, th, {"type": "delivery_status_query", "po_id": o["id"], "hidden": o["hidden"],
                          "extra_raised": bool(o.get("extra_demand"))}, at, order_id=o["id"])


def _on_delivery_status(o, inq, data, text, at):
    if o["status"] == "delivered":
        return  # a second "it's delivered" (their own notice and the answer to our check-in crossed): the first one stands
    stage = _stage_from_conversation(o, inq, inq["threads"][o["vendor_id"]], data, text, at)
    o["eta"] = data["eta"]
    o["checkins"].append({"at": _iso(at), "stage": stage, "eta": data["eta"], "text": text, "proactive": bool(data.get("proactive"))})
    promised = _dt(o["promised"])
    if (dem := data.get("extra_demand")) and not o.get("extra_demand"):
        # asking for more than the PO after the order: refuse (the PO price is binding), tell the user, remember it
        o["extra_demand"] = {**dem, "at": _iso(at), "refused": True}
        th = inq["threads"][o["vendor_id"]]
        _bsay(inq, th, voice.buyer_refuse_extra, {"po_id": o["id"], "per_unit": dem["per_unit"]}, at + timedelta(minutes=20), "message")
        o["alerts"].append({"at": _iso(at), "text": f"Asked {inr(dem['total'])} more than the PO"})
        post(o["user"], f"⚠ **{o['vendor_name']}** is asking for **{inr(dem['per_unit'])} more per unit** ({dem['pct']}%, "
             f"{inr(dem['total'])} in total) on **{o['id']}**, after the PO was agreed. I've replied that the PO price stands; "
             "nothing extra will be paid without your approval. This will count against their rating when the order closes.",
             inquiry_id=inq["id"], at=at, proactive=True)
    if stage == "delivered":
        o.update(status="delivered", delivered_at=data.get("delivered_at") or _iso(at), damaged=data.get("damaged") or 0)
        delay = (_dt(o["delivered_at"]).date() - promised.date()).days
        after_deadline = _dt(o["delivered_at"]).date() > _dt(o["required_by"]).date()
        before = vendor_trust(o["vendor_id"], at)
        h = {
            "order_ref": o["id"], "placed": o["placed_at"][:10], "product": o["product"], "qty": o["quantity"],
            "promised": o["promised"][:10], "delivered": o["delivered_at"][:10], "delay_days": max(0, delay),
            "early_days": max(0, -delay), "required_by": o["required_by"][:10], "after_deadline": after_deadline,
            "extra_money": (o.get("extra_demand") or {}).get("total"),
            "issue": f"{o['damaged']} units damaged in transit" if o["damaged"] else None, "source": "KayaAI order",
        }
        state()["history_overlay"].setdefault(o["vendor_id"], []).append(h)
        after = vendor_trust(o["vendor_id"], at)
        change = _log_rating(o, h, before, after, at)
        when = (f", {-delay} day{'s' if delay < -1 else ''} **before** the committed {_date(o['promised'])}" if delay < 0 else
                f", {delay} days after the committed {_date(o['promised'])}" if delay > 0 else " on time")
        post(o["user"], f"**{o['id']}** delivered: {o['quantity']:,} {o['unit']} from {o['vendor_name']}{when}."
             + (" That is **after your required date**." if after_deadline else "")
             + (f" {o['damaged']} units reported damaged; the vendor is replacing them." if o["damaged"] else "") + " " + change,
             card={"type": "delivery", "data": [view_order(o)]}, inquiry_id=inq["id"], at=at, proactive=True)
        if all(state()["orders"][x]["status"] == "delivered" for x in inq["order_ids"]):
            inq["status"] = "completed"
            _timeline(inq, "All orders delivered", at)
        return
    eta = _dt(data["eta"])
    if eta.date() > promised.date() and o.get("alerted_eta") != eta.date().isoformat():
        o["alerted_eta"] = eta.date().isoformat()
        o["alerts"].append({"at": _iso(at), "text": f"ETA moved to {_date(data['eta'])}"})
        post(o["user"], f"⚠ **{o['id']}** from {o['vendor_name']} is running late: now expected **{_date(data['eta'])}**, "
             f"{(eta.date() - promised.date()).days} days after the committed {_date(o['promised'])}. "
             f"Required on site by {_date(o['required_by'])}.",
             card={"type": "delivery", "data": [view_order(o)]}, inquiry_id=inq["id"], at=at, proactive=True)
    fc = predict_eta(o, at)
    if fc and fc["late_for_site"] and o.get("alerted_forecast") != fc["date"] and eta.date() <= _dt(o["required_by"]).date():
        o["alerted_forecast"] = fc["date"]
        o["alerts"].append({"at": _iso(at), "text": f"Our forecast {_date(fc['date'])} is after the required date"})
        post(o["user"], f"Heads-up on **{o['id']}** from {o['vendor_name']}: they still say **{_date(fc['vendor_says'])}**, but my forecast is "
             f"**{_date(fc['date'])}** ({fc['confidence']} confidence), after your required date of {_date(o['required_by'])}.\n\n"
             + "\n".join(f"- {r}" for r in fc["reasons"]) + "\n\nI'll keep checking with them.",
             card={"type": "delivery", "data": [view_order(o, at)]}, inquiry_id=inq["id"], at=at, proactive=True)
    # keep talking to them: every couple of days, daily in the last 5 days before their date, and after it until it arrives
    nxt = at + timedelta(days=1 if (eta - at).days <= 5 else 2.5)
    if at < promised <= nxt:
        nxt = promised + timedelta(hours=6)
    _schedule(nxt, "delivery_checkin", order_id=o["id"])


def _log_rating(o: dict[str, Any], h: dict[str, Any], before: dict[str, Any], after: dict[str, Any], at: datetime) -> str:
    """Ratings are not static: every delivered order moves the vendor's rating and trust score, and the change is kept."""
    from procureai.market.trust import order_note
    d_r = round(after["vendor_rating"] - before["vendor_rating"], 1)
    d_s = after["score"] - before["score"]
    state().setdefault("rating_log", {}).setdefault(o["vendor_id"], []).append({
        "at": _iso(at), "order_ref": o["id"], "reason": order_note(h), "rating_before": before["vendor_rating"], "rating_after": after["vendor_rating"],
        "score_before": before["score"], "score_after": after["score"], "level_after": after["level"]})
    arrow = "▲" if d_r > 0 or (d_r == 0 and d_s > 0) else "▼" if d_r < 0 or d_s < 0 else "■"
    return (f"{arrow} {o['vendor_name']}: rating {before['vendor_rating']:.1f} → **{after['vendor_rating']:.1f}**/5, trust {before['score']} → "
            f"**{after['score']}** ({order_note(h)}).")


# ═════════════════════════════ answers ═════════════════════════════

def _answer(user: str, it: str, text: str) -> None:
    t = now()
    if it != "thread" and parse.THREAD_WORDS.search(text) and parse.find_vendor(text):
        it = "thread"  # asking to see what was said with a named vendor
    if it == "status" and re.search(r"\b(deliver\w*|dispatch\w*|eta|arriv\w*|reach\w*|predict\w*|forecast|shipment|in transit)\b", text, re.I) \
            and any(o["user"] == user for o in state()["orders"].values()):
        it = "delivery"  # "status of the chair delivery" is about the delivery, not the RFQ
    if it == "delivery" and parse.find_vendor(text):
        v = parse.find_vendor(text)
        mine = [o for o in state()["orders"].values() if o["user"] == user and o["vendor_id"] == v["id"]]
        if mine:
            post(user, f"Delivery status of your order{'s' if len(mine) > 1 else ''} with **{v['name']}**.",
                 card={"type": "delivery", "data": [view_order(o, t) for o in mine]}, inquiry_id=mine[-1]["inquiry_id"], at=t)
            return
    if it == "trust":
        v = parse.find_vendor(text)
        if v:
            post(user, f"Here's what we know about **{v['name']}** ({v['city']}).", card={"type": "trust", "data": trust_card(v["id"], t)}, at=t)
            return
        inq = _find_inquiry(user, text, {"rfq_sent", "awaiting_order_approval", "evaluating", "requery", "ordered", "awaiting_rfq_approval"})
        if inq and inq["threads"]:
            rows = [{"vendor_id": vid, "vendor_name": th["vendor_name"], **{k: vendor_trust(vid, t)[k] for k in ("score", "level", "avg_rating", "on_time_rate", "orders_with_us")}}
                    for vid, th in inq["threads"].items()]
            post(user, f"Trust overview for the vendors on **{inq['title']}**. Ask \"how authentic is <vendor>\" for details.",
                 card={"type": "trust_table", "data": rows}, inquiry_id=inq["id"], at=t)
            return
        post(user, "Which vendor? For example: \"how authentic is " + db.vendors_private()[0]["name"].split()[0] + "\".", at=t)
        return
    if it == "thread":
        v = parse.find_vendor(text)
        on = sorted((i for i in state()["inquiries"].values() if i["user"] == user and v and v["id"] in i["threads"]),
                    key=lambda i: i["created_at"], reverse=True)
        if not v:
            names = sorted({th["vendor_name"] for i in state()["inquiries"].values() if i["user"] == user for th in i["threads"].values()})
            post(user, "Which vendor? " + (f"You've been in touch with {', '.join(names[:8])}." if names else "No vendor has been contacted yet."), at=t)
            return
        if not on:
            post(user, f"We haven't exchanged any messages with **{v['name']}** on your requests yet.", at=t)
            return
        inq = _find_inquiry(user, text) if len(on) > 1 else on[0]
        inq = inq if v["id"] in inq["threads"] else on[0]
        more = f" They're also on {', '.join(i['title'] for i in on if i is not inq)}." if len(on) > 1 else ""
        post(user, f"Full conversation with **{v['name']}** about {inq['title']}: RFQ, negotiation" +
             (", purchase order and delivery updates" if inq["threads"][v["id"]]["status"] == "ordered" else "") + f". You can also write to them yourself below.{more}",
             card={"type": "thread", "data": thread_view(inq, v["id"])}, inquiry_id=inq["id"], at=t)
        return
    if it == "delivery":
        inq = _find_inquiry(user, text, {"ordered", "completed"})
        if not inq:
            post(user, "No orders have been placed yet, so there's nothing in transit.", at=t)
            return
        rows = [view_order(state()["orders"][o], t) for o in inq["order_ids"]]
        lines = []
        for o in rows:
            fc = o.get("forecast")
            if not fc or fc["confidence"] == "delivered":
                lines.append(f"- **{o['vendor_name']}**: delivered {_date(o['delivered_at'])}." if o.get("delivered_at") else f"- **{o['vendor_name']}**: waiting for their confirmation.")
                continue
            lines.append(f"- **{o['vendor_name']}** says {_date(fc['vendor_says'])}; my forecast **{_date(fc['date'])}** "
                         f"(likely {_date(fc['earliest'])} to {_date(fc['latest'])}, {fc['confidence']} confidence)"
                         + (", **after your required date**" if fc["late_for_site"] else "") + ". " + " ".join(fc["reasons"]))
        post(user, f"Delivery status for **{inq['title']}**. I check with each vendor every couple of days, and daily in the last 5 days before delivery.\n\n"
             + "\n".join(lines), card={"type": "delivery", "data": rows}, inquiry_id=inq["id"], at=t)
        return
    if it == "status":
        inq = _find_inquiry(user, text)
        if not inq:
            post(user, "You don't have any requests yet. Tell me what you need to buy.", at=t)
            return
        if not inq["threads"]:
            post(user, f"**{inq['title']}** ({inq['id']}): {INQ_LABEL.get(inq['status'], inq['status'])}." +
                 (" Waiting for you to verify the RFQ above." if inq["status"] == "awaiting_rfq_approval" else ""), inquiry_id=inq["id"], at=t)
            return
        counts = {}
        for th in inq["threads"].values():
            counts[STATUS_LABEL[th["status"]]] = counts.get(STATUS_LABEL[th["status"]], 0) + 1
        post(user, f"**{inq['title']}** ({inq['rfq']['id']}, sent to {len(inq['threads'])} vendors): "
             + ", ".join(f"{n} {k.lower()}" for k, n in counts.items()) + ". Click a vendor to see our conversation and their quotation.",
             card={"type": "status", "data": {"inquiry_id": inq["id"]}}, inquiry_id=inq["id"], at=t)
        return
    post(user, "I can help you buy electrical equipment end to end. Try:\n\n"
         "**\"I want to order 1000 switch boards of 15V and 3A\"**: I'll ask for anything missing, then screen vendors, draft the RFQ and negotiate.\n\n"
         "**\"Status on 1000 switch boards\"**, **\"How authentic is <vendor>?\"**, **\"Show the quotation from <vendor>\"**, "
         "**\"Where are my deliveries?\"**, **\"Deadline 3 months\"**.", at=t)


# ═════════════════════════════ views (no private data) ═════════════════════════════

def trust_card(vid: str, t: Optional[datetime] = None) -> dict[str, Any]:
    pub = vendor_public(vid)
    tr = trust_report(pub, (t or now()).date())
    return {"vendor": {k: pub[k] for k in ("id", "name", "type", "city", "state", "established", "employees", "gst_verified",
                                           "certifications", "payment_terms", "flags", "blacklisted")},
            "trust": tr, "reviews": pub["reviews"][:5], "history": pub["history"][:6],
            "online": pub.get("online"), "public_rating": pub.get("public_rating"), "signals": pub.get("signals"), "public_stats": pub.get("public_stats"),
            "rating_log": state().get("rating_log", {}).get(vid, [])[-12:], "relationship": pub.get("relationship"),
            "references": pub.get("references") or []}


def view_thread_summary(inq: dict[str, Any], th: dict[str, Any]) -> dict[str, Any]:
    q = th["quotes"][-1] if th["quotes"] else None
    tr = vendor_trust(th["vendor_id"])
    return {"vendor_id": th["vendor_id"], "vendor_name": th["vendor_name"], "city": th["city"], "status": th["status"],
            "status_label": STATUS_LABEL[th["status"]], "trust_level": tr["level"], "trust_score": tr["score"],
            "opening_unit_price": th.get("opening_unit_price"), "unit_price": q["unit_price"] if q else None,
            "total": q["total"] if q else None, "freight": q["freight"] if q else None, "freight_included": q["freight_included"] if q else None,
            "qty_by_required_date": q.get("qty_by_required_date") if q else None, "full_qty_date": q.get("full_qty_date") if q else None,
            "messages": len(th["messages"]), "rounds": th["buyer_rounds"], "updated_at": th["updated_at"], "by_person": bool(th.get("manual"))}


def thread_view(inq: dict[str, Any], vid: str) -> dict[str, Any]:
    th = inq["threads"][vid]
    return {"inquiry_id": inq["id"], "title": inq["title"], **view_thread_summary(inq, th),
            "messages": th["messages"], "quotes": th["quotes"], "latest_quote": th["quotes"][-1] if th["quotes"] else None,
            "orders": [view_order(state()["orders"][o]) for o in inq["order_ids"] if state()["orders"][o]["vendor_id"] == vid]}


DELETABLE = {"collecting", "choosing_sources", "awaiting_rfq_approval", "no_match", "cancelled"}


def deletable(inq: dict[str, Any]) -> bool:
    """An incomplete request that never reached a vendor: no RFQ sent, no vendor threads, no orders and no search still running.
    Anything a vendor has seen stays on record (cancel it instead)."""
    return (inq["status"] in DELETABLE and not inq["threads"] and not inq["order_ids"]
            and not (inq.get("rfq") or {}).get("sent_at") and not ((inq.get("sourcing") or {}).get("pending")))


def delete_inquiries(actor: dict[str, Any], ids: list[str]) -> dict[str, Any]:
    """Remove incomplete requests. The owner can delete their own; a procurement manager or admin can delete anyone's."""
    with LOCK:
        inqs = state()["inquiries"]
        done, skipped = [], []
        for iid in ids:
            inq = inqs.get(iid)
            if not inq:
                skipped.append({"id": iid, "reason": "not found"})
            elif inq["user"] != actor["email"] and actor.get("role") not in APPROVER_ROLES | {"admin"}:
                skipped.append({"id": iid, "reason": "not yours"})
            elif not deletable(inq):
                skipped.append({"id": iid, "reason": f"{INQ_LABEL.get(inq['status'], inq['status'])}: already sent to vendors or in progress"})
            else:
                del inqs[iid]
                done.append(iid)
        if done:
            gone = set(done)
            state()["events"] = [e for e in state()["events"] if e.get("inquiry_id") not in gone]
            save()
        return {"deleted": done, "skipped": skipped}


def view_inquiry(inq: dict[str, Any], full: bool = True) -> dict[str, Any]:
    pending = inq["gates"].get(inq["gate"]) if inq.get("gate") else None
    out = {"id": inq["id"], "title": inq.get("title") or _title(inq["draft"]), "status": inq["status"],
           "status_label": INQ_LABEL.get(inq["status"], inq["status"]), "created_at": inq["created_at"], "created_by": inq["created_by"]["name"],
           "requirement": inq.get("requirement"), "draft": {k: v for k, v in inq["draft"].items() if k != "raw"},
           "rfq": inq["rfq"], "pending_gate": pending if pending and pending["status"] == "pending" else None,
           "vendor_counts": {}, "order_ids": inq["order_ids"], "deletable": deletable(inq)}
    for th in inq["threads"].values():
        out["vendor_counts"][th["status"]] = out["vendor_counts"].get(th["status"], 0) + 1
    if full:
        out.update(vendors=[view_thread_summary(inq, th) for th in inq["threads"].values()], plan=inq["plan"],
                   orders=[view_order(state()["orders"][o]) for o in inq["order_ids"]], timeline=inq["timeline"],
                   candidates=inq["candidates"], gates=list(inq["gates"].values()))
    return out


def view_order(o: dict[str, Any], t: Optional[datetime] = None) -> dict[str, Any]:
    out = {k: v for k, v in o.items() if k != "hidden"}
    try:
        out["forecast"] = predict_eta(o, t)
    except Exception as e:  # a forecast must never break the order view
        log.warning("forecast failed for %s: %s", o.get("id"), e)
        out["forecast"] = None
    return out


def predict_eta(o: dict[str, Any], t: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """Our own estimate of when the goods arrive, which can differ from the date the vendor states. Built only from what we
    know: the vendor's stated date, the distance and transit time, its past deliveries (late, on time or early), how the
    order is progressing (not yet dispatched with too few days left for the trip), how often their date has moved, and
    how long they've been quiet. The vendor's hidden actual date is never used."""
    t = t or now()
    if o.get("status") == "delivered" and o.get("delivered_at"):
        return {"date": o["delivered_at"][:10], "earliest": o["delivered_at"][:10], "latest": o["delivered_at"][:10],
                "confidence": "delivered", "vendor_says": (o.get("eta") or o.get("promised") or "")[:10], "reasons": ["Delivered."], "late_for_site": False}
    if not (o.get("eta") or o.get("promised")):
        return None
    stated = _dt(o.get("eta") or o["promised"]).date()
    promised = _dt(o["promised"]).date() if o.get("promised") else stated
    inq = state()["inquiries"][o["inquiry_id"]]
    dest = inq["requirement"]["destination"]
    v = db.vendor_private(o["vendor_id"])
    km = db.haversine_km((v["lat"], v["lon"]), (dest["lat"], dest["lon"]))
    try:
        weight = _listing(o["vendor_id"], o["sku"])["unit_weight_kg"] * o["quantity"]
    except Exception:
        weight = 5 * o["quantity"]
    transit = db.freight(weight, max(1.0, km))["transit_days"]
    stage = o.get("stage") or "placed"
    weight_left = {"placed": 1.0, "confirmed": 1.0, "in_production": 0.7, "in_transit": 0.15}.get(stage, 1.0)
    reasons, slip = [], 0.0
    # 1. their record: how late (or early) they've delivered before
    hist = [h for h in vendor_public(o["vendor_id"]).get("history", []) if h.get("delivered")][-12:]
    diffs = [int(h.get("delay_days") or 0) - int(h.get("early_days") or 0) for h in hist]
    late = [x for x in diffs if x > 0]
    already = max(0, (stated - promised).days)  # a delay they've already told us about is in the stated date
    if len(diffs) >= 2:
        expected_late = (len(late) / len(diffs)) * (sum(late) / len(late) if late else 0)
        slip += max(0.0, expected_late - already) * weight_left
        reasons.append(f"Past record: {len(late)} of {len(diffs)} deliveries late" + (f", by {sum(late) / len(late):.0f} days on average" if late else "")
                       + (f"; {sum(1 for x in diffs if x < 0)} came early" if any(x < 0 for x in diffs) else "") + ".")
    else:
        reasons.append("No delivery history with this vendor yet, so the forecast is less certain.")
    # 2. distance: not dispatched yet, but fewer days left than the trip takes
    left = (stated - t.date()).days
    if stage in ("placed", "confirmed", "in_production") and left < transit:
        slip += transit - max(0, left)
        reasons.append(f"Not dispatched yet ({stage.replace('_', ' ')}) with {max(0, left)} days to their date, but the trip from {v['city']} "
                       f"({km:,.0f} km) takes about {transit} days.")
    else:
        reasons.append(f"{km:,.0f} km from {v['city']}, about {transit} day{'s' if transit != 1 else ''} in transit"
                       + (" and already on the way." if stage == "in_transit" else "."))
    # 3. what they've told us over time
    etas = [c["eta"][:10] for c in o.get("checkins", []) if c.get("eta")]
    moved = sum(1 for a, b in zip(etas, etas[1:]) if b > a)
    if moved:
        slip += 0.5 * moved * weight_left
        reasons.append(f"Their date has moved later {moved} time{'s' if moved > 1 else ''} in our check-ins.")
    elif len(etas) >= 2:
        reasons.append(f"Their date has held steady over {len(etas)} check-ins.")
    last = _dt(o["checkins"][-1]["at"]) if o.get("checkins") else _dt(o["placed_at"])
    quiet = (t - last).total_seconds() / 86400
    if quiet >= 4:
        slip += 0.5 * weight_left
        reasons.append(f"No update from them for {quiet:.0f} days.")
    pred = stated + timedelta(days=round(slip))
    if pred <= t.date():
        pred = t.date() + timedelta(days=1)  # not delivered yet, so not before tomorrow
    early = any(x < 0 for x in diffs) and not late and stage != "in_transit"
    spread = 0 if stage == "in_transit" else 1 + (len(late) > 0) + (len(diffs) < 2)
    lo = min(pred, stated) - timedelta(days=1 if early else 0)
    hi = pred + timedelta(days=spread)
    conf = ("high" if stage == "in_transit" and quiet < 3 else
            "medium" if len(diffs) >= 3 and quiet < 4 and not moved else "low")
    return {"date": pred.isoformat(), "earliest": max(lo, (t + timedelta(days=1)).date()).isoformat(), "latest": hi.isoformat(),
            "confidence": conf, "vendor_says": stated.isoformat(), "differs": pred != stated, "reasons": reasons,
            "late_for_site": pred > _dt(o["required_by"]).date(), "transit_days": transit, "km": round(km)}


def chat_view(user: str, everything: bool = False) -> dict[str, Any]:
    """The chat window. After "clear the chat" it starts at the clearing point; the history itself is never deleted."""
    full = _chat(user)
    start = 0 if everything else min(state().get("chat_cleared", {}).get(user, 0), len(full))
    msgs = full[start:]
    gates = {g["id"]: g for i in state()["inquiries"].values() if i["user"] == user for g in i["gates"].values()}
    return {"messages": msgs[-200:], "gates": gates, "clock": clock().view(), "hidden": start,
            "unread": sum(1 for m in full if not m["read"])}


def clear_chat(user: str, keep_last: int = 0) -> int:
    """Clear the window, not the history: earlier messages stay stored and can be shown again."""
    with LOCK:
        n = len(_chat(user)) - keep_last
        state().setdefault("chat_cleared", {})[user] = max(0, n)
        for m in _chat(user)[:n]:
            m["read"] = True
        save()
        return n


def restore_chat(user: str) -> None:
    with LOCK:
        state().setdefault("chat_cleared", {}).pop(user, None)
        save()


PAGES = {"chats": ("/app/chats", "Chats"), "projects": ("/app/projects", "Projects"), "orders": ("/app/orders", "Orders & deliveries"),
         "vendors": ("/app/vendors", "Vendors"), "inquiries": ("/app/inquiries", "Inquiries"), "activity": ("/app/activity", "Agent activity"),
         "settings": ("/app/settings", "Settings"), "overview": ("/app", "Overview")}
CLEAR_CHAT = re.compile(r"\b(clear|clean|cleanup|wipe|empty|reset|erase|refresh)\b(?!.{0,40}\b(order|request|inquir|rfq|po)\b).{0,40}"
                        r"\b(chat|window|screen|messages?|conversation)\b|\bstart (a )?(fresh|new) (chat|conversation)\b|\bnew chat\b", re.I)
RESTORE_CHAT = re.compile(r"\b(show|bring back|restore|see|load)\b.{0,25}\b(earlier|previous|old|older|past|cleared|hidden)\b.{0,15}\b(messages?|chats?|conversation)\b", re.I)
OPEN_PAGE = re.compile(r"\b(open|go to|take me to|navigate to|show me the|switch to)\s+(the\s+)?(chats?|projects?|orders?|vendors?|inquir(y|ies)|activity|settings|overview|dashboard)"
                       r"(\s+(page|section|tab|screen))?\s*[.!?]*$", re.I)


def _app_action(actor: dict[str, Any], text: str, kind: str, u: dict[str, Any], t: datetime) -> None:
    user = actor["email"]
    if kind == "clear_chat":
        clear_chat(user)
        waiting = [i for i in state()["inquiries"].values() if i["user"] == user and i.get("gate") and i["gates"][i["gate"]]["status"] == "pending"]
        post(user, "Done, I've cleared this window. Nothing is deleted: say **show earlier messages** (or use the button at the top) to bring them back, "
             "and every conversation with vendors stays in **Chats**."
             + (f" Still waiting for your approval: " + ", ".join(f"{i['gates'][i['gate']]['title'].lower()} for **{i['title']}**" for i in waiting[:3]) + "."
                if waiting else ""), at=t)
    elif kind == "restore_chat":
        restore_chat(user)
        post(user, "Here are the earlier messages again.", at=t)
    elif kind == "open_page":
        key = (u.get("page") or "").lower().rstrip("s")
        key = next((k for k in PAGES if k.rstrip("s") == key or k.startswith(key or "-")), None)
        if not key and (m := OPEN_PAGE.search(text)):
            w = m.group(3).lower()
            key = next((k for k in PAGES if k.startswith(w[:4])), "overview" if w == "dashboard" else None)
        if not key:
            post(user, "Which page? " + ", ".join(f"**{v[1]}**" for v in PAGES.values()) + ".", at=t)
            return
        href, label = PAGES[key]
        post(user, f"Here's **{label}**.", card={"type": "link", "data": {"href": href, "label": f"Open {label}"}}, at=t)
    else:
        post(user, "I can't do that from the chat. What I can do here: take a purchase request and run it (vendors, RFQ, negotiation, order, "
             "delivery), answer status, spending, vendor and delivery questions, message a vendor or raise a complaint, **clear this window**, "
             "and open a page (e.g. **open Chats**).", at=t)


def mark_read(user: str) -> None:
    with LOCK:
        for m in _chat(user):
            m["read"] = True
        save()


def activity(limit: int = 100) -> list[dict[str, Any]]:
    rows = []
    for inq in state()["inquiries"].values():
        for th in inq["threads"].values():
            for m in th["messages"]:
                rows.append({**m, "inquiry_id": inq["id"], "inquiry_title": inq.get("title"), "vendor_id": th["vendor_id"], "vendor_name": th["vendor_name"]})
    return sorted(rows, key=lambda r: r["at"], reverse=True)[:limit]


# ═════════════════════════════ vendor portal: a person replies as the vendor ═════════════════════════════

PORTAL_ACTIONS = {
    "rfq": ("quotation", "regret"),
    "counter_offer": ("revised_quotation", "final_offer", "accept", "regret"),
    "capacity_query": ("capacity_reply",),
    "purchase_order": ("order_ack",),
    "delivery_status_query": ("delivery_status",),
}


def set_portal_mode(vid: str, human: bool, actor: dict[str, Any]) -> dict[str, Any]:
    with LOCK:
        if not db.vendor_private(vid):
            raise GateError(404, "Unknown vendor")
        state().setdefault("portal", {})[vid] = {"human": bool(human), "by": actor.get("name"), "at": _iso(now())}
        save()
        return state()["portal"][vid]


def portal_vendors() -> list[dict[str, Any]]:
    """Vendors to log in as: the ones with RFQs or orders waiting first, then those in recent shortlists."""
    waiting: dict[str, int] = {}
    shortlisted: dict[str, str] = {}
    for inq in state()["inquiries"].values():
        for vid, th in inq["threads"].items():
            if th.get("awaiting"):
                waiting[vid] = waiting.get(vid, 0) + 1
        for c in inq.get("candidates") or []:
            if c.get("recommended"):
                shortlisted.setdefault(c["vendor_id"], inq["created_at"])
    out = []
    for v in db.vendors_private():
        out.append({"id": v["id"], "name": v["name"], "city": v["city"], "type": v["type"], "online": bool(v.get("online")),
                    "categories": [db.product_types()[c]["label"] for c in v["categories"] if c in db.product_types()][:6],
                    "human": _human(v["id"]), "waiting": waiting.get(v["id"], 0), "shortlisted_at": shortlisted.get(v["id"])})
    out.sort(key=lambda r: r["shortlisted_at"] or "", reverse=True)  # most recently shortlisted first
    out.sort(key=lambda r: (-r["waiting"], not r["human"], r["shortlisted_at"] is None))
    return out


def portal_view(vid: str) -> dict[str, Any]:
    """What the vendor sees: its own catalogue (with its own stock), the RFQs and POs it received, and what's waiting for a reply.
    Never other vendors' offers or our internal budget."""
    v = db.vendor_private(vid)
    if not v:
        raise GateError(404, "Unknown vendor")
    threads = []
    for inq in sorted(state()["inquiries"].values(), key=lambda x: x["created_at"], reverse=True):
        th = inq["threads"].get(vid)
        if not th:
            continue
        rfq, req = inq["rfq"] or {}, inq["requirement"]
        cand = next((c for c in inq["candidates"] if c["vendor_id"] == vid), {})
        aw = th.get("awaiting")
        threads.append({
            "inquiry_id": inq["id"], "rfq_id": rfq.get("id"), "manual": bool(th.get("manual")), "status": th["status"],
            "status_label": STATUS_LABEL[th["status"]], "buyer": ORG, "buyer_contact": inq["created_by"]["name"],
            "rfq": {k: rfq.get(k) for k in ("item", "spec_text", "quantity", "unit", "deliver_to", "site_receiving", "required_by", "response_due", "terms")},
            "product": {"sku": cand.get("sku"), "name": cand.get("product"), "list_price": cand.get("list_price"),
                        "distance_km": cand.get("distance_km"), "transit_days": cand.get("transit_days"),
                        "freight_estimate": cand.get("freight_estimate"), "gst_pct": _listing(vid, cand["sku"])["gst_pct"] if cand.get("sku") else None},
            "awaiting": aw, "actions": list(PORTAL_ACTIONS.get(aw["type"], ())) if aw else [],
            "messages": th["messages"], "latest_quote": th["quotes"][-1] if th["quotes"] else None,
            "orders": [view_order(state()["orders"][o]) for o in inq["order_ids"] if state()["orders"][o]["vendor_id"] == vid],
            "updated_at": th["updated_at"], "quantity": req["quantity"],
        })
    threads.sort(key=lambda x: (not x["awaiting"], x["updated_at"]), reverse=False)
    return {"vendor": {k: v.get(k) for k in ("id", "name", "type", "city", "state", "payment_terms")} | {"contact": v.get("contact", {})},
            "products": [{k: p.get(k) for k in ("sku", "name", "type", "specs", "unit", "list_price", "stock", "moq", "dispatch_days", "warranty_months", "gst_pct")}
                         for p in v["products"]],
            "human": _human(vid), "threads": threads, "clock": clock().view()}


def _pdate(s: Any, t: datetime) -> datetime:
    """A date typed in the portal (YYYY-MM-DD), as 5 pm on that day in the simulated clock's timezone."""
    return datetime.fromisoformat(str(s)[:10]).replace(hour=17, tzinfo=t.tzinfo)


def _manual_quote(inq: dict[str, Any], th: dict[str, Any], f: dict[str, Any], t: datetime, revision: int) -> dict[str, Any]:
    vid = th["vendor_id"]
    req = inq["requirement"]
    cand = next(c for c in inq["candidates"] if c["vendor_id"] == vid)
    lst = _listing(vid, cand["sku"])
    prev = th["quotes"][-1] if th["quotes"] else {}
    qty = req["quantity"]
    unit = float(f.get("unit_price") or prev.get("unit_price") or 0)
    if unit <= 0:
        raise GateError(422, "Enter your unit price.")
    gst_pct = float(f.get("gst_pct") if f.get("gst_pct") is not None else prev.get("gst_pct", lst["gst_pct"]))
    incl = bool(f.get("freight_included", prev.get("freight_included", False)))
    freight = 0.0 if incl else float(f.get("freight") if f.get("freight") is not None else prev.get("freight", cand["freight_estimate"]))
    q_by = int(f.get("qty_by_required_date") if f.get("qty_by_required_date") is not None else prev.get("qty_by_required_date", qty))
    full = f.get("full_qty_date") or prev.get("full_qty_date") or req["required_by"][:10]
    try:
        full_d = _pdate(full, t)
    except ValueError:
        raise GateError(422, "Full-quantity date must be a date (YYYY-MM-DD).")
    sub = unit * qty
    gst = sub * gst_pct / 100
    return {"revision": revision, "sku": cand["sku"], "product": cand["product"], "brand": lst.get("brand"), "specs": cand["specs"],
            "unit": lst["unit"], "quantity": qty, "unit_price": round(unit, 2), "list_price": cand["list_price"],
            "subtotal": round(sub), "gst_pct": gst_pct, "gst": round(gst), "freight": round(freight), "freight_included": incl,
            "total": round(sub + gst + freight), "total_after_gst": round(sub + gst), "per_unit_landed": round((sub + gst + freight) / qty, 2),
            "delivery_date": full_d.date().isoformat(), "ready_stock": f.get("ready_stock"),
            "qty_by_required_date": max(0, min(qty, q_by)), "full_qty_days": max(0, (full_d.date() - t.date()).days),
            "full_qty_date": full_d.date().isoformat(), "transit_days": cand["transit_days"], "distance_km": cand["distance_km"],
            "freight_mode": "road", "payment_terms": f.get("payment_terms") or prev.get("payment_terms") or db.vendor_private(vid)["payment_terms"],
            "warranty_months": int(f.get("warranty_months") or prev.get("warranty_months") or lst.get("warranty_months") or 12),
            "validity_days": 15, "quoted_at": _iso(t), "final": False, "by_person": True}


def portal_reply(vid: str, inquiry_id: str, action: str, text: str, f: dict[str, Any], actor: dict[str, Any]) -> dict[str, Any]:
    """A person answers as the vendor. Their reply goes through exactly the same handling as a simulated agent's."""
    with LOCK:
        tick()
        t = now()
        inq = state()["inquiries"].get(inquiry_id)
        th = inq["threads"].get(vid) if inq else None
        if not th:
            raise GateError(404, "No RFQ to this vendor in that inquiry.")
        text = (text or "").strip()[:3000]
        aw = th.get("awaiting")
        if action == "message" and text and th.get("manual") and th["quotes"] and not aw and th["status"] in ("final", "negotiating", "quoted") \
                and not any(state()["orders"][o]["vendor_id"] == vid for o in inq["order_ids"]):
            mv = brain.read_vendor_reply(text, th["quotes"][-1]["unit_price"], th.get("last_target"), inq["requirement"]["unit"].rstrip("s") or "unit")
            if mv["kind"] in ("revised", "final", "accept") and mv.get("price") and mv["price"] < th["quotes"][-1]["unit_price"]:
                q = _manual_quote(inq, th, {"unit_price": mv["price"]}, t, len(th["quotes"]) + 1)
                q["final"] = True
                th.setdefault("closed_by_us", True)
                _on_vendor_reply(inq, vid, {"text": text, "data": {"type": "final_offer", "quote": q, "by_person": True}, "voice": None}, t)
                save()
                return portal_view(vid)
        if action == "message" and text and th.get("manual") and aw and aw["type"] == "counter_offer" and th["quotes"]:
            # a vendor answering our offer in their own words: read it as a negotiation move and carry on
            cur = th["quotes"][-1]["unit_price"]
            mv = brain.read_vendor_reply(text, cur, aw.get("target_unit_price"), inq["requirement"]["unit"].rstrip("s") or "unit")
            if mv["kind"] != "other":
                if mv["kind"] == "decline":
                    action, f = "regret", {}
                else:
                    action = {"accept": "accept", "revised": "revised_quotation", "final": "final_offer"}[mv["kind"]]
                    f = {"unit_price": mv["price"]}
                    if mv.get("freight_included") is not None:
                        f["freight_included"] = mv["freight_included"]
                _timeline(inq, f"{th['vendor_name']} wrote “{text[:80]}”: read as {mv['kind']}" + (f" at {inr(mv['price'])}" if mv.get("price") else ""), t)
        if action == "message":
            if not text:
                raise GateError(422, "Write a message.")
            _say(th, "vendor", text, t, kind="message", data={"by_person": True})
            post(inq["user"], f"**{th['vendor_name']}** wrote on {inq['rfq']['id']}: “{text[:300]}”", inquiry_id=inq["id"], at=t, proactive=True)
            save()
            return portal_view(vid)
        if not th.get("manual"):
            raise GateError(409, "This RFQ is being answered by the vendor's simulated agent. Switch the vendor to “I'll reply myself” before the next RFQ.")
        if not aw or action not in PORTAL_ACTIONS.get(aw["type"], ()):
            raise GateError(409, "Nothing is waiting for that reply." if not aw else
                            f"KayaAI is waiting for: {', '.join(PORTAL_ACTIONS[aw['type']])}.")
        n = len(th["quotes"]) + 1
        unit_s = inq["requirement"]["unit"].rstrip("s") or "unit"
        if action in ("quotation", "revised_quotation", "final_offer", "accept"):
            if action == "accept":
                f = {**f, "unit_price": aw.get("target_unit_price") or f.get("unit_price")}
                if aw.get("ask_freight_included"):
                    f["freight_included"] = True
            q = _manual_quote(inq, th, f, t, n)
            if action in ("final_offer", "accept"):
                q["final"] = True
            auto = {"quotation": f"Please find our quotation: {inr(q['unit_price'])} per {unit_s} + {q['gst_pct']:g}% GST, "
                                 f"{'freight included' if q['freight_included'] else 'freight ' + inr(q['freight'])}. We can deliver "
                                 f"{q['qty_by_required_date']:,} by the required date and the full quantity by {_date(q['full_qty_date'])}.",
                    "revised_quotation": f"We can revise to {inr(q['unit_price'])} per {unit_s}.",
                    "final_offer": f"Our best and final price is {inr(q['unit_price'])} per {unit_s}.",
                    "accept": f"OK, we accept {inr(q['unit_price'])} per {unit_s}."}[action]
            reply = {"text": text or auto, "data": {"type": action, "quote": q}, "voice": None}
        elif action == "regret":
            reply = {"text": text or "Sorry, we can't take this up.", "data": {"type": "regret", "reason": "declined by vendor"}, "voice": None}
            if aw["type"] == "counter_offer":  # declining a counter = standing on the last price
                q = dict(th["quotes"][-1], final=True, revision=n, quoted_at=_iso(t))
                reply = {"text": text or "Sorry, that price isn't possible. Our last offer stands.", "data": {"type": "final_offer", "quote": q}, "voice": None}
        elif action == "capacity_reply":
            q_by = int(f.get("qty_by_required_date") or 0)
            full = str(f.get("full_qty_date") or "")[:10]
            try:
                full_d = _pdate(full, t)
            except ValueError:
                raise GateError(422, "Give the date you can deliver the full quantity (YYYY-MM-DD).")
            reply = {"text": text or f"By {_date(aw['required_by'])} we can deliver {q_by:,}; the full quantity by {_date(full_d.isoformat())}.",
                     "data": {"type": "capacity_reply", "qty_by_required_date": q_by, "full_qty_days": max(0, (full_d.date() - t.date()).days),
                              "full_qty_date": full_d.date().isoformat()}, "voice": None}
        elif action == "order_ack":
            o = state()["orders"][aw["order_id"]]
            prom = str(f.get("promised") or "")[:10]
            try:
                pd = _pdate(prom, t)
            except ValueError:
                raise GateError(422, "Give the delivery date you commit to (YYYY-MM-DD).")
            reply = {"text": text or f"PO {o['id']} received. We confirm delivery by {_date(pd.isoformat())}.",
                     "data": {"type": "order_ack", "promised": pd.isoformat()}, "hidden": None, "voice": None}
        else:  # delivery_status
            o = state()["orders"][aw["order_id"]]
            stage = f.get("stage") or "confirmed"
            if stage not in ("confirmed", "in_production", "in_transit", "delivered"):
                raise GateError(422, "Unknown stage.")
            eta = str(f.get("eta") or (o.get("eta") or o["promised"] or "")[:10])[:10]
            try:
                eta_d = _pdate(eta, t)
            except ValueError:
                raise GateError(422, "Give the expected delivery date (YYYY-MM-DD).")
            if stage == "delivered":
                eta_d = t
            per = float(f.get("extra_per_unit") or 0)
            demand = ({"pct": round(100 * per / o["unit_price"], 1), "per_unit": per, "total": round(per * o["quantity"])}
                      if per > 0 and not o.get("extra_demand") else None)
            label = {"confirmed": "Order confirmed, preparing", "in_production": "In production", "in_transit": "Dispatched, in transit",
                     "delivered": "Delivered"}[stage]
            reply = {"text": text or f"{label}. Expected at site {_date(eta_d.isoformat())}.",
                     "data": {"type": "delivery_status", "stage": stage, "eta": eta_d.isoformat(),
                              "delivered_at": eta_d.isoformat() if stage == "delivered" else None,
                              "damaged": int(f.get("damaged") or 0) if stage == "delivered" else 0, "extra_demand": demand}, "voice": None}
        th["awaiting"] = None
        if action == "order_ack" or reply["data"]["type"] == "delivery_status":
            reply["data"]["by_person"] = True
            _on_order_reply(state()["orders"][aw["order_id"]], reply, t)
        else:
            reply["data"]["by_person"] = True
            _on_vendor_reply(inq, vid, reply, t)
        save()
        return portal_view(vid)


def all_chats() -> list[dict[str, Any]]:
    """Every conversation our agent has had, with any vendor or customer, latest first: RFQs, negotiations, orders,
    delivery check-ins and complaints (one thread per request and vendor), referral requests, first contact with
    suppliers found online, and talks with a supplier's customers. Summaries only; chat_detail() has the messages."""
    out = []

    def add(key, kind, who, who_kind, msgs, **extra):
        msgs = [m for m in msgs if m.get("text")]
        if not msgs:
            return
        last = msgs[-1]
        at = [m.get("at") for m in msgs if m.get("at")]
        out.append({"key": key, "kind": kind, "with": who, "with_kind": who_kind, "count": len(msgs),
                    "started_at": min(at) if at else None, "updated_at": max(at) if at else None,
                    "last_from": "us" if last.get("from") == "buyer" else "them", "last_text": last["text"][:220], **extra})

    for inq in state()["inquiries"].values():
        for vid, th in inq["threads"].items():
            v = db.vendor_private(vid) or {}
            add(f"rfq|{inq['id']}|{vid}", "rfq", v.get("name", vid), "vendor", th["messages"], vendor_id=vid, inquiry_id=inq["id"],
                title=inq["title"], status=STATUS_LABEL.get(th["status"], th["status"]), simulated=not th.get("manual"),
                unread=bool(th["messages"]) and th["messages"][-1].get("from") != "buyer")
    for vid, chats in state().get("vendor_chats", {}).items():
        v = db.vendor_private(vid) or {}
        for n, c in enumerate(chats):
            add(f"chat|{vid}|{n}", c.get("kind", "chat"), v.get("name", vid), "vendor", c["messages"], vendor_id=vid,
                inquiry_id=c.get("inquiry_id"), title=c.get("title"), status=c.get("status"), simulated=c.get("simulated", True))
    for v in online.load():
        on = v.get("online") or {}
        if on.get("discovery_chat"):
            add(f"first|{v['id']}", "first_contact", v["name"], "vendor", on["discovery_chat"], vendor_id=v["id"],
                title="First contact after finding them online", status="Simulated agent", simulated=True)
        for n, r in enumerate(v.get("references") or []):
            if r.get("kind") == "customer" and r.get("conversation"):
                msgs = [dict(m, at=m.get("at") or r.get("at")) for m in r["conversation"]]
                add(f"cust|{v['id']}|{n}", "customer", f"{r['name']} ({r.get('role')}, {r.get('org')})", "customer", msgs,
                    vendor_id=v["id"], title=f"About {v['name']}" + (f", introduced by {r['via']}" if r.get("via") else ""),
                    status="Customer reference", simulated=True)
    out.sort(key=lambda c: c["updated_at"] or "", reverse=True)
    return out


def chat_detail(key: str) -> Optional[dict[str, Any]]:
    head = next((c for c in all_chats() if c["key"] == key), None)
    if not head:
        return None
    kind, *rest = key.split("|")
    if kind == "rfq":
        th = state()["inquiries"][rest[0]]["threads"][rest[1]]
        msgs = th["messages"]
    elif kind == "chat":
        msgs = state()["vendor_chats"][rest[0]][int(rest[1])]["messages"]
    else:
        v = next(x for x in online.load() if x["id"] == rest[0])
        if kind == "first":
            msgs = v["online"]["discovery_chat"]
        else:
            r = v["references"][int(rest[1])]
            msgs = [dict(m, at=m.get("at") or r.get("at")) for m in r["conversation"]]
    return {**head, "messages": [{"from": m.get("from"), "name": m.get("name"), "text": m.get("text"), "at": m.get("at"),
                                  "kind": m.get("kind", "message"), "by_user": bool(m.get("by_user")), "attachments": m.get("attachments")}
                                 for m in msgs if m.get("text")]}


def vendor_conversations(vid: str) -> list[dict[str, Any]]:
    """Every conversation we've had with this vendor: RFQs, negotiations and orders, referral requests, and first contact."""
    out = []
    for inq in state()["inquiries"].values():
        th = inq["threads"].get(vid)
        if th and th["messages"]:
            out.append({"kind": "rfq", "inquiry_id": inq["id"], "title": inq["title"], "rfq_id": (inq["rfq"] or {}).get("id"),
                        "status": STATUS_LABEL[th["status"]], "by_person": bool(th.get("manual")), "started_at": th["messages"][0]["at"],
                        "updated_at": th["updated_at"], "latest_quote": th["quotes"][-1] if th["quotes"] else None,
                        "messages": [{"from": m["from"], "text": m["text"], "at": m["at"], "kind": m["kind"], "attachments": m.get("attachments")}
                                     for m in th["messages"]]})
    for c in state().get("vendor_chats", {}).get(vid, []):
        out.append(c)
    v = db.vendor_private(vid)
    if v and (v.get("online") or {}).get("discovery_chat"):
        dc = v["online"]["discovery_chat"]
        out.append({"kind": "first_contact", "title": "First contact after finding them online", "status": "Simulated agent",
                    "started_at": dc[0]["at"], "updated_at": dc[-1]["at"], "simulated": True,
                    "messages": [{"from": m["from"], "text": m["text"], "at": m["at"], "kind": "message"} for m in dc]})
    out.sort(key=lambda c: c["updated_at"], reverse=True)
    return out
