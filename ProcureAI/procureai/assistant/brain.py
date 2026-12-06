"""KayaAI's language model layer. A local open-weight model served by Ollama, so nothing leaves this machine.

Four jobs:
  * converse()      – natural replies to greetings, small talk and general questions, aware of
                      what the user currently has in progress;
  * interpret()     – work out what a message the rules couldn't parse is asking for;
  * identify_item() – understand an item that isn't in the vendor catalogue (e.g. "bulbs");
  * polish          – rewrite buyer/vendor messages so they read like a person wrote them
                      (in a background thread; kept only if every number is unchanged).

Every LLM output is checked: values must be quoted from the user's words or pass sanity checks,
and nothing the model says can change a price, quantity or date. If the model isn't running,
everything still works with rules and templates.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import random
import re
import threading
import time
from typing import Any, Callable, Optional

import httpx

from procureai.config import get_settings

log = logging.getLogger(__name__)

PREFERRED = [m for m in (os.getenv("KAYA_CHAT_MODEL"), "qwen2.5:7b", "qwen2.5:3b", get_settings().llm_model) if m]
CHAT_MODEL = PREFERRED[0]
POLISH_MODEL = os.getenv("KAYA_POLISH_MODEL") or CHAT_MODEL
BASE = get_settings().llm_base_url.rstrip("/")
ENABLED = os.getenv("KAYA_LLM", "on").lower() not in ("off", "0", "false")
# Room for the instructions + open requests + orders + complaints + the recent conversation. At 4096 the understanding prompt
# already used ~3.2k tokens, and Ollama silently drops the START of a prompt that doesn't fit (the instructions). One value
# for every call, so the model is never reloaded with a different context size.
NUM_CTX = int(os.getenv("KAYA_NUM_CTX", "8192"))

_avail = {"t": 0.0, "ok": False}
_interactive = {"n": 0}  # user-facing calls in flight; the background rewriter waits for them


def available() -> bool:
    if not ENABLED:
        return False
    if time.time() - _avail["t"] > 20:
        try:
            r = httpx.get(f"{BASE}/api/tags", timeout=1.5)
            names = {m["name"] for m in r.json().get("models", [])}
            pick = next((m for m in PREFERRED if m in names), None)
            if pick:
                global CHAT_MODEL, POLISH_MODEL
                if POLISH_MODEL == CHAT_MODEL or POLISH_MODEL not in names:
                    POLISH_MODEL = pick
                CHAT_MODEL = pick
            _avail["ok"] = r.status_code == 200 and pick is not None
        except Exception:
            _avail["ok"] = False
        _avail["t"] = time.time()
    return _avail["ok"]


def warm_up() -> None:
    """Load the model into GPU memory in the background so the first chat isn't slow."""
    def go():
        try:
            if available():
                _chat([{"role": "user", "content": "hi"}], max_tokens=1, timeout=300)
        except Exception:
            pass
    threading.Thread(target=go, daemon=True).start()


def set_enabled(on: bool) -> None:
    """Switch the local model on or off at runtime (Settings → AI infrastructure). Off = rules and templates only."""
    global ENABLED
    ENABLED = bool(on)
    _avail["t"] = 0.0


def status() -> dict[str, Any]:
    return {"enabled": ENABLED, "available": available(), "chat_model": CHAT_MODEL, "polish_model": POLISH_MODEL, "runtime": "ollama (local)",
            "polish_queue": _q.qsize()}


def _chat(messages: list[dict[str, str]], *, json_mode: bool = False, temperature: float = 0.4, max_tokens: int = 350,
          model: Optional[str] = None, timeout: float = 120) -> str:
    payload: dict[str, Any] = {"model": model or CHAT_MODEL, "messages": messages, "stream": False,
                               "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": NUM_CTX}}
    if json_mode:
        payload["format"] = "json"
    background = (model or CHAT_MODEL) == POLISH_MODEL and threading.current_thread().name == "kaya-polish"
    if not background:
        _interactive["n"] += 1
    try:
        r = httpx.post(f"{BASE}/api/chat", json=payload, timeout=timeout)
        r.raise_for_status()
        d = r.json()
        used = d.get("prompt_eval_count") or 0
        if used + max_tokens > NUM_CTX - 64:
            log.warning("LLM prompt nearly fills the context (%s of %s tokens): the start may be cut", used, NUM_CTX)
        return d["message"]["content"].strip()
    finally:
        if not background:
            _interactive["n"] -= 1


def _json(messages, **kw) -> dict[str, Any]:
    try:
        out = json.loads(_chat(messages, json_mode=True, temperature=0.1, **kw))
        return out if isinstance(out, dict) else {}
    except Exception as e:
        log.warning("LLM JSON call failed: %s", e)
        return {}


# ═════════════════════════════ conversation ═════════════════════════════

SYSTEM = """You are KayaAI, the procurement assistant inside {org}. You chat with our own staff (site engineers, project managers, procurement managers) in a friendly, concise, professional way. Indian context: rupees, GST, Indian cities.

What you can actually do in this app (only claim these):
- Take a buying requirement in plain words (item, quantity, specs, deadline, delivery city) and run the whole process: pick trustworthy vendors from our vendor database, draft an RFQ for the user to verify, send it after a Procurement Manager approves, negotiate with each vendor's agent, split large orders across vendors, place orders after approval, and chase deliveries.
- Tell the status of an inquiry ("status on 1000 switches"), how authentic/reliable a vendor is, the negotiation with a vendor, and where deliveries are.
- Items in our standard catalogue: {catalogue}. Other electrical items can usually be sourced through our dealers. For anything our database
  doesn't cover (e.g. furniture), it can search online for real suppliers near the delivery city, but only after a Procurement Manager approves;
  found businesses are represented by simulated agents and never contacted.
- Vendor ratings come from analysing what buyers wrote in reviews (quality, delays, extra money demanded, documents, damage), not just stars.
- Deliveries go to our project sites (each has an exact address and PIN code); if a city has several sites the system asks which one.
- A vendor's stock is not public: it is only known from what the vendor says in reply to an RFQ.

Rules:
- You only answer now, in this reply. Never say you'll check, fetch, look into something or get back later, and never offer to "fetch records":
  nothing happens after your reply. If the CONTEXT doesn't hold the answer, say so and say what the user can ask instead.
- Spending per project ("how much have we spent on the Hinjewadi data centre?") is answered by the system from its records; suggest that wording.
- Never claim you did anything to the app or this chat (cleared, deleted, reset, saved, exported, opened a page): the system does
  those itself. If asked for something like that, say plainly you can't do it from this reply.
- You cannot take actions in this reply. Never claim you searched vendors, found suppliers, drafted or sent an RFQ, or placed an
  order, and never ask "shall I proceed?": the system does those itself in separate messages. If the user wants to buy something,
  ask them to state the item, quantity, deadline and city.
- Never invent vendor names, prices, order numbers, dates, deadlines or statuses. If the user asks about something in progress, use only the CONTEXT below; if it isn't there, say you don't see it.
- If the user asks why something can't be done and the CONTEXT doesn't say, don't guess: suggest they ask "why can't I send the RFQ?" (the system answers that from live data).
- For a general knowledge question (e.g. "difference between MCB and MCCB"), answer briefly and accurately from general knowledge.
- To start a purchase the user just has to describe the requirement; tell them so when helpful, with one short example.
- Keep replies short: 1-4 sentences unless the user asks for detail. Plain text, you may use **bold** sparingly. No headings.
- Answer ONLY the latest message. Never repeat or continue an earlier question of yours (which site, which type, specs...), and never
  list project sites, addresses or options unless the user asks about them: the system asks its own questions separately.
- To a greeting, thanks or chit-chat, reply like a person in one or two short sentences (e.g. "Hi Arjun! What can I do for you today?").

CONTEXT (live data, {now}):
{context}"""


