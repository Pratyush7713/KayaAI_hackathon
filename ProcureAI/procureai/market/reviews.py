"""Review analysis: read what buyers actually wrote and turn it into a rating.

Star ratings alone mislead: people give 4 stars and then write "they demanded ₹18/unit extra after
the PO". This analyser reads the text of each review, clause by clause, and finds:

  * which aspect it is about: quality, delivery, pricing & honesty, communication, documentation,
    packaging, after-sales;
  * whether it is praise or a complaint, handling negation ("not a single unit failed",
    "no hidden charges", "didn't arrive on time") and contrast ("good quality but late");
  * how serious a complaint is (counterfeit goods or a vanished advance count far more than a
    slow reply), and numbers in it (days late, rupees extra, % damaged).

It then weights recent reviews more, shrinks thin evidence towards neutral, and gives a rating per
aspect and overall (1-5), red flags with the review quoted, and a one-line summary.

Accuracy against the hidden ground truth of the synthetic reviews, and against a hand-written set
of real-world-style reviews, is measured by scripts/eval_review_analyser.py.
For review text the rules can't place (e.g. reviews found online), the local language model can
label aspects (see label_with_llm); its labels are only used when the rules found nothing.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Callable, Optional

ASPECTS = {
    "quality": "Product quality",
    "delivery": "Delivery & timeliness",
    "pricing": "Pricing & honesty",
    "communication": "Communication",
    "documentation": "Documentation",
    "packaging": "Packaging & transit",
    "after_sales": "After-sales & warranty",
}
WEIGHT = {"quality": 0.27, "delivery": 0.25, "pricing": 0.2, "communication": 0.08, "documentation": 0.08, "packaging": 0.06, "after_sales": 0.06}

# Aspect cues: (strong, weak). A clause goes to the aspect with the highest 2*strong + weak score.
_A = {
    "after_sales": (r"warrant(y|ies)(?! card)|after[- ]?sales|service (engineer|team|centre|center)|replac(e|ed|ement)|exchange",
                    r"\bsupport\b|return(ed)?\b|complaint (was )?(resolved|attended|closed|ignored|registered)|claim"),
    "packaging": (r"pack(ed|ing|aging)?\b|transit damage|crates?\b", r"damag|crushed|broken|cracked|\bwet\b|cartons?|boxes|transit"),
    "documentation": (r"invoices?|e-?way ?bill|certificates?|paperwork|documentation", r"documents?|\bhsn\b|\bgst\b|input (tax )?credit|\bitc\b|challan|test reports?|credit note|\bbill given"),
    "communication": (r"communicat|respon(d|ds|ded|se|sive)|repl(y|ies|ied)|whats ?app",
                      r"phone|\bcalls?\b|updates?\b|follow(ed)?[- ]?up|chas(e|ed|ing)|coordinat|sales (team|person|guy|rep)|contact|inform(ed|ing)?\b|emails?|staff|owner|behaviou?r|cooperative|helpful|picking"),
    "pricing": (r"pric(e|es|ing)|\brates?\b|charge[sd]?|overcharg|hidden", r"\bbill(ed|ing)?\b|advance|\bcost|₹|\brs\.?\s?\d|extra|quot(e|ed|ation)|payment|money|refund|expensive|costly|cheap|lakh"),
    "delivery": (r"deliver|dispatch|on[- ]time|\blate\b|delay|postpon",
                 r"schedule|committed date|promised (date|time)|reached (the )?site|arriv|lead time|balance (came|material)|partial|came \d+ days|stuck at|time ?line|same day|shipment|stock|availab|within (the|a|one) week|disappeared"),
    "quality": (r"quality|defect|faulty|genuine|fake|counterfeit|duplicate|sub[- ]?standard",
                r"fail|tripp|\btrip\b|rust|finish|spec(ification)?s?\b|datasheet|\bqc\b|sample|tested|testing|\bir\b|\bhv\b|\bbis\b|conductor|build|terminal|burn|short[- ]circuit|reject|original|working|durable|material|product|wrong (model|item|product|material|size|rating)|insulation|megger|backup"),
}
_ASPECT_RE = {k: (re.compile(a, re.I), re.compile(b, re.I)) for k, (a, b) in _A.items()}

# Fixed phrases. Positive ones may contain negative-looking words, so they are matched first and removed.
_POS_FIXED = re.compile(
    r"\b(no|zero|without( any)?|never (had|faced) (a |any )?)\s*(\w+\s){0,2}?(delays?|damages?|complaints?|issues?|problems?|hidden charges?|extra charges?|fuss|defects?|failures?|breakage|follow[- ]?up)\b"
    r"|not (a )?single (\w+\s){0,3}?(failed|failure|defect\w*|damaged|complaint|issue)|nothing (was )?(damaged|broken|missing)"
    r"|no (complaints?|issues?) from|on the (committed|promised|agreed) date|as per (the )?schedule|same day|within (the|a|one) week|within \d+ (days|hours)"
    r"|(certificates?|invoices?|documents?|paperwork)\b.{0,30}\b(shared|provided|given|attached|in order)|bill given with gst|proper (gst )?(bill|invoice)"
    r"|informed (us )?(in advance|beforehand|on time)|kept us (posted|updated|informed)|stock available|available (in stock|ex[- ]stock)", re.I)
_NEG_FIXED = re.compile(
    r"without (informing|telling|notice|intimation|any (notice|update|information))|not as per|under[- ]?spec|below (the )?(rated|spec)"
    r"|did ?n[o']t (match|come|arrive|reach|respond|work|deliver|turn up)|does ?n[o']t (match|work)|never (came|arrived|delivered|responded|replied|discussed|agreed|mentioned)"
    r"|stopped (responding|answering|replying)|no (one|body) (answers|picks|responds|knew|replies)|nobody|no (response|reply|update|updates|support|e-?way)"
    r"|not (received|delivered|responding|answering|picking|attending|genuine|original|working|recommended|reliable|on time|generated|given|provided|shared|issued)"
    r"|n[o']t (on time|as promised)|think twice|instead of .{0,25}(promised|committed|agreed)|took (almost |nearly |about |around )?\d+ (weeks|days)"
    r"|after \d+ (weeks?|days|months?) of follow|took (ages|long|forever)|higher side|prices? went up|although (the )?(po|quote|quotation|order|agreement) (said|was)"
    r"|asked for (full|100%|complete) (payment|advance)|added .{0,40}charges|at the time of billing", re.I)
_POS = re.compile(
    r"\b(on[- ]time|as promised|as committed|before (the )?(schedule|time|date)|ahead of|quick(ly)?|fast|prompt(ly)?|good|great|excellent|solid|genuine|original"
    r"|matched|match(es)?|passed|within limits|consistent|competitive|reasonable|transparent|honou?red|responsive|proactive|easy|helpful|complete|correct|in order"
    r"|well[- ]packed|labelled|neat|recommended?|reliable|smooth|satisfied|happy|professional|best|fair|no complaints|would order again|will continue|cooperative|supportive"
    r"|ok|okay|fine|decent|nice|available|informed|affordable|value for money)\b", re.I)
_NEG = re.compile(
    r"\b(late|delay(ed|s)?|missed|postpon\w*|fail(ed|ure|s)?|defect(ive|s)?|faulty|poor|rust\w*|fake|counterfeit|duplicate|suspect|damaged|broken|cracked|crushed|wet|missing|wrong"
    r"|mismatch|ignored|hidden|demanded|increas(ed|e)|overcharg\w*|chas(e|ed|ing)|again and again|loose|reject(ed)?|stuck|held|dropped|worse|worst|bad|terrible|pathetic"
    r"|cheat(ed|ing)?|fraud|scam|complain(t|ts|ed)?|issues?|problems?|tripping|burnt|burned|short[- ]circuit|sub[- ]?standard|extra|unprofessional|careless|rude"
    r"|waste|disappoint\w*|never again|will not order|not recommended|avoid|refused|irresponsible|after we had already paid|disappeared|beware|expensive|costly|overpriced|idle)\b", re.I)
_NEGATE = re.compile(r"\b(not|never|no|n't|hardly|wasn'?t|weren'?t|isn'?t|didn'?t|don'?t|doesn'?t)\b(\s+\w+){0,2}\s*$", re.I)

SEVERE = [
    ("counterfeit", 3.0, re.compile(r"counterfeit|fake|duplicate (product|material|brand)|not genuine|not original", re.I), "Counterfeit or fake goods reported"),
    ("advance_lost", 3.0, re.compile(r"(took|taken|received|paid) (the |an |our )?advance.{0,60}(stopped|never|vanish|disappear|no response|not delivered)|never (came|delivered).{0,30}advance|fraud|cheat|scam|police|absconded", re.I),
     "Advance paid, goods not delivered"),
    ("extra_money", 2.0, re.compile(r"(demanded|asked for|charged|increased).{0,40}(extra|more|rate|advance|payment)|hidden charges|extra .{0,20}per unit|(billed|charged) .{0,30}(although|even though|despite)|rate after|overcharg|not in the quot|charged \d+|prices? went up|added .{0,40}charges|never discussed|although the po said", re.I),
     "Extra money demanded or charges added after the quote/PO"),
    ("quality_failure", 1.6, re.compile(r"fail(ed|ure|s)|tripping|defective|burn|short[- ]circuit|under[- ]?spec|not as per spec|rejected by|sub[- ]?standard", re.I), "Quality failures at site"),
    ("damage", 1.3, re.compile(r"damaged|broken|crushed|cracked", re.I), "Transit damage"),
    ("docs", 1.2, re.compile(r"invoice.{0,20}did ?n[o']t match|wrong hsn|input (tax )?credit|no e-?way|e-?way bill.{0,25}(missing|held|not generated)|certificates? (were |was )?missing", re.I),
     "Invoice / GST / certificate problems"),
]
_DAYS = re.compile(r"(\d+)\s*days?\s*(late|delay|after|later)|(late|delayed) by (\d+)\s*days?|over a week|more than a week|(\d+)\s*weeks? late", re.I)
_RUPEES = re.compile(r"₹\s?([\d,]+(?:\.\d+)?)|rs\.?\s?([\d,]+)", re.I)


def _clauses(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?;])\s+|\s+(?=\b(?:but|however|though|whereas)\b)", text, flags=re.I)
    out = []
    for p in parts:
        # "Prompt service and genuine products", "Late by 10 days, no update": split when both sides have 2+ words
        sub = re.split(r",\s+|\s+and\s+(?!(?:loading|unloading|e-?way|invoices?|test|warranty)\b)", p)
        if len(sub) > 1 and all(len(x.split()) >= 2 for x in sub):
            out += sub
        else:
            out.append(p)
    return [p.strip() for p in out if p and p.strip(" .")]


def _polarity(clause: str) -> int:
    s = 0
    c = clause
    s += 2 * len(_POS_FIXED.findall(c))  # fixed phrases are more reliable than single words
    c = _POS_FIXED.sub(" ", c)
    s -= 2 * len(_NEG_FIXED.findall(c))
    c = _NEG_FIXED.sub(" ", c)
    for m in _POS.finditer(c):
        before = c[max(0, m.start() - 30):m.start()]
        s += -1 if _NEGATE.search(before) else 1
    for m in _NEG.finditer(c):
        before = c[max(0, m.start() - 20):m.start()]
        if not _NEGATE.search(before):  # "not late" is rare and ambiguous: a negated complaint counts for nothing
            s -= 1
    return (s > 0) - (s < 0)


def analyse_review(text: str, llm: Optional[Callable[[str], dict]] = None) -> dict[str, Any]:
    """Aspects -> polarity (+1/-1) for one review, with severity and the clause it came from.
    With `llm`, the language model's reading is merged in: it adds aspects and red flags the rules missed
    and wins where the two disagree (it handles phrasing the keyword rules have never seen)."""
    found: dict[str, dict[str, Any]] = {}
    for cl in _clauses(text):
        pol = _polarity(cl)
        if not pol:
            continue
        scores = {a: 2 * len(st.findall(cl)) + len(wk.findall(cl)) for a, (st, wk) in _ASPECT_RE.items()}
        best = max(scores.values())
        if not best:
            continue
        # a clause is usually about one thing: the aspect with the strongest cues (ties: most specific first)
        a = next(k for k, v in scores.items() if v == best)
        if a == "documentation" and pol < 0 and re.search(r"charge|extra|\brate", cl, re.I):
            a = "pricing"
        prev = found.get(a)
        if prev and prev["polarity"] != pol:
            pol = -1  # mixed within one review: complaints carry the information
        found[a] = {"polarity": pol, "clause": cl}
    flags = []
    for code, sev, rx, label in SEVERE:
        for cl in _clauses(text) if rx.search(text) else []:
            if rx.search(cl) and (_polarity(cl) < 0 or sev >= 3):  # "replaced defective units without fuss" is praise
                flags.append({"code": code, "severity": sev, "label": label})
                break
    if llm and text.strip():
        got = llm(text) or {}
        for a, pol in (got.get("aspects") or {}).items():
            found[a] = {"polarity": pol, "clause": found.get(a, {}).get("clause") or _best_clause(text, a), "by": "llm"}
        have = {f["code"] for f in flags}
        for code in got.get("flags") or []:
            meta = next((x for x in SEVERE if x[0] == code), None)
            if meta and code not in have:
                flags.append({"code": code, "severity": meta[1], "label": meta[3], "by": "llm"})
    days = None
    if m := _DAYS.search(text):
        g = [x for x in m.groups() if x and x.isdigit()]
        days = int(g[0]) * (7 if "week" in m.group(0).lower() and "over" not in m.group(0).lower() else 1) if g else 8
    return {"aspects": found, "flags": flags, "days_late": days if found.get("delivery", {}).get("polarity") == -1 else None}


def _best_clause(text: str, aspect: str) -> str:
    cls = _clauses(text) or [text]
    st, wk = _ASPECT_RE[aspect]
    return max(cls, key=lambda c: 2 * len(st.findall(c)) + len(wk.findall(c)))[:200]


def analyse(reviews: list[dict[str, Any]], today: Optional[date] = None,
            llm: Optional[Callable[[str], dict]] = None) -> dict[str, Any]:
    """Rating per aspect and overall, red flags and a summary, from the review texts."""
    today = today or date.today()
    per = {a: {"pos": 0, "neg": 0, "w_sum": 0.0, "w_pol": 0.0, "evidence": []} for a in ASPECTS}
    flags: dict[str, dict[str, Any]] = {}
    days_late, extra_rs, labelled_by_llm = [], [], 0
    rows = []

    def _age(r: dict[str, Any]) -> int:
        try:
            return max(0, (today - date.fromisoformat(r["date"][:10])).days)
        except Exception:
            return 365

    newest = min((_age(r) for r in reviews), default=0)
    for r in reviews:
        res = analyse_review(r.get("text", ""), llm)
        labelled_by_llm += any(x.get("by") == "llm" for x in res["aspects"].values())
        # recency sets how much a review counts against the vendor's OTHER reviews (half per year older than the newest);
        # it must not shrink the total evidence, or a vendor whose reviews are all a year old is dragged to the neutral prior
        w = 0.5 ** ((_age(r) - newest) / 365)
        # serious misconduct (counterfeit, lost advance, extra money) outweighs praise; routine problems (transit damage,
        # paperwork) count like any other complaint, as they do in the stars buyers give
        sev = max((f["severity"] for f in res["flags"] if f["severity"] >= 2), default=1.0)
        for a, x in res["aspects"].items():
            p = per[a]
            p["pos" if x["polarity"] > 0 else "neg"] += 1
            ws = w * (sev if x["polarity"] < 0 else 1.0)
            p["w_sum"] += ws
            p["w_pol"] += ws * x["polarity"]
            if len(p["evidence"]) < 4:
                p["evidence"].append({"polarity": x["polarity"], "quote": x["clause"], "date": r.get("date"), "by": r.get("by")})
        for f in res["flags"]:
            e = flags.setdefault(f["code"], {**f, "count": 0, "quotes": []})
            e["count"] += 1
            if len(e["quotes"]) < 3:
                e["quotes"].append({"text": r.get("text", ""), "date": r.get("date"), "by": r.get("by")})
        if res["days_late"]:
            days_late.append(res["days_late"])
        if res["aspects"].get("pricing", {}).get("polarity") == -1:
            for m in _RUPEES.finditer(r.get("text", "")):
                extra_rs.append(float((m.group(1) or m.group(2)).replace(",", "")))
        rows.append({"id": r.get("id"), "aspects": {a: x["polarity"] for a, x in res["aspects"].items()}, "flags": [f["code"] for f in res["flags"]]})

    # thin evidence on one aspect is pulled towards how this vendor's reviews read overall (not towards a flat 3/5:
    # "packaging mentioned once" isn't evidence that packaging is mediocre); the overall tone itself is pulled
    # towards neutral by the same prior, so a vendor with two reviews still can't look perfect
    PRIOR = 0.8
    tot_w, tot_p = sum(p["w_sum"] for p in per.values()), sum(p["w_pol"] for p in per.values())
    centre = tot_p / (tot_w + PRIOR) if tot_w else 0.0
    aspects = {}
    for a, p in per.items():
        n = p["pos"] + p["neg"]
        if not n:
            continue
        s = (p["w_pol"] + PRIOR * centre) / (p["w_sum"] + PRIOR)
        aspects[a] = {"label": ASPECTS[a], "rating": round(3 + 2 * s, 1), "mentions": n, "positive": p["pos"], "negative": p["neg"], "evidence": p["evidence"]}
    stars = [r["rating"] for r in reviews if isinstance(r.get("rating"), (int, float))]
    stated = round(sum(stars) / len(stars), 2) if stars else None
    if aspects:
        wsum = sum(WEIGHT[a] for a in aspects)
        text_rating = sum(WEIGHT[a] * x["rating"] for a, x in aspects.items()) / wsum
    else:
        text_rating = None
    penalty = min(1.5, sum(0.5 * f["count"] for f in flags.values() if f["severity"] >= 3))  # fraud-type only; others already weigh via severity
    if text_rating is not None:
        rating = (0.75 * text_rating + 0.25 * stated) if stated else text_rating
        rating -= penalty
    else:
        rating = stated - penalty if stated else None
    rating = round(max(1.0, min(5.0, rating)), 1) if rating is not None else None
    flag_list = sorted(flags.values(), key=lambda f: (-f["severity"], -f["count"]))
    confidence = "none" if not reviews else "low" if len(reviews) < 4 else "medium" if len(reviews) < 9 else "high"
    return {
        "rating": rating, "stated_avg": stated, "review_count": len(reviews), "confidence": confidence,
        "aspects": aspects, "flags": flag_list, "avg_days_late": round(sum(days_late) / len(days_late), 1) if days_late else None,
        "extra_rupees_mentioned": sorted(set(extra_rs))[:5], "per_review": rows, "llm_labelled": labelled_by_llm,
        "summary": _summary(aspects, flag_list, days_late, rating, stated, len(reviews)),
    }


def _summary(aspects: dict, flags: list, days_late: list, rating, stated, n: int) -> str:
    if not n:
        return "No reviews to analyse."
    if not aspects:
        return f"{n} review{'s' if n != 1 else ''}, but none say anything specific enough to rate."
    best = max(aspects.items(), key=lambda kv: (kv[1]["rating"], kv[1]["mentions"]))
    worst = min(aspects.items(), key=lambda kv: (kv[1]["rating"], -kv[1]["mentions"]))
    bits = []
    if best[1]["rating"] >= 3.6:
        bits.append(f"praised for {best[1]['label'].lower()} ({best[1]['positive']} of {best[1]['mentions']} mentions positive)")
    if worst[0] != best[0] and worst[1]["rating"] < 3.0:
        extra = f", about {round(sum(days_late) / len(days_late))} days late on average" if worst[0] == "delivery" and days_late else ""
        bits.append(f"weak on {worst[1]['label'].lower()} ({worst[1]['negative']} of {worst[1]['mentions']} mentions are complaints{extra})")
    for f in flags:
        if f["severity"] >= 2:
            bits.append(f"{f['count']} review{'s' if f['count'] > 1 else ''}: {f['label'].lower()}")
    s = "; ".join(bits) or "mixed feedback without a clear pattern"
    gap = ""
    if rating is not None and stated is not None and abs(rating - stated) >= 0.5:
        gap = f" The text reads {'worse' if rating < stated else 'better'} than the stars ({stated:.1f}★ given)."
    return s[0].upper() + s[1:] + "." + gap


LLM_PROMPT = """You analyse a customer's review of an Indian B2B supplier (electrical goods, building material, furniture, etc.).
Aspects (use these keys only):
- quality: product quality, genuineness, defects, specs met or not
- delivery: on time or late, dispatch, stock availability, partial deliveries
- pricing: rates, honesty about money: extra charges, price raised after the order, advance demanded, refunds
- communication: responsiveness, calls/emails answered, updates, behaviour of staff
- documentation: invoices, GST bills, e-way bills, test certificates, credit/debit notes
- packaging: packing, transit damage, missing pieces in the consignment
- after_sales: warranty, replacements, returns, service visits
Red flags (only if clearly stated): counterfeit (fake/duplicate goods), advance_lost (paid advance, goods or refund never came),
extra_money (charged more than quoted/PO or extra charges added later), quality_failure (products failed/defective/died early),
damage (goods damaged/broken in transit), docs (invoice/GST/e-way/certificate problems).
For each aspect the review clearly talks about give 1 (praise) or -1 (complaint); omit aspects it doesn't mention. "Average"/"okay only" counts as -1.
Reply with JSON only: {"aspects": {"delivery": -1, ...}, "flags": ["..."]}"""

FLAG_CODES = {x[0] for x in SEVERE}
_cache: dict[str, dict] = {}
_CACHE_FILE = None


def label_with_llm(chat_json: Callable[[list[dict]], dict], cache_file=None) -> Callable[[str], dict]:
    """An LLM labeller for review text. Only known aspect keys, ±1 and known flag codes survive; results are cached by text."""
    import hashlib
    import json

    global _CACHE_FILE
    if cache_file and _CACHE_FILE != cache_file:
        _CACHE_FILE = cache_file
        try:
            _cache.update(json.loads(cache_file.read_text(encoding="utf-8")))
        except Exception:
            pass

    def run(text: str) -> dict:
        key = hashlib.sha1(text.strip().lower().encode()).hexdigest()[:16]
        if key in _cache:
            return _cache[key]
        out = chat_json([{"role": "system", "content": LLM_PROMPT}, {"role": "user", "content": text[:1500]}]) or {}
        asp = out.get("aspects") if isinstance(out.get("aspects"), dict) else {}
        res = {"aspects": {k: int(v) for k, v in asp.items() if k in ASPECTS and str(v) in ("1", "-1")},
               "flags": [f for f in (out.get("flags") or []) if f in FLAG_CODES]}
        if out:
            _cache[key] = res
            if _CACHE_FILE:
                try:
                    _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
                    _CACHE_FILE.write_text(json.dumps(_cache), encoding="utf-8")
                except Exception:
                    pass
        return res
    return run


_cached = {"mtime": None, "data": {}}


def cached_labels(cache_file) -> Callable[[str], Optional[dict]]:
    """Look up the language model's earlier reading of a review (no model call). Reloads when the cache file changes."""
    import hashlib
    import json

    def run(text: str) -> Optional[dict]:
        try:
            mt = cache_file.stat().st_mtime
            if mt != _cached["mtime"]:
                _cached.update(mtime=mt, data=json.loads(cache_file.read_text(encoding="utf-8")))
        except Exception:
            return None
        return _cached["data"].get(hashlib.sha1(text.strip().lower().encode()).hexdigest()[:16])
    return run
