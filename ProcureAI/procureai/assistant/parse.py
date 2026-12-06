"""Understand what the buyer typed: a requirement, an answer to a question, or a request
(status, vendor trust, delivery, change of deadline, approval)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Optional

from procureai.market import db, projects
from procureai.llm.provider import get_llm_provider

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

YES = re.compile(r"^\s*(yes|yep|yeah|y|ok|okay|sure|approve[d]?|confirm(ed)?|go ahead|proceed|send( it| them)?|place( the)? orders?|do it|looks good|correct|please do)\b[\s.!]*$", re.I)
NO = re.compile(r"^\s*(no|nope|reject|cancel|stop|hold|don'?t|do not|not now|wait)\b", re.I)

INTENTS = [
    ("status", re.compile(r"\b(status|update|progress|where are we|what'?s happening|how is .* going|any (news|quot))", re.I)),
    ("trust", re.compile(r"\b(authentic|authenticity|trust(worthy|ed)?|reliab|genuine|reviews?|reputation|track record|past experience|history with|legit)", re.I)),
    ("delivery", re.compile(r"\b(deliver(y|ies)|shipment|dispatch|eta|arriv|where is (my|the) order|tracking)\b", re.I)),
    ("thread", re.compile(r"\b(conversations?|chats?|negotiation|quote|quotation|offer|communications?|messages?|records?|emails?|mails?|correspondence|talks?|transcript)\b.*\b(from|with|of|by|to)\b", re.I)),
    ("plan", re.compile(r"\b(recommend|best option|plan|split|who should we|place (the )?order|evaluate now|close (the )?bidding)\b", re.I)),
    ("help", re.compile(r"^\s*(help|what can you do|\?)\s*$", re.I)),
]


QUESTION = re.compile(r"^\s*(what|why|how|which|who|when|is|are|can|could|should|does|do|explain|tell me|difference)\b|\?\s*$", re.I)


def is_question(text: str) -> bool:
    """A question (not an instruction). Requirements are rarely phrased as questions."""
    return bool(QUESTION.search(text)) and not re.search(r"\b(i|we)\s+(need|want|require)\b", text, re.I)


def intent(text: str) -> Optional[str]:
    for name, rx in INTENTS:
        if rx.search(text):
            return name
    return None


def parse_number(s: str) -> Optional[float]:
    s = s.strip().lower().replace(",", "")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|l|k|thousand|crores?|cr|million|m)?", s)
    if not m:
        return None
    mult = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5, "k": 1e3, "thousand": 1e3,
            "crore": 1e7, "crores": 1e7, "cr": 1e7, "million": 1e6, "m": 1e6}.get(m.group(2) or "", 1)
    return float(m.group(1)) * mult


NUM = r"(\d[\d,]*(?:\.\d+)?\s*(?:lakhs?|lacs?|k|thousand|crores?|million)?)"


def find_product(text: str) -> Optional[str]:
    m = find_product_match(text)
    return m[0] if m else None


def find_product_match(text: str) -> Optional[tuple[str, str]]:
    """(product type, the alias that matched)."""
    low = text.lower()
    best = None
    for key, pt in db.product_types().items():
        for a in pt["aliases"] + [pt["label"].lower()]:
            if re.search(rf"\b{re.escape(a)}(?:e?s)?\b", low) and (best is None or len(a) > len(best[1])):
                best = (key, a)
    return best


_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"


_MONEY_BITS = re.compile(r"(?:₹|\brs\.?|\binr)\s*\d[\d,]*(?:\.\d+)?|\b(?:budget|price|rate|cost|costs|priced)\s*(?:is|of|=|:|around|about|upto|up to)?\s*\d[\d,]*(?:\.\d+)?"
                         r"|\b\d[\d,]*(?:\.\d+)?\s*(?:/-|rupees|rs\b|₹|(?:per|/|a|each)\s+(?:unit|piece|pc|chair|item|no|nos|each)\b|each\b)", re.I)


def no_money(text: str) -> str:
    """The text without prices and budgets, so "my budget is 3000 per chair" has no quantity in it."""
    return _MONEY_BITS.sub(" ", text)


CHOICE_ONLY = re.compile(r"\s*(?:the\s+)?(?:option|no\.?|number|#)?\s*\d{1,2}\s*(?:st|nd|rd|th)?\s*(?:one|option)?\s*(?:please|pls)?\s*[.!]?\s*", re.I)


def bare_quantity(text: str) -> Optional[int]:
    """A lone number in a reply to "how many?" ("plastic ones, 200, for chakan by 20 jan"): dates, ratings, sizes,
    durations, PIN codes and option numbers at the very start are not quantities. Only used while the quantity is missing."""
    t = no_money(text).lower()
    t = re.sub(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:of\s+)?{_MON}\b|\b{_MON}\s*\d{{1,2}}(?:st|nd|rd|th)?\b|\b\d{{1,4}}[/-]\d{{1,2}}(?:[/-]\d{{2,4}})?\b", " ", t)
    t = re.sub(r"\b\d+(?:\.\d+)?\s*(?:kv|v|a|ka|kva|w|mm|cm|m|kg|%|sq\.?\s?mm|days?|weeks?|months?|years?|hrs?|hours?|rs|inr|k|lakhs?|cr)\b", " ", t)
    t = re.sub(r"(?:₹|rs\.?|inr)\s*\d[\d,]*", " ", t)
    t = re.sub(r"^\s*(?:option\s*|#)?\d\b(?=\s*[,.)-]?\s*[a-z])", " ", t)  # "2, plastic" = option 2
    t = re.sub(r"\b\d+\s*(?:st|nd|rd|th)\b", " ", t)  # "1st", "the 2nd one": an option picked, not a count
    nums = [int(x.replace(",", "")) for x in re.findall(r"(?<![\d.])\d[\d,]*(?![\d.])", t)]
    nums = [n for n in nums if 0 < n < 10_000_000 and not (100000 <= n <= 899999 and len(str(n)) == 6)]
    return nums[0] if len(nums) == 1 else None


def strip_item(text: str) -> str:
    """The text without the item's own words, so "office chairs" doesn't point at the "Office Block" site."""
    m = find_product_match(text)
    if not m:
        return text
    words = set(m[1].split()) | set(db.product_types()[m[0]]["label"].lower().split())
    return " ".join(w for w in re.findall(r"[\w-]+", text) if w.lower().rstrip("s") not in {x.rstrip("s") for x in words})


def generic_match(text: str) -> Optional[tuple[str, str]]:
    """A broad word that only partly names a type we learned earlier ("chairs" vs "Office chair", "table" vs "Desk table").
    The user hasn't said which kind, so it must be asked, not assumed. Returns (product type, the word used)."""
    m = find_product_match(text)
    if not m:
        return None
    key, alias = m
    pt = db.product_types()[key]
    label = pt["label"].lower()
    if not pt.get("learned") or len(alias.split()) >= len(label.split()) or re.search(rf"\b{re.escape(label)}", text.lower()):
        return None
    w = re.search(rf"\b{re.escape(alias)}(?:e?s)?\b", text.lower())
    before = re.findall(r"[a-z]+", text.lower()[: w.start()]) if w else []
    if before and before[-1] not in _PLAIN:
        return None  # "plastic chairs", "steel chairs": the user already said which kind
    return key, w.group(0) if w else alias