def converse(text: str, *, user_name: str, role: str, org: str, catalogue: list[str], context: str, history: list[dict[str, str]],
             now: str) -> str:
    if available():
        try:
            msgs = [{"role": "system", "content": SYSTEM.format(org=org, catalogue=", ".join(catalogue), context=context or "(nothing in progress)", now=now)}]
            ask = text
            if THANKS.match(text) and history:
                # "nice" / "thanks" / "great" reacts to what was just said: keep that, answer it, don't greet
                history = history[-2:]
                ask = (f"{text}\n(This is a short reaction to your last message above. Reply in ONE short, warm sentence that fits it "
                       "(e.g. glad it worked out, repeating its key outcome). Do not greet, do not ask how you can help, do not claim to do anything.)")
            elif small_talk(text):
                history = []  # a greeting shouldn't pick up an old question from the chat
            for h in history[-8:]:
                msgs.append({"role": "assistant" if h["role"] == "assistant" else "user", "content": h["text"][:800]})
            msgs.append({"role": "user", "content": f"[{user_name}, {role}] {ask}"})
            out = _chat(msgs, temperature=0.5, max_tokens=300)
            if out and INVENTED.search(out):  # "Vendor A / Supplier B": made-up names; ask again, colder, then give up on it
                msgs[0]["content"] += ("\nNever invent vendors, suppliers, companies or placeholders like 'Vendor A'. Name only vendors in the "
                                       "context above, or say you'd need to shortlist vendors for that.")
                out = _chat(msgs, temperature=0.0, max_tokens=300)
                out = "" if out and INVENTED.search(out) else out
            if out and small_talk(text) and (len(out) > 320 or re.search(r"\b\d{6}\b|^\s*\d\.", out, re.M)):
                out = ""  # a greeting answered with addresses or a numbered list: use the plain reply instead
            if out and ACTED.search(out):  # a chat reply does nothing: it must never say a message went out
                return ("I haven't sent anything to a vendor. To act, tell me what to do, e.g. \"ask Narmix for a refund\" or "
                        "\"accept the replacement\", and I'll send it and show you the message.")
            if out and PROMISE.search(out):
                return ("I can't look that up from here, and I won't get back to you later on my own. I can show request status, deliveries, a vendor's "
                        "conversation or reliability, and **spending per project** (e.g. \"how much have we spent on Hinjewadi DC?\").")
            if out:
                return out
        except Exception as e:
            log.warning("LLM converse failed: %s", e)
    return fallback_reply(text, user_name)


INVENTED = re.compile(r"\b(?i:vendor|supplier|company|manufacturer|dealer)\s+[A-HJ-Z]\b(?![-'’])|\[(?i:vendor|supplier|company)[^\]]*\]")
PROMISE = re.compile(r"\b(get back to you|let me (check|fetch|look|pull)|i'?ll (check|fetch|look into|pull|get back)|i'?m (checking|fetching|looking)"
                     r"|it might take a (moment|while)|shall i (proceed|fetch|go ahead)|would you like me to (fetch|check|pull|get|look)"
                     r"|need access to (our|the) (financial|accounting)|let'?s start (fresh|over|afresh)|(i'?ve|i have) (cleared|deleted|reset|removed)"
                     r"|(chat|history|messages?) (has|have) been (cleared|deleted|reset)"
                     r"|i'?ll (draft|send|write|raise|contact|email|message|text|call)\b|here'?s the (message|draft|email|complaint)"
                     r"|(i'?ve|i have) (sent|drafted|written|raised|contacted|messaged))", re.I)

ACTED = re.compile(r"\b(?:i'?ve |i have |i )?(sent|forwarded|emailed|messaged|informed|notified|told) (?:a |the |your |my |this |them|him|her|\w+ \w+ (?:that|about))"
                   r"|\bthey (?:will|'ll) be (?:informed|notified|told)|\bhere'?s (?:a|the) (?:message|draft|reply|note) (?:to send|for)"
                   r"|\bi'?ll (?:update|inform|notify) you as soon", re.I)

GREETING = re.compile(r"^\s*(hi+|hii+|hello+|hey+|helo|namaste|namaskar|good\s+(morning|afternoon|evening)|yo|hola)\b[\s!.,]*\w*[\s!.]*$", re.I)
THANKS = re.compile(r"^\s*(thanks?|thank you|thx|ty|great|awesome|cool|nice|perfect|ok thanks?)\b[\s!.]*\w*[\s!.]*$", re.I)
CHATTY = re.compile(r"^\s*(how are you|who are you|what are you|what('?s| is) your name|are you (a )?(bot|ai|human)|good (night|day)|bye|see you)\b", re.I)


def small_talk(text: str) -> bool:
    return is_small_talk(text) or bool(re.match(r"^\s*(hi|hello|hey|hii+|namaste|good (morning|afternoon|evening)|how are you|how'?s it going|thanks?|thank you)\b", text, re.I))


def is_small_talk(text: str) -> bool:
    return bool(GREETING.match(text) or THANKS.match(text) or CHATTY.match(text))


def fallback_reply(text: str, user_name: str) -> str:
    first = user_name.split()[0] if user_name else "there"
    r = random.Random(text)
    if GREETING.match(text):
        return r.choice([f"Hi {first}! How can I help you today?", f"Hello {first}! What do you need to buy, or shall I check on something in progress?",
                         f"Hey {first}! Tell me what you need and I'll take it from there."])
    if THANKS.match(text):
        if re.match(r"^\s*(thanks?|thank you|thx|ty)\b", text, re.I):
            return r.choice(["You're welcome! Anything else I can help with?", "Happy to help. Let me know if you need anything else."])
        return r.choice(["Glad that worked out.", "Good to hear. Anything else I can help with?"])  # "nice", "great", "perfect"
    if CHATTY.match(text):
        return ("I'm KayaAI, your procurement assistant. Tell me what you need, e.g. \"1000 switch boards 15V 3A for Pune in 6 weeks\", "
                "and I'll find vendors, negotiate and track delivery, asking you before anything important.")
    return ("I didn't quite get that. You can describe what to buy (item, quantity, specs, deadline, city), or ask for a **status**, "
            "a vendor's **authenticity**, or your **deliveries**.")


INTERPRET = """Classify the user's message for a procurement assistant. Reply with JSON only:
{"intent": one of ["small_talk", "general_question", "new_requirement", "more_details", "status", "vendor_trust", "delivery", "negotiation_chat", "place_order", "other"],
 "item": the thing they want to buy, in their words, or null,
 "item_quote": the exact words from the message naming the item, or null,
 "quantity": number or null}
Notes: "more_details" = answering a question about an open requirement (a deadline, a city, specs).
"new_requirement" = they want to buy / order something ("I want to order some bulbs", "need 200 chairs").
"place_order" = ONLY approving an order plan we already prepared ("place the order", "go ahead with the PO"); never for naming something to buy.
Open requirement being collected right now: {open}.
Recent conversation (oldest first; use it to see what the new message refers to):
{history}"""


def interpret(text: str, open_req: str, history: Optional[list] = None) -> dict[str, Any]:
    if not available():
        return {}
    hist = "\n".join(f"{'User' if m['role'] == 'user' else 'KayaAI'}: {m['text'][:300]}" for m in (history or [])[-6:]) or "none"
    out = _json([{"role": "system", "content": INTERPRET.replace("{open}", open_req or "none").replace("{history}", hist)},
                 {"role": "user", "content": text}], max_tokens=150)
    q = out.get("item_quote")
    if out.get("item") and not (isinstance(q, str) and q.lower() in text.lower()):
        out["item"] = None  # only keep an item the user actually named
    return out


