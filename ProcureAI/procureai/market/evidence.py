"""Evidence a manager found about a vendor elsewhere (Google Maps, Justdial, IndiaMART...) and pasted in.

KayaAI can't read Google or Justdial pages itself (they need an official API key or block automated reading), but a person
can. What they paste is parsed into public ratings ("4.9/5 Justdial · 200 votes"), review texts, phone numbers and an
address, stored per vendor, and used by the trust score like any other rating source. It is always labelled as pasted
by a person, with the source they named, and never sent anywhere.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from typing import Any, Callable, Optional
from uuid import uuid4

from procureai.config import ROOT_DIR

STORAGE = ROOT_DIR / "storage"

FILE = STORAGE / "market" / "vendor_evidence.json"
_LOCK = threading.RLock()
_cache: Optional[dict[str, list[dict[str, Any]]]] = None
version = 0

SOURCES = {"google": "Google", "justdial": "Justdial", "jd": "Justdial", "indiamart": "IndiaMART", "tradeindia": "TradeIndia",
           "sulekha": "Sulekha", "facebook": "Facebook", "magicpin": "magicpin", "nobroker": "NoBroker", "urbancompany": "Urban Company"}
_SRC = re.compile(r"\b(" + "|".join(sorted(SOURCES, key=len, reverse=True)) + r")\b", re.I)
_RATING = re.compile(r"(?<![\d.])([0-4](?:\.\d)?|5(?:\.0)?)\s*(?:/\s*5|out of 5|\s?(?:★|⭐|stars?))(?![\d])", re.I)
_BARE_RATING = re.compile(r"^\s*([0-4]\.\d|5\.0)\s*$")
_COUNT = re.compile(r"\(?\b(\d[\d,]*)\s*\+?\s*(votes?|ratings?|reviews?)\b", re.I)
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?0?[6-9]\d{4}[\s-]?\d{5}(?!\d)|(?<!\d)0\d{2,4}[\s-]?\d{6,8}(?!\d)")
_PIN = re.compile(r"\b[1-8]\d{5}\b")
_QUOTED = re.compile(r"[“\"]([^”\"]{20,800})[”\"]")


def load() -> dict[str, list[dict[str, Any]]]:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
        except Exception:
            _cache = {}
    return _cache


def reset_cache() -> None:
    global _cache, version
    _cache = None
    version += 1


def for_vendor(vid: str) -> list[dict[str, Any]]:
    return list(load().get(vid, []))


def digits(phone: Optional[str]) -> str:
    d = re.sub(r"\D", "", phone or "")
    return d[-10:]


def parse(text: str, source_hint: Optional[str] = None) -> dict[str, Any]:
    """Ratings, reviews, phones and an address from pasted text. Only what is literally there."""
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    ratings: list[dict[str, Any]] = []
    used: set[int] = set()
    for i, ln in enumerate(lines):
        m = _RATING.search(ln) or _BARE_RATING.match(ln)
        if not m:
            continue
        near = " ".join(lines[max(0, i - 1): i + 2])
        src = _SRC.search(ln) or _SRC.search(near)
        cnt = _COUNT.search(ln) or _COUNT.search(" ".join(lines[i: i + 2]))
        if not src and not cnt and not source_hint:
            continue  # a lone "4 stars" inside a review isn't a public rating
        name = SOURCES[src.group(1).lower()] if src else (source_hint or "Pasted")
        r = {"source": name, "value": float(m.group(1)), "best": 5, "count": int(cnt.group(1).replace(",", "")) if cnt else None}
        if not any(x["source"] == r["source"] and x["value"] == r["value"] for x in ratings):
            ratings.append(r)
            used.add(i)
    reviews: list[dict[str, Any]] = []
    for m in _QUOTED.finditer(text):
        reviews.append({"text": m.group(1).strip(), "rating": None, "by": None})
    if not reviews:  # unquoted: bullet lines or longer sentences that aren't ratings, phones or addresses
        for i, ln in enumerate(lines):
            body = re.sub(r"^[-•*·]\s*", "", ln)
            if i in used or _PHONE.search(body) or _PIN.search(body) or len(body.split()) < 6:
                continue
            reviews.append({"text": body[:800], "rating": None, "by": None})
    phones = []
    for m in _PHONE.finditer(text):
        d = digits(m.group(0))
        if len(d) == 10 and m.group(0).strip() not in phones and d not in [digits(p) for p in phones]:
            phones.append(m.group(0).strip())
    address = next((ln for ln in lines if _PIN.search(ln) and not _PHONE.fullmatch(ln.strip())), None) or \
        next((ln for ln in lines if re.search(r"\b(road|rd|marg|nagar|chowk|wadi|vadi|peth|midc|sector|plot|gali)\b", ln, re.I)
              and len(ln) < 160 and not _QUOTED.search(ln)), None)
    if address:
        reviews = [r for r in reviews if r["text"] != address]
    return {"ratings": ratings, "reviews": reviews[:20], "phones": phones[:4], "address": address}


LLM_PROMPT = """A purchase manager pasted text they copied from review sites (Google Maps, Justdial, IndiaMART...) about the business "{name}".
Extract ONLY what is literally in the text. Reply with JSON:
{{"ratings": [{{"source": site name, "value": stars, "best": 5, "count": number of votes/ratings or null}}],
 "reviews": [{{"text": the review exactly as written, "rating": stars or null, "by": reviewer name or null}}],
 "phones": [phone numbers], "address": the business address or null}}