_PLAIN = {"some", "the", "a", "an", "few", "many", "any", "more", "new", "our", "my", "of", "for", "want", "need", "order", "buy", "get",
          "and", "units", "nos", "pcs", "these", "those", "them", "few", "couple", "lot", "lots", "dozen", "hundred", "thousand", "lakh",
          "k", "about", "around", "approx", "need", "wanted", "require", "procure", "purchase", "us", "me", "with", "to", "i", "we", "x"}


_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATES = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:of\s+)?{_MONTH}(?:\s*,?\s*\d{{2,4}})?\b|\b{_MONTH}\s*\d{{1,2}}(?:st|nd|rd|th)?(?:\s*,?\s*\d{{2,4}})?\b"
                    r"|\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b", re.I)


def no_dates(text: str) -> str:
    """The text without dates ("by 15 Nov", "Nov 15th", "15/11/2028"): a date is never a quantity."""
    return _DATES.sub(" ", text)


_PACKS = {"bag": "bags", "box": "boxes", "tonne": "tonnes", "ton": "tonnes", "bundle": "bundles", "roll": "rolls", "sheet": "sheets",
          "carton": "cartons", "packet": "packets", "truckload": "truckloads", "truck": "truckloads", "litre": "litres", "liter": "litres",
          "metre": "metres", "meter": "metres", "cft": "cu ft", "cum": "cu m", "sqft": "sq ft"}