UNDERSTAND = """You are the understanding step of KayaAI, a procurement assistant. Read the user's WHOLE message the way a colleague would,
in the context of the conversation, and say what they mean. Negations, changes of mind and tone matter: "I don't want chairs
anymore" means cancel, not "chairs"; "not office chairs, plastic ones" means change the item; "go ahead" answers the open question.

Open requests of this user (id: item, status, what we're waiting for):
{requests}
Purchase orders already placed (PO id: quantity x item, vendor, site, status):
{orders}
Question waiting for approval right now: {gate}
What KayaAI asked and is still waiting for the user to answer:
{waiting}
Complaints already raised with vendors:
{claims}
Recent conversation (oldest first; read it to understand what the new message refers to):
{history}
Last thing KayaAI said: {last}

A request that names a DIFFERENT item from the open request (e.g. "bricks" while a switch request is open) is new_requirement
with that item, never add_details: an open request only gets details about its own item. Things the user mentions that we have
never bought before are still real items; give them in "item" exactly as written.

When KayaAI's last message asked WHICH TYPE of an item the user needs, a reply that names a kind, model or description
(even one that is not in the list, e.g. "spotlight", "LED strip light", "LED tube light" or "the steel ones") is "answer" with that
request as target: they are choosing the type, not starting another purchase. It is new_requirement only if they clearly start a
separate purchase ("I also want to order bricks").

Decide from the WHOLE conversation, not from single words. If the message answers what KayaAI is waiting for, it is "answer"
(even if it contains words like refund, chairs or a number). If it changes the subject, follow the new subject.
A QUESTION about past orders ("which vendor was late?", "were any damaged?", "how much did we pay?") is recall: they want
information. It is order_issue only when they REPORT a problem or ask us to act on one ("3 chairs were broken", "ask for a refund").

Reply with JSON only:
{{"intent": one of
  "answer"           (answers what KayaAI is waiting for, listed above: a type, a number, an order, a site, refund/replacement, both, etc.),
  "spend"            (asks how much money was spent / invested / the total value of purchases / budget used),
  "complaint_followup" (about a complaint already raised (listed above): sends photos or GRN evidence, wants a different remedy
                      e.g. refund instead of the agreed replacement, accepts or rejects what the vendor offered),
  "new_requirement"  (wants to buy something new: a different item, or the first mention of a purchase),
  "add_details"      (gives or changes details of the request being set up: quantity, specs, site, city, delivery date, or answers our question;
                      also CORRECTS what we understood, e.g. "not 1 unit, I want 20 trucks of brick", "I said 500, not 50", even when it
                      names the same item again. Repeating the item of the request being set up is not a new purchase),
  "change_item"      (wants a different item / type for an open request),
  "cancel_request"   (drops, cancels or no longer needs a request),
  "approve"          (says yes / go ahead to the question waiting for approval),
  "reject"           (says no / not now to that question),
  "change_quote_date" (changes by when vendors must send quotations),
  "change_delivery_date" (changes when the goods are needed on site for a request already sent to vendors),
  "why_blocked"      (asks why something can't be done / selected / sent),
  "order_issue"      (a PROBLEM with goods already ordered or delivered: damaged, broken, defective, short or missing units, wrong item,
                      late, overcharged; or wants to complain, get a refund / repayment, replacement or credit note. Mentioning the
                      quantity of an existing order is NOT a new purchase. If KayaAI just talked about a past order, "3 chairs were defected /
                      broken / not working" is order_issue about that order),
  "message_vendor"   (wants us to tell or ask a vendor something about an existing order or request, other than a complaint),
  "status" | "vendor_trust" | "delivery" | "negotiation_chat" (asks about progress, a vendor's reliability, deliveries, or to SEE the conversation / messages / communication record with a named vendor = negotiation_chat),
  "recall"           (asks about something from the PAST: an order we placed, what was delivered, by whom, where, when, how it went;
                      e.g. "do you remember the 800 chairs we ordered?". Mentioning a past order's quantity is NOT a new purchase),
  "question"         (a general question),
  "small_talk"       (greeting, thanks, chit-chat),
  "clear_chat"       (wants THIS chat window cleaned / cleared / emptied / a fresh start of the screen; history is kept),
  "restore_chat"     (wants the earlier messages of this chat window shown again),
  "open_page"        (wants to go to / open / see a page of the app: chats, projects, orders, vendors, inquiries, activity, settings, overview),
  "app_request"      (asks the assistant to do something to the app or the screen that is none of the above, e.g. delete data, change colours, export, log out),
  "other",
 "target": the id of the open request they mean (from the list), or null,
 "item": for new_requirement / change_item, the item in their own words, or null,
 "order": for order_issue / message_vendor, the PO id they mean (from the list), or null,
 "vendor": the vendor name they mention, or null,
 "issue": for order_issue one of "damaged", "defective", "short_supply", "wrong_item", "late", "overcharged", "other", or null,
 "affected_qty": number of units affected if stated, else null,
 "remedy": what they want: "refund", "replacement", "credit_note", "discount", or null if not said,
 "instruction": for message_vendor, what to tell or ask the vendor, in one sentence, else null,
 "page": for open_page one of "chats", "projects", "orders", "vendors", "inquiries", "activity", "settings", "overview", else null,
 "confidence": 0.0-1.0}}"""


def understand(text: str, requests: str, gate: str, last: str, orders: str = "", history: Optional[list] = None,
               waiting: str = "nothing", claims: str = "none") -> dict[str, Any]:
    """What the user means by the whole message, in context (the recent conversation included). {} when the local model is off."""
    if not available():
        return {}
    hist = "\n".join(f"{'User' if m['role'] == 'user' else 'KayaAI'}: {m['text'][:350]}" for m in (history or [])[-8:]) or "none"
    out = _json([{"role": "system", "content": UNDERSTAND.format(requests=requests or "none", orders=orders or "none", gate=gate or "none",
                                                                 last=(last or "nothing")[:600], history=hist, waiting=waiting, claims=claims)},
                 {"role": "user", "content": text}], max_tokens=260)
    if out.get("affected_qty") is not None:
        try:
            q = int(float(str(out["affected_qty"]).replace(",", "")))
            out["affected_qty"] = q if re.search(rf"(?<![\d,]){q}(?![\d,])", text.replace(",", "")) else None  # only a number they wrote
        except (TypeError, ValueError):
            out["affected_qty"] = None
    if out.get("item") and str(out["item"]).lower() not in text.lower():
        out["item"] = None  # only an item the user actually named
    if out.get("item"):  # "500 bags of cement": the item is cement; the count is a quantity, not part of its name
        out["item"] = re.sub(r"^\s*(?:about\s+|around\s+)?\d[\d,.]*\s*(?:k\s+)?(?:bags?|units?|nos?|pcs|pieces|tonnes?|tons?|kgs?|boxes?|sets?|bundles?|rolls?|sheets?"
                             r"|cartons?|packets?|trucks?|truckloads?|loads?|cu\.?\s?m|cubic metres?|sq\.?\s?ft|metres?|meters?)?\s*(?:of\s+)?", "", str(out["item"]), flags=re.I).strip() or None
    try:
        out["confidence"] = float(out.get("confidence") or 0)
    except (TypeError, ValueError):
        out["confidence"] = 0.0
    log.info("understood %r -> intent=%s target=%s item=%s confidence=%.2f", text[:80], out.get("intent"), out.get("target"),
             out.get("item"), out["confidence"])
    return out


DRAFT = """You write a short business message from our procurement team to a supplier, for {who} to send. India, polite and firm.
Purpose: {purpose}
Facts (use ONLY these; copy every number exactly; add no other number, date, price, promise or name):
{facts}
Rules: we are the BUYER writing to the SUPPLIER. Greet them as "{greet}", sign as "{sign}". 4-8 sentences. No placeholders like [Name].
Output only the message."""