Text:
<<<
{text}
>>>"""


def parse_llm(text: str, name: str, chat_json: Callable[[list], dict]) -> Optional[dict[str, Any]]:
    """Language-model reading of messy pastes; every value is checked against the pasted text before it's kept."""
    try:
        out = chat_json([{"role": "user", "content": LLM_PROMPT.format(name=name, text=text[:6000])}])
    except Exception:
        return None
    if not isinstance(out, dict):
        return None
    flat = re.sub(r"\s+", " ", text).lower()

    def there(s: Any) -> bool:
        return isinstance(s, str) and len(s) > 3 and re.sub(r"\s+", " ", s).lower()[:60] in flat

    ratings = []
    for r in out.get("ratings") or []:
        try:
            val = float(r["value"])
        except Exception:
            continue
        if 0 < val <= 5 and str(r["value"]).rstrip("0").rstrip(".") in text:
            cnt = r.get("count")
            cnt = int(cnt) if isinstance(cnt, (int, float)) and str(int(cnt)) in text.replace(",", "") else None
            src = SOURCES.get(str(r.get("source") or "").lower().replace(" ", ""), str(r.get("source") or "Pasted")[:30])
            ratings.append({"source": src, "value": val, "best": 5, "count": cnt})
    reviews = [{"text": r["text"].strip()[:800], "rating": r.get("rating") if isinstance(r.get("rating"), (int, float)) and 0 < r["rating"] <= 5 else None,
                "by": r["by"] if there(r.get("by")) else None}
               for r in out.get("reviews") or [] if isinstance(r, dict) and there(r.get("text")) and len(r["text"]) > 15]
    phones = [p for p in out.get("phones") or [] if isinstance(p, str) and len(digits(p)) == 10 and digits(p) in re.sub(r"\D", "", text)]
    addr = out.get("address") if there(out.get("address")) else None
    return {"ratings": ratings, "reviews": reviews[:20], "phones": phones[:4], "address": addr}


def add(vid: str, text: str, source: Optional[str], added_by: str, url: Optional[str] = None,
        chat_json: Optional[Callable[[list], dict]] = None, name: str = "") -> dict[str, Any]:
    text = (text or "").strip()[:12000]
    if not text:
        raise ValueError("Paste the ratings or reviews you found.")
    got = parse(text, source)
    if chat_json:
        llm = parse_llm(text, name, chat_json)
        if llm:  # keep the union; rules win on ratings (exact), the model often separates reviews better
            have = {(r["source"], r["value"]) for r in got["ratings"]}
            got["ratings"] += [r for r in llm["ratings"] if (r["source"], r["value"]) not in have]
            if len(llm["reviews"]) >= len(got["reviews"]):
                got["reviews"] = llm["reviews"]
            got["phones"] = got["phones"] or llm["phones"]
            got["address"] = got["address"] or llm["address"]
    if not (got["ratings"] or got["reviews"] or got["phones"] or got["address"]):
        raise ValueError("I couldn't find a rating (like “4.9/5 Justdial · 200 votes”), a review, a phone number or an address in that text.")
    entry = {"id": f"EV-{datetime.now().strftime('%y%m%d%H%M%S')}-{uuid4().hex[:4]}", "added_at": datetime.now().isoformat(timespec="seconds"),
             "added_by": added_by, "source": source or (got["ratings"][0]["source"] if got["ratings"] else "Pasted"), "url": url,
             "text": text, **got}
    with _LOCK:
        global version
        load().setdefault(vid, []).append(entry)
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(load(), indent=1, ensure_ascii=False), encoding="utf-8")
        version += 1
    return entry