def find_unit(text: str) -> Optional[str]:
    """The unit the user counts in ("500 bags of cement", "20 tonnes"), when it isn't plain units/pieces."""
    m = re.search(r"\b\d[\d,.]*\s*k?\s*(bags?|box(?:es)?|tonnes?|tons?|bundles?|rolls?|sheets?|cartons?|packets?|truckloads?|trucks?|litres?|liters?"
                  r"|metres?|meters?|cft|cu\.?\s?m|sq\.?\s?ft)\b", no_dates(no_money(text)), re.I)
    if not m:
        return None
    w = re.sub(r"[\s.]", "", m.group(1).lower())
    return _PACKS.get(w) or _PACKS.get(w.rstrip("s")) or _PACKS.get(re.sub(r"es$", "", w)) or w


def find_quantity(text: str, ptype: Optional[str]) -> Optional[int]:
    text = no_dates(no_money(text))
    t = re.sub(r"(\d+(?:\.\d+)?)\s*(kv|v|a|ka|kva|w|sq\.?\s?mm|mm2|days?|weeks?|months?|-?way|-?module|-?pole|p|c)\b", " ", text, flags=re.I)
    pats = [rf"\b{NUM}\s*(?:units?|nos?\.?|pcs|pieces|numbers|sets|metres?|meters?|m|bags?|boxes|tonnes?|tons?|bundles?|rolls?|sheets?|cartons?|packets?|truckloads?|trucks?|cu\.?\s?m|sq\.?\s?ft|cft|litres?|liters?)\b",
            rf"\b(?:qty|quantity)\s*[:=]?\s*{NUM}",
            rf"\b(?:make it|change (?:it|the quantity|quantity|qty) to|quantity to|qty to|increase to|reduce to)\s+{NUM}",
            rf"\b(?:order|buy|need|want|procure|purchase|require|get)\s+(?:about\s+|around\s+)?{NUM}\b",
            rf"\b{NUM}\s*(?:x|×)\s"]
    if ptype:
        aliases = sorted(db.product_types()[ptype]["aliases"], key=len, reverse=True)
        pats.append(rf"\b{NUM}\s+(?:[\w-]+\s+){{0,3}}?(?:{'|'.join(re.escape(a) for a in aliases)})")
        pats.append(rf"\b{NUM}\s+(?:{'|'.join(re.escape(a) for a in aliases)})")
    for p in pats:
        for m in re.finditer(p, t, re.I):
            if _NEGATED.search(t[max(0, m.start() - 25):m.start()]):
                continue  # "not 1 unit, 20 trucks" / "instead of 50, make it 500": the number being corrected
            n = parse_number(m.group(1))
            if n and n >= 1:
                return int(n)
    return None


_NEGATED = re.compile(r"(?:\bnot|\bno|\bnt|n't|\binstead of|\brather than|\bnot even|\bfrom)\s*(?:just\s+|only\s+|the\s+)?$", re.I)