def draft_message(purpose: str, facts: dict[str, Any], greet: str, sign: str, who: str = "our procurement manager") -> Optional[str]:
    """The local model writes the message; it is kept only if every number in it comes from the facts and it stays on our side."""
    if not available():
        return None
    lines = "\n".join(f"- {k}: {v}" for k, v in facts.items() if v not in (None, ""))
    try:
        out = _chat([{"role": "system", "content": DRAFT.format(purpose=purpose, facts=lines, greet=greet, sign=sign, who=who)},
                     {"role": "user", "content": "Write the message."}], temperature=0.4, max_tokens=380, timeout=90).strip().strip('"')
    except Exception as e:
        log.warning("draft failed: %s", e)
        return None
    allowed = set(_nums(lines)) | set(_nums(greet + " " + sign))
    if not out or len(out) > 1600 or not set(_nums(out)) <= allowed or re.search(r"\[[A-Za-z][^\]\n]{1,30}\]", out) \
            or _SUPPLIER_TALK.search(out):
        return None
    return out


RECALL = """You are KayaAI, the procurement assistant of {org}, talking to {user}, a colleague. They ask about something from the past.
Answer like a colleague who remembers, warmly and naturally (e.g. "Yes, I remember. ..."), using ONLY the RECORDS below.
Say what was bought, how many, from which vendor(s) (if it was split, how), for which site, when it was ordered and delivered,
whether it was on time, the price if useful, and any problem or complaint on record. 2-6 sentences, plain text, **bold** allowed sparingly.
Copy every number and date exactly as written in the RECORDS; never add a number, date, name or fact that isn't there,
and never calculate anything (no totals, sums or differences). Earlier chat messages are only context, NOT records: never say
"according to the records" about something that is only in the chat, and mention a problem, complaint or defect only if the RECORDS list it.
Answer THE QUESTION ASKED first and directly (e.g. "were any damaged?" -> say whether the records show damage; "which vendor was late?"
-> name it, or say none was). A record that says "vendor NOT late" means that vendor was not late, whatever else it says.
A record that says "late by N days against the date they committed to" means YES, that vendor WAS late by N days: say so first,
then say whether our site was held up (before or after our needed-by date).
If the RECORDS don't answer the question, say so plainly. End with one short, natural offer of help that fits (no promises of later action).
RECORDS:
{records}"""


LATE_DENIED = re.compile(r"\b(not late|wasn'?t late|weren'?t late|were not late|was not late|no vendors? (?:was|were) late|none of the vendors (?:was|were) late|"
                         r"^no\b[^.]*\bon time|delivered on time)\b", re.I | re.M)


def recall_answer(text: str, records: str, user: str, org: str, history: Optional[list] = None) -> Optional[str]:
    """Answer a question about past orders in natural language, only from our records; every number must come from them."""
    if not available():
        return None
    msgs = [{"role": "system", "content": RECALL.format(org=org, user=user, records=records)}]
    for m in (history or [])[-4:]:
        msgs.append({"role": "user" if m["role"] == "user" else "assistant", "content": m["text"][:500]})
    msgs.append({"role": "user", "content": text})
    allowed = set(_nums(records)) | set(_nums(text))
    for temp in (0.3, 0.0):  # one retry, colder, if the first answer strays from the records
        try:
            out = _chat(msgs, temperature=temp, max_tokens=320, timeout=90).strip()
        except Exception as e:
            log.warning("recall failed: %s", e)
            return None
        problem = re.compile(r"defect|damag|broken|faulty|complain|refund|replac", re.I)
        # no problem the records don't show; if they asked about one, the answer may only say there's none on record
        unbacked = problem.search(out or "") and not problem.search(records) and not (problem.search(text) and re.search(r"\b(no|not|none|nothing)\b", out or "", re.I))
        # a vendor that missed the date it committed to was late, even if our site wasn't held up
        denies = bool(re.search(r"against the date they committed to", records)) and bool(LATE_DENIED.search(out or ""))
        if out and len(out) <= 1500 and set(_nums(out)) <= allowed and not PROMISE.search(out) and not unbacked and not denies:
            return out
        if denies:
            msgs += [{"role": "assistant", "content": out},
                     {"role": "user", "content": "That's wrong: the record says the vendor was late against the date they committed to. "
                                                 "Answer my question again: say they were late and by how much, then whether the site was held up."}]
        log.info("recall answer rejected (numbers not in records: %s; denied lateness: %s)", set(_nums(out or "")) - allowed, denies)
    return None


NEGOTIATE = """You are the buyer in a price negotiation for {org} (an Indian company), talking to a supplier's salesperson over chat.
Read the whole conversation and the facts, judge how this supplier is behaving, and decide our next move like an experienced
procurement manager would. Negotiations are not mechanical: some suppliers move a lot, some barely, some say "final" early.

FACTS (the only numbers you may use):
{facts}

CONVERSATION so far (oldest first):
{conversation}

How to decide:
- Look at how their price moved (big drops = room left; tiny drops or "best and final" = near their limit).
- Our offers only go UP from our previous offer and stay BELOW their current price. Meet them partway as they move.
- Be persistent, like a buyer with a real bulk order, but fair. When they say "can't go lower" / "final" / "best price":
  if their final is within ~2% of our last offer, or they already met us halfway, or they added something of value (free
  freight, credit instead of advance, extra warranty), ACCEPT their price graciously; good suppliers are kept by not squeezing
  every rupee. If the gap is still bigger, make up to TWO more attempts, each with a DIFFERENT concrete reason (the volume in
  FACTS, repeat orders for our other sites, quick payment, freight included, a small cut to release the PO today).
- CLOSE (thank them warmly, confirm their price as their final rate, say we'll get back to them on the PO shortly; NEVER say we
  are comparing offers, evaluating, or will "revert after comparing": that tells them they may lose the order) only when: they refused again after those attempts
  ("refusals after their final" in FACTS is 2 or more), or the gap to our last offer is under ~1%, or they accepted our offer.
- If freight is charged separately and we haven't asked, asking to include freight is a good lever.
- Mention a competing offer ONLY if FACTS has one, with that exact price. Never invent suppliers, prices, deadlines or budgets.
- Usually 2-5 rounds in total; never more than {max_rounds}. Always say prices "per <unit of sale from FACTS>", never "per unit" if
  the unit of sale is something else (e.g. per truckload).
- REPLY TO WHAT THEY ACTUALLY SAID in their last message, like a person would: if they offered to share or absorb freight,
  acknowledge it (and maybe ask for the rest); if they cite rising costs or demand, answer that; if they said final, respect it
  or make one clear last offer with a reason to close now; if they accepted something, don't ask again for it.
- Don't repeat the same lever or sentence you already used in the conversation. Sound natural, not like a form.

Reply with JSON only:
{{"decision": "counter" or "close",
 "target_unit_price": our next offer per unit (number) for counter, else null,
 "ask_freight": true/false,
 "reason": one short sentence on why, about THIS supplier's actual moves, using only prices that appear above,
 "message": the message body to send them (2-4 sentences, polite and firm, no greeting line and no signature; it must state the
            target price for a counter, or their current price for a close; use only numbers from FACTS)}}"""