def add_found(vid: str, found: dict[str, Any], by: str) -> Optional[dict[str, Any]]:
    """Ratings and reviews KayaAI found online for this business (a lookup by its name and location). Stored like pasted
    evidence, so it can be seen and deleted on the vendor page, but labelled as found online with its source page.
    The same page found again replaces its older entry."""
    if not (found.get("ratings") or found.get("reviews")):
        return None
    entry = {"id": f"EV-{datetime.now().strftime('%y%m%d%H%M%S')}-{uuid4().hex[:4]}", "added_at": datetime.now().isoformat(timespec="seconds"),
             "added_by": by, "source": found["source"], "url": found.get("url"), "text": "", "found_online": True,
             "ratings": found.get("ratings") or [], "reviews": [r for r in found.get("reviews") or [] if len(r.get("text") or "") > 10][:10],
             "phones": found.get("phones") or [], "address": found.get("address")}
    if (found.get("url") or found["source"]) in {x for x in load().get("_rejected", {}).get(vid, [])}:
        return None  # a person removed this match before: it was the wrong business
    with _LOCK:
        global version
        items = [e for e in load().get(vid, []) if not (e.get("found_online") and e["source"] == entry["source"])]
        load()[vid] = items + [entry]
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(load(), indent=1, ensure_ascii=False), encoding="utf-8")
        version += 1
    return entry


def remove(vid: str, eid: str) -> bool:
    global version
    with _LOCK:
        items = load().get(vid, [])
        keep = [e for e in items if e["id"] != eid]
        if len(keep) == len(items):
            return False
        for e in items:
            if e["id"] == eid and e.get("found_online"):
                load().setdefault("_rejected", {}).setdefault(vid, []).append(e.get("url") or e["source"])
        load()[vid] = keep
        FILE.write_text(json.dumps(load(), indent=1, ensure_ascii=False), encoding="utf-8")
        version += 1
        return True


def apply(v: dict[str, Any]) -> dict[str, Any]:
    """The vendor record with pasted evidence folded in (ratings, reviews, phones, address checks)."""
    ev = load().get(v["id"]) if v["id"] != "_rejected" else None
    if not ev:
        return v
    v = dict(v)
    v["public_ratings"] = [dict(r, pasted=not e.get("found_online"), found_online=bool(e.get("found_online")), url=e.get("url"), added_at=e["added_at"])
                           for e in ev for r in e["ratings"]]
    seen = {r["text"][:80] for r in v.get("reviews", [])}
    extra = []
    for e in ev:
        for i, r in enumerate(e["reviews"]):
            if r["text"][:80] in seen:
                continue
            seen.add(r["text"][:80])
            extra.append({"id": f"{v['id']}-{e['id']}-{i + 1}", "by": r.get("by") or f"{e['source']} reviewer", "rating": r.get("rating"),
                          "date": r.get("date") or e["added_at"][:10], "text": r["text"], "source": e.get("url") or e["source"],
                          "pasted": not e.get("found_online"), "found_online": bool(e.get("found_online")), "synthetic": False})
    v["reviews"] = list(v.get("reviews", [])) + extra
    known = digits((v.get("contact") or {}).get("phone"))
    phones = [p for e in ev for p in e["phones"]]
    addr = next((e["address"] for e in reversed(ev) if e.get("address")), None)
    v["evidence"] = {"entries": len(ev), "sources": sorted({e["source"] for e in ev}), "phones": phones, "address": addr,
                     "phone_mismatch": bool(known and phones and known not in [digits(p) for p in phones])}
    return v