def find_specs(text: str, ptype: Optional[str]) -> tuple[dict[str, Any], list[str]]:
    specs: dict[str, Any] = {}
    notes: list[str] = []
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(kv|v|volts?)\b", text, re.I):
        specs["voltage_v"] = float(m.group(1)) * (1000 if m.group(2).lower() == "kv" else 1)
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(?:a|amps?|amperes?)\b", text, re.I):
        specs["current_a"] = float(m.group(1))
    if m := re.search(r"(\d+(?:\.\d+)?)\s*ka\b", text, re.I):
        specs["breaking_ka"] = float(m.group(1))
    if m := re.search(r"\b([1-4])\s*-?\s*(?:p|pole|poles)\b", text, re.I):
        specs["poles"] = int(m.group(1))
    if m := re.search(r"(\d+(?:\.\d+)?)\s*kva\b", text, re.I):
        specs["kva"] = float(m.group(1))
    if m := re.search(r"(\d+)\s*(?:w|watts?)\b", text, re.I):
        specs["watt"] = int(m.group(1))
    if m := re.search(r"\b(B22|E27|E14|GU10|G13|G5)\b", text, re.I):
        specs["base"] = m.group(1).upper()
    if m := re.search(r"\b(\d{4})\s*k\b", text, re.I):
        specs["colour_temp_k"] = int(m.group(1))
    if m := re.search(r"\b(warm white|cool white|daylight|neutral white)\b", text, re.I):
        specs["colour"] = m.group(1).lower()
    if m := re.search(r"(\d+)\s*(?:sq\.?\s?mm|sqmm|mm2|mm²)", text, re.I):
        specs["size_sqmm"] = int(m.group(1))
    if m := re.search(r"\b(\d)\s*(?:c|core)\b", text, re.I):
        specs["cores"] = int(m.group(1))
    if m := re.search(r"(\d+)\s*-?\s*way\b", text, re.I):
        specs["ways"] = int(m.group(1))
    if m := re.search(r"(\d+)\s*-?\s*(?:module|modules|m)\b", text, re.I):
        specs["modules"] = int(m.group(1))
    if re.search(r"\bdc\b", text, re.I):
        specs["supply"] = "DC"
    elif re.search(r"\bac\b", text, re.I):
        specs["supply"] = "AC"
    if re.search(r"\b(tpn|three[- ]phase|3[- ]phase)\b", text, re.I):
        specs["phase"] = "TPN"
    elif re.search(r"\b(spn|single[- ]phase|1[- ]phase)\b", text, re.I):
        specs["phase"] = "SPN"
    if ptype == "cable" and "cores" not in specs and "size_sqmm" in specs:
        specs["cores"] = 4
        notes.append("Assumed 4-core (the only armoured cable type in the database)")
    if ptype in ("switch_board", "switch") and "supply" not in specs and "voltage_v" in specs:
        specs["supply"] = "DC" if specs["voltage_v"] < 50 else "AC"
        notes.append(f"Assumed {specs['supply']} supply because {specs['voltage_v']:g} V is "
                     + ("extra-low voltage" if specs["supply"] == "DC" else "mains voltage") + ". Say \"AC\" or \"DC\" to change.")
    rules = db.product_types()[ptype]["rules"] if ptype else None
    if rules:
        specs = {k: v for k, v in specs.items() if k in rules}
    for k in ("voltage_v", "current_a", "breaking_ka", "kva"):
        if k in specs and float(specs[k]).is_integer():
            specs[k] = int(specs[k])
    return specs, notes


_WORDNUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
            "twelve": 12, "couple of": 2, "a couple of": 2, "few": 3, "a few": 3}


def _end_of_month(d: datetime) -> datetime:
    nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return (nxt - timedelta(days=1)).replace(hour=17, minute=0, second=0, microsecond=0)