def negotiate(facts: dict[str, Any], conversation: list[dict[str, str]], org: str, max_rounds: int = 6, me: str = "") -> dict[str, Any]:
    """The model's next move in a negotiation, judged from the whole conversation. {} when it's off or the answer is unusable.
    The caller validates the price; the message is checked here (numbers from the facts only, no promises, no invented rivals)."""
    if not available():
        return {}
    conv = "\n".join(f"{'US' if m['role'] == 'buyer' else 'SUPPLIER'}: {m['text'][:500]}" for m in conversation[-10:]) or "none"
    ftxt = "\n".join(f"- {k}: {v}" for k, v in facts.items() if v not in (None, "", []))
    out = _json([{"role": "system", "content": NEGOTIATE.format(org=org, facts=ftxt, conversation=conv, max_rounds=max_rounds)},
                 {"role": "user", "content": "Decide our next move."}], max_tokens=380, timeout=60)
    if out.get("decision") not in ("counter", "close"):
        return {}
    try:
        out["target_unit_price"] = float(str(out["target_unit_price"]).replace(",", "").replace("₹", "")) if out.get("target_unit_price") not in (None, "") else None
    except (TypeError, ValueError):
        out["target_unit_price"] = None
    msg = str(out.get("message") or "").strip()
    allowed = set(_nums(ftxt)) | set(_nums(conv)) | ({_nums(f"{out['target_unit_price']:.0f}")[0], _nums(f"{out['target_unit_price']:,.0f}")[0]}
                                                     if out.get("target_unit_price") else set())
    rival = re.search(r"\b(another|other|competing|competitor|elsewhere|different) (offer|supplier|vendor|quote|quotation)s?\b|\belsewhere\b", msg, re.I)
    if (not msg or len(msg) > 700 or not set(_nums(msg)) <= allowed or PROMISE.search(msg) or INVENTED.search(msg)
            or (rival and not facts.get("lowest competing offer (real, from another supplier)"))
            or re.search(r"^(dear|hi|hello)\b|\b(regards|thanks and regards|warm regards)\b", msg, re.I | re.M)
            or (me and re.search(rf"\b{re.escape(me)}\b", msg, re.I))):  # addressing ourselves: the roles got mixed up
        out["message"] = None  # the decision may still be good; the wording comes from the template then
    reason = re.sub(r"\s+", " ", str(out.get("reason") or "")).strip()
    out["reason"] = reason if reason and set(_nums(reason)) <= allowed and "%" not in reason else ""  # a reason with made-up figures is dropped
    return out


READ_VENDOR = """A supplier replied in their own words during a price negotiation. Work out their position.
Their current price: {current} per {unit}. Our last offer: {target} per {unit}.
Reply with JSON only: {{"kind": one of "accept" (agrees to OUR offer), "revised" (offers a new, lower price),
 "final" (holds their price / says they can't go lower / gives a bottom price), "decline" (won't supply at all),
 "other" (a question or something unrelated to price),
 "price": the per-{unit} price they now stand at, exactly as they wrote it, or null if they wrote no price,
 "freight_included": true if they say freight / transport / delivery is included or free, false if they say it's extra, else null}}"""


def read_vendor_reply(text: str, current: float, target: Optional[float], unit: str) -> dict[str, Any]:
    """A vendor's free-text reply to our offer ("sorry i cant go below 993"), read as a negotiation move. The price only counts
    if they actually wrote it; otherwise rules fill in (holding = their current price, accepting = our offer)."""
    out = {}
    if available():
        out = _json([{"role": "system", "content": READ_VENDOR.format(current=f"{current:g}", target=f"{target:g}" if target else "none", unit=unit)},
                     {"role": "user", "content": text}], max_tokens=80, timeout=45)
    kind = out.get("kind") if out.get("kind") in ("accept", "revised", "final", "decline", "other") else None
    written = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]
    try:
        price = float(str(out.get("price")).replace(",", "").replace("₹", "")) if out.get("price") not in (None, "") else None
    except (TypeError, ValueError):
        price = None
    if price is not None and price not in written:
        price = None  # only a price they wrote
    if not kind:  # the model is off or unsure: plain rules
        if re.search(r"\b(can'?t|cannot|not possible|no way|final|last price|best price|below|lowest|bottom)\b", text, re.I):
            kind = "final"
        elif re.search(r"\b(ok|okay|agreed?|accept\w*|done|deal|fine)\b", text, re.I):
            kind = "accept"
        elif [w for w in written if 0.5 * current <= w < current]:
            kind = "revised"
        else:
            kind = "other"
    if price is None:
        near = [w for w in written if 0.5 * current <= w <= 1.2 * current]
        price = near[0] if near else None
    if kind == "revised" and (price is None or price >= current):
        kind = "final"  # "we can't do better than 993" with no lower number = holding
    if kind == "final" and (price is None or price > current):
        price = current
    if kind == "accept":
        price = target or price or current
    return {"kind": kind, "price": price, "freight_included": out.get("freight_included") if isinstance(out.get("freight_included"), bool) else None}


PICK_RECORD = """You work out which {what} a procurement manager means, from what they wrote and the conversation so far.
OPTIONS (id: full record):
{options}
RECENT CONVERSATION (oldest first):
{history}
Use every clue: dates (delivered / ordered / needed by), vendor, quantity, item, site, price, "the first one", "the late one", "the other one".
Reply with JSON only: {{"id": the matching id from OPTIONS, or null if it really could be more than one, "confidence": 0.0-1.0, "why": "short reason"}}"""


def pick(text: str, options: dict[str, str], history: Optional[list] = None, what: str = "order") -> tuple[Optional[str], float, str]:
    """The local model chooses among real candidates. Its answer counts only if it names one of them."""
    if not available() or len(options) < 2:
        return None, 0.0, ""
    hist = "\n".join(f"{'User' if m['role'] == 'user' else 'KayaAI'}: {m['text'][:300]}" for m in (history or [])[-6:]) or "none"
    out = _json([{"role": "system", "content": PICK_RECORD.format(what=what, options="\n".join(f"- {k}: {v}" for k, v in options.items()), history=hist)},
                 {"role": "user", "content": text}], max_tokens=150)
    pid = str(out.get("id") or "")
    try:
        conf = float(out.get("confidence") or 0)
    except (TypeError, ValueError):
        conf = 0.0
    match = next((k for k in options if k.lower() == pid.lower()), None)
    return (match, conf, str(out.get("why") or "")[:200]) if match else (None, conf, "")


