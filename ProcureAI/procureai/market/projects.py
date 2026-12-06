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
# projects added and edits made in the app; the original data file is never rewritten
OVERLAY = ROOT_DIR / "storage" / "market" / "projects_overlay.json"
ACTIVE = ("Running", "Planned")
STATUSES = ("Planned", "Running", "On hold", "Completed")
EDITABLE = {"name", "short", "type", "status", "phase", "progress_pct", "site_manager", "receiving", "start", "end", "budget_inr",
            "spent_inr", "description", "packages", "address", "pincode", "aliases"}


def _overlay() -> dict[str, Any]:
    try:
        return json.loads(OVERLAY.read_text(encoding="utf-8"))
    except Exception:
        return {"added": [], "changes": {}, "log": []}


@lru_cache(maxsize=1)
def _load() -> tuple[dict[str, Any], ...]:
    try:
        base = json.loads(FILE.read_text(encoding="utf-8"))["projects"]
    except Exception:
        base = []
    ov = _overlay()
    out = []
    for p in list(base) + list(ov.get("added", [])):
        out.append({**p, **ov.get("changes", {}).get(p["id"], {})})
    return tuple(out)


class ProjectError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status = status


def _save(ov: dict[str, Any]) -> None:
    OVERLAY.parent.mkdir(parents=True, exist_ok=True)
    tmp = OVERLAY.with_suffix(".tmp")
    tmp.write_text(json.dumps(ov, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(OVERLAY)
    _load.cache_clear()


def _clean(f: dict[str, Any], partial: bool) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in f.items():
        if k not in EDITABLE or v is None:
            continue
        if k in ("progress_pct",):
            try:
                v = int(float(v))
            except (TypeError, ValueError):
                raise ProjectError(422, "Progress must be a number between 0 and 100.")
            if not 0 <= v <= 100:
                raise ProjectError(422, "Progress must be between 0 and 100%.")
        elif k in ("budget_inr", "spent_inr"):
            try:
                v = float(str(v).replace(",", "") or 0)
            except (TypeError, ValueError):
                raise ProjectError(422, "Amounts must be numbers (in ₹).")
            if v < 0:
                raise ProjectError(422, "Amounts can't be negative.")
        elif k == "status":
            if v not in STATUSES:
                raise ProjectError(422, f"Status must be one of: {', '.join(STATUSES)}.")
        elif k == "pincode":
            v = str(v).strip()
            if not re.fullmatch(r"[1-9]\d{5}", v):
                raise ProjectError(422, "PIN code must be 6 digits.")
        elif k in ("start", "end"):
            v = str(v).strip()[:10]
            if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                raise ProjectError(422, "Dates must be YYYY-MM-DD.")
        elif k in ("packages", "aliases"):
            v = [str(x).strip() for x in (v if isinstance(v, list) else str(v).split(",")) if str(x).strip()][:20]
            if k == "aliases":
                v = [x.lower() for x in v]
        else:
            v = str(v).strip()[:400]
            if k in ("name", "address", "site_manager") and not v:
                raise ProjectError(422, f"{k.replace('_', ' ').capitalize()} can't be empty.")
        out[k] = v
    if out.get("start") and out.get("end") and out["end"] < out["start"]:
        raise ProjectError(422, "The planned finish can't be before the start.")
    return out


def create(f: dict[str, Any], by: str) -> dict[str, Any]:
    """A new project site. City must be one we have coordinates for; the map pin is the city centre unless lat/lon are given
    (we never geocode the address with an outside service)."""
    from procureai.market import db
    city = str(f.get("city") or "").strip()
    cities = db.cities()
    if city not in cities:
        raise ProjectError(422, f"Pick a city from the list ({', '.join(sorted(cities))}).")
    for k in ("name", "address", "pincode", "site_manager"):
        if not str(f.get(k) or "").strip():
            raise ProjectError(422, f"{k.replace('_', ' ').capitalize()} is required.")
    data = _clean({**f, "status": f.get("status") or "Planned"}, partial=False)
    exact = f.get("lat") not in (None, "") and f.get("lon") not in (None, "")
    try:
        lat, lon = (float(f["lat"]), float(f["lon"])) if exact else (cities[city]["lat"], cities[city]["lon"])
    except (TypeError, ValueError):
        raise ProjectError(422, "Latitude and longitude must be numbers.")
    if any(p["name"].lower() == data["name"].lower() for p in _load()):
        raise ProjectError(409, "A project with that name already exists.")
    code = re.sub(r"[^A-Z]", "", city.upper())[:3]
    n = max([int(m.group(1)) for p in _load() if (m := re.search(r"-(\d+)$", p["id"]))] + [0]) + 1
    short = data.get("short") or " ".join(data["name"].split()[:2])
    p = {"id": f"PRJ-{code}-{n:02d}", "name": data["name"], "short": short, "aliases": sorted({short.lower(), *data.get("aliases", [])}),
         "type": data.get("type") or "Project", "status": data["status"], "city": city, "state": cities[city]["state"],
         "address": data["address"], "pincode": data["pincode"], "lat": lat, "lon": lon, "location_approx": not exact,
         "site_manager": data["site_manager"], "receiving": data.get("receiving") or "Not specified yet: tell vendors to call the site manager.",
         "start": data.get("start") or "", "end": data.get("end") or "", "progress_pct": data.get("progress_pct", 0),
         "budget_inr": data.get("budget_inr", 0.0), "spent_inr": data.get("spent_inr", 0.0), "phase": data.get("phase") or "Not started",
         "description": data.get("description") or "", "packages": data.get("packages", []), "created_by": by, "added_in_app": True}
    ov = _overlay()
    ov.setdefault("added", []).append(p)
    ov.setdefault("log", []).append({"at": _now(), "by": by, "project": p["id"], "change": "created"})
    _save(ov)
    return dict(p)


def update(pid: str, f: dict[str, Any], by: str) -> dict[str, Any]:
    cur = get(pid)
    if not cur:
        raise ProjectError(404, "Unknown project")
    data = _clean(f, partial=True)
    data = {k: v for k, v in data.items() if cur.get(k) != v}
    s, e = data.get("start", cur.get("start")), data.get("end", cur.get("end"))
    if s and e and e < s:
        raise ProjectError(422, "The planned finish can't be before the start.")
    if not data:
        return cur
    if data.get("status") == "Completed" and "progress_pct" not in data:
        data["progress_pct"] = 100
    ov = _overlay()
    ov.setdefault("changes", {}).setdefault(pid, {}).update(data)
    ov.setdefault("log", []).append({"at": _now(), "by": by, "project": pid,
                                     "change": "; ".join(f"{k}: {cur.get(k)} → {v}" for k, v in data.items() if k not in ("description",))[:400]})
    _save(ov)
    return get(pid)


def history(pid: str) -> list[dict[str, Any]]:
    return [x for x in _overlay().get("log", []) if x["project"] == pid][-30:]


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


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