def find_deadline(text: str, now: datetime) -> Optional[datetime]:
    """Dates as people write them: "in 6 weeks", "within a month", "by next month", "next week", "end of this month",
    "by 15 Jan", "mid Feb", "by March", "2027-01-15", "tomorrow", "in a couple of weeks"."""
    low = text.lower()
    low = re.sub(r"\b(respond|response|reply|replies|quotes?|quotations?|bids?|offers?)\b[^.,;]{0,25}?\b(by|before|until|till|due( by| on)?)\b\s+[^.,;]+", " ", low)
    num = r"(\d+|a couple of|couple of|a few|few|an?|one|two|three|four|five|six|seven|eight|nine|ten|twelve)"
    if m := re.search(rf"\b(?:in|within|inside|next|deadline(?: is)?|by|over|after)\s+(?:the\s+)?(?:next\s+)?{num}\s*(days?|weeks?|wks?|months?|fortnights?)\b", low) \
            or re.search(rf"\b{num}\s*(days?|weeks?|wks?|months?|fortnights?)\b", low):
        g = m.group(1)
        n = _WORDNUM.get(g) or (int(g) if g.isdigit() else 1)
        unit = m.group(2)
        days = n * (30 if unit.startswith("month") else 14 if unit.startswith("fortnight") else 7 if unit.startswith("w") else 1)
        return now + timedelta(days=days)
    if re.search(r"\b(end of|by the end of)\s+(the\s+)?next month\b", low):
        return _end_of_month(_end_of_month(now) + timedelta(days=1))
    if re.search(r"\b(end of|by the end of)\s+(this|the)\s+month\b|\bmonth[- ]end\b", low):
        e = _end_of_month(now)
        return e if e > now + timedelta(days=2) else _end_of_month(e + timedelta(days=1))
    if re.search(r"\b(next|within a|in a|by next|a)\s+month\b|\bnext month\b", low):
        return now + timedelta(days=30)
    if re.search(r"\bnext week\b", low):
        return now + timedelta(days=7)
    if re.search(r"\bfortnight\b", low):
        return now + timedelta(days=14)
    if re.search(r"\bday after tomorrow\b", low):
        return now + timedelta(days=2)
    if re.search(r"\btomorrow\b", low):
        return now + timedelta(days=1)
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", low):
        return now.replace(year=int(m.group(1)), month=int(m.group(2)), day=int(m.group(3)), hour=17, minute=0)
    if m := re.search(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})\b", low):  # 15/01/2027 (Indian day/month order)
        y = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
        try:
            return now.replace(year=y, month=int(m.group(2)), day=int(m.group(1)), hour=17, minute=0, second=0, microsecond=0)
        except ValueError:
            return None
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?:,?\s+(\d{4}))?", low) or \
        re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?", low)
    if m:
        g = m.groups()
        day, mon = (int(g[0]), MONTHS[g[1]]) if g[0].isdigit() else (int(g[1]), MONTHS[g[0]])
        year = int(g[2]) if g[2] else now.year
        try:
            d = now.replace(year=year, month=mon, day=day, hour=17, minute=0, second=0, microsecond=0)
        except ValueError:
            return None
        if d < now and not g[2]:
            d = d.replace(year=year + 1)
        return d
    if m := re.search(r"\b(next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", low):
        wd = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"].index(m.group(2))
        ahead = (wd - now.weekday()) % 7 or 7
        if m.group(1):
            ahead += 7 if ahead < 7 else 0
        return (now + timedelta(days=ahead)).replace(hour=17, minute=0, second=0, microsecond=0)
    # "mid Jan", "early March", "end of Feb", "by March" (= the start of that month)
    if m := re.search(r"\b(early|mid|middle of|end of|late|by|in|before)\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b(?:\s+(\d{4}))?", low):
        mon = MONTHS[m.group(2)]
        year = int(m.group(3)) if m.group(3) else now.year
        day = {"early": 5, "mid": 15, "middle of": 15, "in": 15, "end of": 28, "late": 25, "by": 1, "before": 1}[m.group(1)]
        d = now.replace(year=year, month=mon, day=day, hour=17, minute=0, second=0, microsecond=0)
        if d < now and not m.group(3):
            d = d.replace(year=year + 1)
        return d
    return None


RESPONSE_DUE = re.compile(r"\b(respond|response|reply|replies|quotes?|quotations?|bids?|offers?)\b[^.,;]{0,25}?\b(by|before|until|till|due)\b"
                          r"|\b(response|quote|quotation|bid)\s*(due\s*)?(date|deadline)\b|\bdue date\b", re.I)