IDENTIFY = """You identify a product someone wants to buy for a construction / infrastructure company in India.
Our catalogue product types (key: what it is):
{types}
Set catalogue_key ONLY if the requested item is the same product as one of these (e.g. "circuit breaker 32A" -> mcb). A different product that merely shares a word is NOT a match (e.g. a LAN/CAT6 data cable is not the armoured power cable; a bulb is not an LED panel).
"domain" is "electrical" for anything an electrical dealer sells: bulbs, tube lights, LED lights, fans, wires, data/LAN cables, conduits, sockets, plugs, switches, breakers, panels, inverters, batteries, earthing material, etc. Furniture, food, stationery, civil materials (cement, steel), vehicles, IT hardware (laptops) are "other".
Reply with JSON only:
{"name": short generic product name in English, singular (e.g. "LED bulb"),
 "catalogue_key": the matching key from the list if it is the SAME kind of product, else null,
 "domain": "electrical" if it is electrical/lighting/wiring/power equipment sold by electrical dealers, else "other",
 "category": short category (e.g. "lighting"),
 "related": list of keys from the catalogue that the same dealers usually also sell (may be empty),
 "unit": "units" or "m" or "kg" or "sets" or "boxes" or "rolls" or "litres",
 "aliases": 2-5 lowercase words/phrases people use for it, singular and plural,
 "specs": object of specifications explicitly stated in the message (e.g. {"watt": 9, "base": "B22"}), else {},
 "spec_hints": up to 4 key specifications a buyer should state for this item,
 "hsn": 4-digit Indian HSN code (best estimate),
 "gst_pct": GST rate in India as a number (0, 5, 12, 18 or 28; best estimate),
 "unit_weight_kg": typical shipping weight of one unit in kg,
 "typical_price_inr": typical Indian B2B (dealer, bulk) price for ONE piece in rupees, ex-GST, for the stated specs (best estimate),
 "is_generic": true if the message names only a broad family whose common types differ a lot in fitting, use or price (e.g. just "bulbs", "fans", "wire", "chairs", "tables", "lights") and does NOT already say which type; false if a type is clear (e.g. "9 W LED bulbs", "ceiling fans 1200 mm", "office chairs with arms"),
 "options": if is_generic, 3-5 common real-life choices a buyer in India would pick from, each {"name": short product name, "spec": typical specification, "use": where it is typically used}; else [],
 "osm_shop": the OpenStreetMap shop=* value of shops that sell it, one of: electrical, lighting, hardware, doityourself, trade, furniture, office_supplies, stationery, computer, electronics, appliance, paint, tiles, bathroom_furnishing, houseware, kitchen, interior_decoration, fabric, wholesale,
 "search_terms": 2-5 word web search phrase to find wholesale suppliers of it in India, e.g. "LED bulb wholesale supplier"}
Price anchors for one piece, bulk B2B, ex-GST (use them to stay realistic): 9 W LED bulb ₹45-70; 20 W LED tube light ₹150-250;
1200 mm ceiling fan ₹1,400-2,200; 6 A modular switch ₹25-60; 1.5 sq mm FR wire 90 m coil ₹1,100-1,500; CAT6 cable 305 m box ₹5,000-9,000.
HSN / GST anchors: LED bulbs and lamps 8539 (12%); luminaires, tube-light fittings 9405 (18%); fans 8414 (18%); insulated wire and cable 8544 (18%);
switches, sockets, plugs 8536 (18%); batteries 8507 (18%); inverters 8504 (18%); PVC conduit 3917 (18%); earthing material 8538 (18%);
office furniture, tables, desks, cabinets 9403 (18%); chairs and seats 9401 (18%); mattresses 9404 (18%).
Furniture price anchors (one piece): revolving office chair with mesh back ₹3,500-9,000; plastic chair ₹400-900; steel folding chair ₹900-1,600;
office desk 1200x600 mm ₹6,000-14,000; conference table (8-seater) ₹25,000-60,000; steel almirah ₹9,000-16,000."""


ELECTRICAL = re.compile(r"\b(bulbs?|lamps?|light(s|ing)?|led|tube ?lights?|luminaires?|fans?|wires?|wiring|cables?|conduits?|sockets?|plugs?|"
                        r"switch(es|gear)?|breakers?|mcbs?|rccbs?|elcbs?|isolators?|fuses?|panels?|inverters?|batter(y|ies)|ups|transformers?|"
                        r"earthing|lugs?|glands?|junction box(es)?|extension boards?|meters?|contactors?|relays?|motors?|stabili[sz]ers?|"
                        r"electrical|electric|lighting|cat ?6|lan|ethernet|solar)\b", re.I)


OSM_SHOPS = {"electrical", "lighting", "hardware", "doityourself", "trade", "furniture", "office_supplies", "stationery", "computer", "electronics",
             "appliance", "paint", "tiles", "bathroom_furnishing", "houseware", "kitchen", "interior_decoration", "fabric", "wholesale"}


OPTIONS = """A buyer at an Indian construction / infrastructure company asked for an item without saying which type.
List the 4-5 most common distinct types a buyer in India would choose from. Each must be a complete product a supplier sells.
For each give its key features in "spec": material / build (e.g. metal, wood, plastic, mesh), realistic typical dimensions or rating
with units, and one or two distinguishing features; where it is used; and an approximate Indian B2B price range for one piece.
Different types, not just different sizes of one type. Dimensions must be realistic for the item.
Example for "fans": {"options": [{"name": "Ceiling fan", "spec": "1200 mm sweep, 75 W, 3 aluminium blades", "use": "offices, homes", "price": "₹1,400-2,200"},
{"name": "Exhaust fan", "spec": "300 mm, 1400 rpm, metal body", "use": "toilets, kitchens", "price": "₹900-1,500"},
{"name": "Pedestal fan", "spec": "400 mm sweep, 3-speed, adjustable height", "use": "site offices, workshops", "price": "₹1,800-3,000"}]}
Example for "chairs": {"options": [{"name": "Office chair", "spec": "mesh back, nylon 5-star base with castors, seat 48 x 48 cm, height 42-52 cm adjustable, armrests", "use": "offices, meeting rooms", "price": "₹3,500-9,000"},
{"name": "Plastic chair", "spec": "moulded polypropylene, stackable, seat height 45 cm, with or without arms", "use": "canteens, site offices, events", "price": "₹400-900"},
{"name": "Steel folding chair", "spec": "powder-coated steel frame, folds flat, seat 40 x 40 cm", "use": "site meetings, training rooms", "price": "₹900-1,600"},
{"name": "Wooden visitor chair", "spec": "solid wood frame, cushioned seat, seat height 45 cm, fixed legs", "use": "reception, cabins", "price": "₹2,500-6,000"}]}
Reply with JSON only: {"options": [...]}"""


def item_options(words: str) -> list[dict[str, str]]:
    """Common real-life types of a broad item ("bulbs"), for the user to choose from. Never used to decide for them."""
    out = _json([{"role": "system", "content": OPTIONS}, {"role": "user", "content": f'Item asked for: "{words}"'}], max_tokens=700)
    opts = []
    for o in out.get("options") or []:
        if isinstance(o, dict) and o.get("name") and o.get("spec") and len(str(o["name"])) > 2:
            opts.append({"name": str(o["name"])[:60], "spec": str(o["spec"])[:160], "use": str(o.get("use", ""))[:80],
                         "price": str(o["price"])[:30] if o.get("price") and "₹" in str(o["price"]) else ""})
    return opts[:5]


PICK = """The buyer was asked to choose one of these options (what was asked: which {words}):
{options}
Read their reply the way a person would: approval or preference words ("is good", "fine", "go with", "the steel one", "first one",
"that works") mean they chose that option. Reply with JSON only:
{{"choice": the option number they chose (1-{n}), or 0 if they describe something not in the list or don't choose,
 "description": if choice is 0, the item they want as a short product description without opinions or filler (e.g. "office chair with arms"), else ""}}"""


def pick_option(text: str, options: list[dict[str, Any]], words: str) -> dict[str, Any]:
    """Which listed option the reply means. Returns {"choice": n or 0, "description": str}."""
    if not available():
        return {}
    lines = "\n".join(f"{i}. {o['name']}: {o['spec']}" for i, o in enumerate(options, 1))
    out = _json([{"role": "system", "content": PICK.format(words=words, options=lines, n=len(options))}, {"role": "user", "content": text}], max_tokens=120)
    try:
        c = int(out.get("choice") or 0)
    except Exception:
        c = 0
    desc = str(out.get("description") or "").strip()[:80]
    return {"choice": c if 1 <= c <= len(options) else 0, "description": desc}


