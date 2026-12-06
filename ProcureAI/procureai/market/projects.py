"""Our company's projects (sites). A request for "my project site in Pune" is delivered to the exact site address.

Projects come from data/market/projects.json (synthetic demo company; real areas and pincodes, made-up plots,
people and budgets). Completed projects can't receive deliveries.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any, Optional

from procureai.config import ROOT_DIR

FILE = ROOT_DIR / "data" / "market" / "projects.json"
ACTIVE = ("Running", "Planned")


@lru_cache(maxsize=1)
def _load() -> tuple[dict[str, Any], ...]:
    try:
        return tuple(json.loads(FILE.read_text(encoding="utf-8"))["projects"])
    except Exception:
        return ()


def all_projects() -> list[dict[str, Any]]:
    return [dict(p) for p in _load()]


def get(pid: Optional[str]) -> Optional[dict[str, Any]]:
    return next((dict(p) for p in _load() if p["id"] == pid), None)


def in_city(city: Optional[str]) -> list[dict[str, Any]]:
    return [dict(p) for p in _load() if p["city"] == city and p["status"] in ACTIVE]


def active() -> list[dict[str, Any]]:
    return [dict(p) for p in _load() if p["status"] in ACTIVE]


def mentioned(text: str) -> Optional[dict[str, Any]]:
    """A project named in the text ("for Hinjewadi", "the Chakan warehouse", "PRJ-PUN-02")."""
    low = _norm(text)
    best = None
    for p in _load():
        names = [p["id"].lower(), p["name"].lower(), p["short"].lower()] + p.get("aliases", [])
        for a in names:
            if re.search(rf"\b{re.escape(a)}\b", low) and (best is None or len(a) > best[1]):
                best = (p, len(a))
    return dict(best[0]) if best else None


SITE_WORDS = re.compile(r"\b(project|site|sites|our office|office site|plant|campus|warehouse|data ?cent(re|er)|substation)\b", re.I)


_SYN = [(r"\bdata\s*cent(?:er|re)s?\b|\bdatacent(?:er|re)s?\b|\bdc\b", "data centre"), (r"\bware\s*house\b|\bgodown\b", "warehouse"),
        (r"\bsub\s*station\b", "substation"), (r"\bhead\s*office\b|\bcorporate office\b", "office")]
_GENERIC = {"pune", "mumbai", "chennai", "bengaluru", "bangalore", "hyderabad", "noida", "maharashtra", "karnataka", "telangana", "tamil",
            "nadu", "uttar", "pradesh", "phase", "block", "plot", "road", "park", "zone", "district", "industrial", "site", "project",
            "the", "and", "our", "with"}


def _norm(text: str) -> str:
    low = " " + text.lower() + " "
    for rx, rep in _SYN:
        low = re.sub(rx, rep, low)
    return re.sub(r"\s+", " ", low)


def _score(text: str, p: dict[str, Any]) -> int:
    low = _norm(text)
    sc = 0
    for a in [p["id"].lower(), p["name"].lower(), p["short"].lower()] + p.get("aliases", []):
        if re.search(rf"\b{re.escape(_norm(a).strip())}\b", low):
            sc = max(sc, 6)
    kind = _norm(p["type"]).strip().replace("office fit-out", "office")
    if re.search(rf"\b{re.escape(kind)}s?\b", low):
        sc += 3
    if re.search(rf"\b{re.escape(p['site_manager'].split()[0].lower())}\b", low):
        sc += 3  # "the site Rohan runs"
    words = {w for w in re.findall(r"[a-z]{4,}", _norm(p["name"] + " " + p["address"])) if w not in _GENERIC}
    sc += sum(1 for w in words if re.search(rf"\b{w}\b", low))
    if p["pincode"] in text:
        sc += 6
    return sc


def match(text: str, options: list[dict[str, Any]], strong: bool = False) -> Optional[dict[str, Any]]:
    """The one project the text points to ("the data centre site", "Chakan", "where Rohan is", "411057"), or None if unclear.
    strong: the text wasn't an answer to "which site?", so a single incidental word ("office" in "office chair") isn't enough."""
    scored = sorted(((_score(text, p), p) for p in options), key=lambda x: -x[0])
    if scored and scored[0][0] >= (3 if strong else 1) and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return dict(scored[0][1])
    return None


def pick(text: str, options: list[str], strong: bool = False) -> Optional[str]:
    """Which of the offered sites the user chose: a number, an ordinal, a name, the kind of site, or a word unique to one of them."""
    opts = [get(x) for x in options]
    opts = [p for p in opts if p]
    if not strong and (m := re.match(r"^\s*(?:option\s*|no\.?\s*|#)?([1-9])\b(?!\s*(?:units?|nos|pcs|chairs?|[a-z]+s)\b)", text)):
        n = int(m.group(1))
        return opts[n - 1]["id"] if n <= len(opts) else None
    if not strong and (m := re.search(r"\b(first|second|third|fourth|1st|2nd|3rd|4th)\b", text, re.I)):
        n = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}[m.group(1).lower()]
        return opts[n - 1]["id"] if n <= len(opts) else None
    p = match(text, opts, strong)
    return p["id"] if p else None


def destination(p: dict[str, Any]) -> dict[str, Any]:
    return {"city": p["city"], "state": p["state"], "lat": p["lat"], "lon": p["lon"], "project_id": p["id"], "project_name": p["name"],
            "address": f"{p['address']} {p['pincode']}", "pincode": p["pincode"], "site_manager": p["site_manager"], "receiving": p["receiving"]}


def label(p: dict[str, Any]) -> str:
    return f"**{p['name']}** ({p['status'].lower()}): {p['address']} {p['pincode']}"