def find_response_due(text: str, now: datetime) -> Optional[datetime]:
    """'make it respond by 25 Dec' / 'quotes due by Friday': the quotation due date, NOT the delivery date."""
    m = RESPONSE_DUE.search(text)
    if not m:
        return None
    return find_deadline(re.sub(r"(?i)\b(respond|response|reply|replies|quotes?|quotations?|bids?|offers?|due|date|deadline)\b", " ", text[m.start():]), now)


def find_budget(text: str) -> Optional[float]:
    if m := re.search(rf"\b(?:budget|under|max(?:imum)?|up\s?to)\s*(?:(?:of|is|is around|is about|=|:)\s*)?(?:₹|rs\.?|inr)?\s*{NUM}", text, re.I):
        return parse_number(m.group(1))
    return None


def parse_requirement(text: str, now: datetime) -> dict[str, Any]:
    """Only fields the text actually states (plus labelled assumptions)."""
    out: dict[str, Any] = {}
    ptype = find_product(text)
    if ptype:
        out["product_type"] = ptype
    qty = find_quantity(text, ptype)
    if qty:
        out["quantity"] = qty
        if unit := find_unit(text):
            out["unit"] = unit
    specs, notes = find_specs(text, ptype)
    if specs:
        out["specs"] = specs
    if notes:
        out["assumptions"] = notes
    if d := find_deadline(text, now):
        out["deadline"] = d.isoformat()
    if c := db.find_city(text):
        out["city"] = c
    if p := projects.mentioned(text):  # "for the Chakan warehouse": the exact site
        out["site"] = p["id"]
        out["city"] = p["city"]
    elif out.get("city") and len(projects.in_city(out["city"])) > 1 and (p := projects.match(strip_item(text), projects.in_city(out["city"]), strong=True)):
        out["site"] = p["id"]  # "the data centre site in Pune"
    elif projects.SITE_WORDS.search(text):
        out["site_hint"] = True
    if b := find_budget(text):
        out["budget"] = b
    # Anything the rules can't read is handled by brain.interpret / identify_item in the engine.
    return out


def _llm_fill(text: str, out: dict[str, Any]) -> None:
    """With a local model running, fill product/quantity it can quote verbatim from the text."""
    missing = [k for k in ("product_type", "quantity") if k not in out]
    if not missing:
        return
    llm = get_llm_provider()
    if llm.name != "ollama" or not llm.available():
        return
    try:
        data = llm.generate_json(
            "Buyer message: " + text + "\nProduct types: " + ", ".join(db.product_types()) +
            '\nReturn JSON {"product_type": {"value": <one of the product types>, "quote": "<exact words>"}, '
            '"quantity": {"value": <number>, "quote": "<exact words>"}}. Omit anything not stated.')
    except Exception:
        return
    for k in missing:
        item = data.get(k) if isinstance(data, dict) else None
        if isinstance(item, dict) and item.get("quote") and str(item["quote"]).lower() in text.lower():
            val = item.get("value")
            if k == "product_type" and val in db.product_types():
                out[k] = val
            elif k == "quantity":
                n = parse_number(str(val))
                if n:
                    out[k] = int(n)


_COMMON = {"latest", "best", "new", "the", "shree", "shri", "sri", "om", "jai", "national", "indian", "india", "modern", "royal", "star",
           "super", "city", "global", "standard", "classic", "prime", "quality", "first", "united", "general", "home", "office", "good", "top"}
THREAD_WORDS = re.compile(r"\b(conversations?|chats?|communications?|messages?|records?|emails?|mails?|correspondence|talks?|transcript|negotiation)\b", re.I)


def find_vendor(text: str) -> Optional[dict[str, Any]]:
    """A vendor named in the text: its full name, or its first word when that word isn't an ordinary one ("latest status" is not Latest Furniture)."""
    low = text.lower()
    full = [v for v in db.vendors_private() if v["name"].lower() in low]
    if full:
        return max(full, key=lambda v: len(v["name"]))
    for v in db.vendors_private():
        brand = v["name"].split()[0].lower()
        if len(brand) >= 3 and brand not in _COMMON and re.search(rf"\b{re.escape(brand)}\b", low):
            return v
    return None