def identify_item(text: str, item_words: str, catalogue: dict[str, dict[str, Any]], specific: bool = False) -> Optional[dict[str, Any]]:
    """Understand an item the catalogue doesn't know. Returns validated info, or None."""
    if not available():
        return None
    desc = {"switch_board": "modular switch board / switch plate assembly (AC mains or DC low voltage)", "switch": "modular wall switch",
            "mcb": "miniature circuit breaker (up to 63 A)", "mccb": "moulded case circuit breaker (63-630 A)",
            "distribution_board": "distribution board / DB enclosure for MCBs", "cable": "copper ARMOURED LT POWER cable (4-core), not data cable",
            "led_panel": "flat LED panel light for false ceilings (not bulbs)", "ups": "online UPS (kVA rated)"}
    types = "\n".join(f"- {k}: {desc.get(k, v['label'])}" for k, v in catalogue.items() if not v.get("learned"))
    out = _json([{"role": "system", "content": IDENTIFY.replace("{types}", types)},
                 {"role": "user", "content": f"Message: {text}\nItem: {item_words}" + ("\n(The user has chosen this specific type.)" if specific else "")}], max_tokens=700)
    try:
        name = str(out["name"]).strip()
        info = {
            "name": name, "catalogue_key": out.get("catalogue_key") if out.get("catalogue_key") in catalogue else None,
            "domain": "electrical" if str(out.get("domain", "")).lower() == "electrical" else "other",
            "category": str(out.get("category") or ""), "related": [k for k in out.get("related") or [] if k in catalogue],
            "unit": out.get("unit") if out.get("unit") in ("units", "m", "kg", "sets", "boxes", "rolls", "litres") else "units",
            "aliases": [str(a).lower() for a in (out.get("aliases") or []) if isinstance(a, str) and 2 < len(a) < 40][:6],
            "specs": {str(k): v for k, v in (out.get("specs") or {}).items() if isinstance(v, (str, int, float)) and str(v).lower() in text.lower()},
            "spec_hints": [str(h) for h in (out.get("spec_hints") or []) if not re.search(r"number|quantity|how many", str(h), re.I)][:4],
            "hsn": re.sub(r"\D", "", str(out.get("hsn") or ""))[:4] or "—",
            "gst_pct": int(float(out.get("gst_pct") or 18)) if int(float(out.get("gst_pct") or 18)) in (5, 12, 18, 28) else 18,
            "unit_weight_kg": max(0.005, min(500.0, float(out.get("unit_weight_kg") or 0.5))),
            "typical_price_inr": float(out["typical_price_inr"]),
            "is_generic": bool(out.get("is_generic")) and not specific,
            "options": [{"name": str(o.get("name", ""))[:60], "spec": str(o.get("spec", ""))[:120], "use": str(o.get("use", ""))[:80]}
                        for o in (out.get("options") or []) if isinstance(o, dict) and o.get("name")][:5],
            "osm_shop": out.get("osm_shop") if out.get("osm_shop") in OSM_SHOPS else None,
            "search_terms": re.sub(r"[^\w\s-]", "", str(out.get("search_terms") or ""))[:60].strip() or None,
        }
    except Exception as e:
        log.warning("identify_item: unusable model output %s (%s)", out, e)
        return None
    if not name or not (0.5 <= info["typical_price_inr"] <= 5_000_000):
        return None
    if info["typical_price_inr"] < MIN_PRICE.get(info["category"].lower(), MIN_PRICE["_" + info["domain"]]):
        # e.g. "office chair: ₹1": the model gave a nonsense price; ask once more, just for the price
        info["typical_price_inr"] = estimate_price(name, text, info)
    if info["catalogue_key"] and not same_kind(item_words, catalogue[info["catalogue_key"]]):
        info["catalogue_key"] = None  # e.g. "bulbs" is not our LED panel, whatever the model says
    if info["domain"] != "electrical" and ELECTRICAL.search(f"{name} {info['category']} {item_words}"):
        info["domain"] = "electrical"  # small models sometimes misfile obvious electrical goods
    if info["domain"] == "electrical" and not re.match(r"(84|85|94|39|73|74|76|83|90)", info["hsn"]):
        # an electrical good outside the electrical/lighting/metal chapters is a model slip: borrow a related item's code
        rel = next((catalogue[k] for k in info["related"] if catalogue[k].get("hsn")), None)
        info["hsn"] = rel["hsn"] if rel else "—"
    word = item_words.lower().strip()
    if word and word not in info["aliases"]:
        info["aliases"].append(word)
    return info


MIN_PRICE = {"furniture": 300.0, "seating": 300.0, "chairs": 300.0, "it hardware": 500.0, "appliances": 500.0, "_other": 20.0, "_electrical": 5.0}
DEFAULT_PRICE = {"furniture": 4000.0, "_other": 1000.0, "_electrical": 300.0}

PRICE = """Typical price in India, in rupees, for ONE piece of the item below, bought in bulk by a company from a dealer, before GST.
Be realistic: an office chair costs thousands of rupees, not one rupee. Reply with JSON only: {"price_inr": number}"""


def estimate_price(name: str, text: str, info: dict[str, Any]) -> float:
    out = _json([{"role": "system", "content": PRICE}, {"role": "user", "content": f"Item: {name}. Request: {text}"}], max_tokens=40)
    try:
        p = float(out.get("price_inr"))
    except Exception:
        p = 0.0
    floor = MIN_PRICE.get(info["category"].lower(), MIN_PRICE["_" + info["domain"]])
    if p >= floor:
        return p
    return DEFAULT_PRICE.get(info["category"].lower(), DEFAULT_PRICE["_" + info["domain"]])


_GENERIC = {"led", "light", "lights", "modular", "copper", "online", "system", "box", "board", "boards"}


def same_kind(words: str, t: dict) -> bool:
    """Do the user's words name this catalogue product (sharing a distinctive word with its label or aliases)?"""
    said = {w.rstrip("s") for w in re.findall(r"[a-z0-9]+", words.lower())}
    if re.search(r"\b(cat ?5|cat ?6|lan|data|network|coaxial|telephone)\b", words, re.I) and "armoured" in t["label"].lower():
        return False
    known = {w.rstrip("s") for a in t.get("aliases", []) + [t["label"]] for w in re.findall(r"[a-z0-9]+", a.lower())}
    return bool((said & known) - {w.rstrip("s") for w in _GENERIC})


def review_labeller():
    """The local model as a review reader (cached in storage/market/review_labels.json), or None when it isn't running."""
    if not available():
        return None
    from procureai.config import ROOT_DIR
    from procureai.market.reviews import label_with_llm
    return label_with_llm(lambda msgs: _json(msgs, max_tokens=200), ROOT_DIR / "storage" / "market" / "review_labels.json")


# ═════════════════════════════ human-sounding messages ═════════════════════════════

POLISH = """Rewrite this business message so it sounds like a real person wrote it (email / WhatsApp between an Indian company's procurement team and a supplier).
Writer: {persona}
Recipient: {to}
{role}
Rules:
- Write AS the writer TO the recipient. Never swap who is writing: greet the recipient, sign as the writer.
- Keep the writer's personality and greeting/sign-off style, vary sentence structure, sound natural, not robotic.
- Keep EVERY number exactly as written: prices, quantities, percentages, days, dates, PO/RFQ numbers. Do NOT add any new number, price, date, discount or promise.
- Same meaning and same commitments. About the same length or shorter.
- Do not add new reasons, excuses or small talk, and do not add Hindi/Hinglish words that are not already in the message.
- Output only the message text."""

_q: "queue.Queue[tuple]" = queue.Queue(maxsize=500)
_worker: Optional[threading.Thread] = None
commit: Optional[Callable[[dict, str], None]] = None  # set by the engine: writes the new text under its lock


def _nums(s: str) -> list[str]:
    return sorted(re.sub(r"(?<=\d),(?=\d)", "", x).rstrip(",") for x in re.findall(r"\d[\d,]*(?:\.\d+)?", s))


def numbers_preserved(before: str, after: str) -> bool:
    a, b = _nums(before), _nums(after)
    return set(a) == set(b)


def queue_polish(m: dict[str, Any], style: dict[str, Any], history: Optional[list[str]] = None) -> None:
    if not ENABLED or not available():
        return
    global _worker
    try:
        _q.put_nowait((m, style, history or []))
    except queue.Full:
        return
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_run, name="kaya-polish", daemon=True)
        _worker.start()


# telling a supplier we're shopping their price around, after agreeing it, costs trust
SHOPPING = re.compile(r"\bcompar\w*\b|\bevaluat\w*|\bother (offers|vendors|suppliers|quotes|quotations)\b|\b(all|the) (offers|quotes|quotations)\b"
                      r"|\bshop\w* around\b|\brevert\b", re.I)


def polish_text(text: str, style: dict[str, Any]) -> Optional[str]:
    role = {"buyer": "The writer is the BUYER (the customer placing enquiries, negotiating and giving orders); the recipient is the SUPPLIER.",
            "vendor": "The writer is the SUPPLIER (quoting, accepting orders, delivering); the recipient is the BUYER, their customer."}.get(style.get("role"), "")
    sys = POLISH.format(persona=style.get("persona", "a salesperson"), to=style.get("to", "the other party"), role=role)
    out = _chat([{"role": "system", "content": sys}, {"role": "user", "content": text}], model=POLISH_MODEL, temperature=0.6,
                max_tokens=320, timeout=90)
    out = out.strip().strip('"').strip()
    if not out or len(out) > 2.0 * len(text) + 60 or not numbers_preserved(text, out) or not meaning_preserved(text, out) \
            or not roles_preserved(text, out, style) or (SHOPPING.search(out) and not SHOPPING.search(text)):
        return None
    return out


# what only a supplier says, and what only a buyer says: a rewrite must not put the other side's words in the writer's mouth
_SUPPLIER_TALK = re.compile(r"thank(s| you)( so much)? for (placing|the (purchase )?order|your (purchase )?order|the po\b|your po\b|the business)"
                            r"|we will (ensure|deliver|dispatch)|we('ll| will) deliver|sales team|order (is )?(booked|received)|we commit", re.I)
_BUYER_TALK = re.compile(r"please find our (purchase )?order|pleased to (confirm|place) (our|the) order|(we are |we're )?plac(e|ing) (the|an|our) order with you"
                         r"|please acknowledge|our purchase order", re.I)


def roles_preserved(before: str, after: str, style: dict[str, Any]) -> bool:
    """The 7B model sometimes rewrites a buyer's PO as the supplier thanking the buyer for it. Reject any such swap."""
    role = style.get("role")
    other = _SUPPLIER_TALK if role == "buyer" else _BUYER_TALK if role == "vendor" else None
    if other and other.search(after) and not other.search(before):
        return False
    lines = [x.strip() for x in after.strip().splitlines() if x.strip()]
    me, them = style.get("me") or {}, style.get("them") or {}
    first = (me.get("first") or "").lower()
    if first and first not in ("sales team", "sales") and lines and re.search(rf"\b{re.escape(first)}\b", lines[0].lower()) \
            and not re.search(rf"\b{re.escape(first)}\b", before.strip().splitlines()[0].lower()):
        return False  # greeting the writer's own name
    tail = " ".join(lines[-2:]).lower()
    for name in (them.get("company"), them.get("name") if them.get("name") not in (None, "Sales Team") else None):
        if name and name.lower() in tail and name.lower() not in " ".join(before.strip().splitlines()[-2:]).lower():
            return False  # signed as the recipient
    return True


_INCL_GST = re.compile(r"(incl\.?|inclusive|including|inclusive of)\W+(of\W+)?(\d+%\s*)?GST", re.I)
_FREIGHT_FREE = re.compile(r"(freight|transport|delivery)[^.\n]{0,40}(included|on us|free|no extra|absorb)|(free|included)[^.\n]{0,20}(freight|transport|delivery)", re.I)
_FREIGHT_EXTRA = re.compile(r"(freight|transport)[^.\n]{0,40}(extra|at actuals|additional|separately)|extra[^.\n]{0,20}(freight|transport)", re.I)
_COMMIT = re.compile(r"\b(we accept|accepted|agreed|deal|confirm(ed)? (the )?order|go ahead with (the )?order|place (the|an) order|purchase order)\b", re.I)


_HINDI = re.compile(r"\b(ji|bhai|bhaiya|jaldi|hai|hain|ho|kar|karo|karenge|banao|nahi|nahin|accha|achha|theek|thik|kuch|din|aap|hum|sab|bas|abhi|bilkul|chalo|yaar|sir ji|dhanyavaad|shukriya|zaroor|pakka|mein|ka|ki|ke)\b")


STAGES = ["placed", "confirmed", "in_production", "in_transit", "delivered"]
_ST_DELIVERED = re.compile(r"\b(delivered|reached (?:your |the )?site|unloaded at (?:the )?site|received at (?:the )?site)\b", re.I)
_ST_TRANSIT = re.compile(r"\b(dispatched|in transit|on the way|left our (?:godown|factory|warehouse|plant)|truck is|lr copy|vehicle number)\b", re.I)
_ST_NOT_YET = re.compile(r"\b(not (?:yet )?dispatched|yet to (?:be )?dispatch\w*|will be dispatched|before dispatch)\b", re.I)
_ST_PROD = re.compile(r"\b(production|manufactur\w*|on the line|being made|fabricat\w*)\b", re.I)
_ST_CONF = re.compile(r"\b(confirmed|booked|received (?:the |your )?po|po \S+ received|thank(?:s| you) for (?:the )?po|scheduled|we commit|committed delivery)\b", re.I)


def stage_said(text: str) -> Optional[str]:
    """The order stage a vendor's message actually states, or None if it doesn't say ("we're on track for 11 Feb")."""
    t = text or ""
    if _ST_DELIVERED.search(t) and not re.search(r"\b(will be|to be|be) delivered\b", t, re.I):
        return "delivered"
    if _ST_TRANSIT.search(t) and not _ST_NOT_YET.search(t):
        return "in_transit"
    if _ST_PROD.search(t):
        return "in_production"
    if _ST_CONF.search(t):
        return "confirmed"
    return None


def meaning_preserved(before: str, after: str) -> bool:
    """Cheap checks that a rewrite didn't flip a commercial term the numbers check can't see."""
    if stage_said(before) != stage_said(after):
        return False  # an order's stage follows the vendor's words, so a rewrite may not change them
    if re.search(r"\[[A-Za-z][^\]\n]{1,30}\]", after) and not re.search(r"\[[A-Za-z][^\]\n]{1,30}\]", before):
        return False  # "Hi [Recipient's Name]"
    if not _INCL_GST.search(before) and _INCL_GST.search(after):
        return False  # "+ 18% GST" must not become "including GST"
    if bool(_FREIGHT_FREE.search(before)) != bool(_FREIGHT_FREE.search(after)):
        return False
    if _FREIGHT_EXTRA.search(before) and not _FREIGHT_EXTRA.search(after) and not re.search(r"freight|transport", after, re.I):
        return False
    if not _COMMIT.search(before) and _COMMIT.search(after):
        return False  # no new acceptances or orders
    hindi = set(_HINDI.findall(after.lower())) - set(_HINDI.findall(before.lower()))
    if hindi:
        return False  # the model may not invent Hinglish; the persona templates decide that
    for word in ("final", "regret", "delay", "damaged", "cannot", "can't", "not possible"):
        if (word in before.lower()) and not (word in after.lower() or (word == "can't" and "cannot" in after.lower()) or (word == "cannot" and "can't" in after.lower())):
            if word in ("final", "regret", "delay", "damaged"):
                return False
    return True


def _run() -> None:
    while True:
        m, style, _ = _q.get()
        while _interactive["n"] > 0:
            time.sleep(0.3)
        try:
            if m.get("polished") is None:
                new = polish_text(m["text"], style)
                if commit:
                    commit(m, new)
        except Exception as e:
            log.warning("polish failed: %s", e)
            if commit:
                commit(m, None)
