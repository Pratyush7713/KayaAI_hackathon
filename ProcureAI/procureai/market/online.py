"""Find real suppliers online and represent each one by a simulated agent.

Only runs after a Procurement Manager approves it in the chat ("search online"). What leaves this
machine is a search for the item words and the delivery city (e.g. "furniture" near Mumbai):
nothing about quantity, budget, deadline or our company.

Sources (no scraping of sites that block automated access):
  * OpenStreetMap (Overpass API, free, no key): real businesses near the delivery city, with
    name, address, phone, website and e-mail where the community has recorded them.
  * Optional web search API: Brave Search (BRAVE_API_KEY) or Tavily (TAVILY_API_KEY). Adds
    supplier websites and listing pages, often with ratings and reviews.
  * The business's own website, fetched only if robots.txt allows it, read for products, prices,
    contact details, ratings and reviews (schema.org data first, then the local language model,
    whose every quoted value must appear verbatim on the page).

Every found business becomes a vendor record with "online": real fields carry their source URL;
nothing that wasn't found is filled in silently. Missing commercial details (rate, stock, dispatch
time, payment terms) come from a conversation with that business's SIMULATED agent, labelled as
such. The real business is never e-mailed, called or messaged.
"""

from __future__ import annotations

import hashlib
import html as htmllib
import json
import logging
import os
import re
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed, wait
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from procureai.config import ROOT_DIR
from procureai.market import search_keys
from procureai.market.voice import rng_for

log = logging.getLogger("kaya.online")
FILE = ROOT_DIR / "storage" / "market" / "online_vendors.json"
UA = "KayaAI-procurement-prototype/0.1 (internal supplier research; respects robots.txt)"
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
ENABLED = os.getenv("KAYA_ONLINE", "on").lower() not in ("off", "0", "false")
_LOCK = threading.Lock()
_cache: Optional[dict[str, dict[str, Any]]] = None
version = 0

# OSM tags to look for, by the shop type the language model picked (plus sensible neighbours)
OSM_TAGS = {
    "electrical": ['"shop"="electrical"', '"shop"="lighting"', '"trade"="electrical"'],
    "lighting": ['"shop"="lighting"', '"shop"="electrical"'],
    "hardware": ['"shop"="hardware"', '"shop"="doityourself"', '"shop"="trade"'],
    "doityourself": ['"shop"="doityourself"', '"shop"="hardware"'],
    "trade": ['"shop"="trade"', '"shop"="hardware"'],
    "furniture": ['"shop"="furniture"', '"craft"="carpenter"', '"shop"="office_supplies"'],
    "office_supplies": ['"shop"="office_supplies"', '"shop"="stationery"', '"shop"="furniture"'],
    "stationery": ['"shop"="stationery"', '"shop"="office_supplies"'],
    "computer": ['"shop"="computer"', '"shop"="electronics"'],
    "electronics": ['"shop"="electronics"', '"shop"="computer"', '"shop"="electrical"'],
    "appliance": ['"shop"="appliance"', '"shop"="electronics"', '"shop"="electrical"'],
    "paint": ['"shop"="paint"', '"shop"="hardware"'],
    "tiles": ['"shop"="tiles"', '"shop"="flooring"', '"shop"="trade"'],
    "bathroom_furnishing": ['"shop"="bathroom_furnishing"', '"shop"="trade"'],
    "houseware": ['"shop"="houseware"', '"shop"="kitchen"'],
    "kitchen": ['"shop"="kitchen"', '"shop"="houseware"'],
    "interior_decoration": ['"shop"="interior_decoration"', '"shop"="furniture"'],
    "fabric": ['"shop"="fabric"', '"shop"="curtain"'],
    "wholesale": ['"shop"="wholesale"', '"shop"="trade"'],
}


def sources() -> list[str]:
    if not ENABLED:
        return []
    s = ["OpenStreetMap"]
    for k in ("google_places", "brave", "tavily"):
        if search_keys.get(k):
            s.append(search_keys.PROVIDERS[k]["label"])
    return s


# ── small persistent cache (OSM results, pages, domain ages) so repeat searches are fast ──

CACHE_FILE = ROOT_DIR / "storage" / "market" / "online_cache.json"
_ck = threading.Lock()
_cdata: Optional[dict] = None


def cache_get(ns: str, key: str, ttl_days: float) -> Any:
    global _cdata
    with _ck:
        if _cdata is None:
            try:
                _cdata = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            except Exception:
                _cdata = {}
        e = _cdata.get(ns, {}).get(key)
    if e and time.time() - e["t"] < ttl_days * 86400:
        return e["v"]
    return None


def cache_put(ns: str, key: str, value: Any) -> None:
    global _cdata
    with _ck:
        if _cdata is None:
            _cdata = {}
        _cdata.setdefault(ns, {})[key] = {"t": time.time(), "v": value}
        try:
            CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            CACHE_FILE.write_text(json.dumps(_cdata), encoding="utf-8")
        except Exception:
            pass


# ── storage ─────────────────────────────────────────────────────────────────

def load() -> list[dict[str, Any]]:
    global _cache
    if _cache is None:
        try:
            _cache = {v["id"]: v for v in json.loads(FILE.read_text(encoding="utf-8")).get("vendors", [])} if FILE.exists() else {}
        except Exception:
            _cache = {}
    return list(_cache.values())


def save_vendors(vs: list[dict[str, Any]]) -> None:
    global version
    with _LOCK:
        load()
        for v in vs:
            _cache[v["id"]] = merge_vendor(_cache.get(v["id"]), v)
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps({"note": "Real businesses found online; their agents and all commercial data marked simulated are simulations.",
                                    "vendors": list(_cache.values())}, indent=1), encoding="utf-8")
        version += 1


def merge_vendor(old: Optional[dict[str, Any]], new: dict[str, Any]) -> dict[str, Any]:
    """The same business found again (another item, another search, a referral): keep what we already know and add to it,
    never overwrite. Products of other items, reviews, references, referrals and its hidden simulated behaviour are kept."""
    if not old or old is new:
        return new
    v = dict(new)
    types = {p["type"] for p in new["products"]}
    v["products"] = new["products"] + [p for p in old["products"] if p["type"] not in types]
    v["categories"] = sorted(set(old.get("categories", [])) | set(new.get("categories", [])))
    seen = {r["text"][:80] for r in new.get("reviews", [])}
    v["reviews"] = new.get("reviews", []) + [r for r in old.get("reviews", []) if r["text"][:80] not in seen]
    v["references"] = old.get("references", []) + [x for x in new.get("references", []) if x not in old.get("references", [])]
    v["contact"] = {k: new["contact"].get(k) or old.get("contact", {}).get(k) for k in set(new["contact"]) | set(old.get("contact", {}))}
    v["signals"] = {**old.get("signals", {}), **new.get("signals", {})}
    v["public_rating"] = new.get("public_rating") or old.get("public_rating")
    v["private"] = old["private"] if old.get("private", {}).get("reliability", {}).get("tier") not in (None, "unknown") else new["private"]
    on, oo = dict(new["online"]), old.get("online", {})
    on["found_for"] = sorted(set(oo.get("found_for", [p["type"] for p in old["products"]])) | types)
    on["first_found_at"] = oo.get("first_found_at") or oo.get("found_at")
    on["referred_by"] = oo.get("referred_by", []) + [x for x in new["online"].get("referred_by", []) if x not in oo.get("referred_by", [])]
    on["discovery_chat"] = new["online"].get("discovery_chat") or oo.get("discovery_chat", [])
    if oo.get("review_analysis") and not on.get("review_analysis"):
        on["review_analysis"] = oo["review_analysis"]
    v["online"] = on
    return v


def reset_cache() -> None:
    global _cache, version
    _cache = None
    version += 1


# ── sources ─────────────────────────────────────────────────────────────────

def _overpass(q: str) -> dict:
    """Ask all Overpass mirrors at once; the first good answer wins (they are often busy)."""
    problems = []

    def one(ep: str) -> dict:
        resp = httpx.post(ep, data={"data": q}, headers={"User-Agent": UA}, timeout=40)
        if resp.status_code != 200 or not resp.headers.get("content-type", "").startswith("application/json"):
            raise RuntimeError(f"{urlparse(ep).netloc}: HTTP {resp.status_code}")
        d = resp.json()
        if not d.get("elements") and re.search(r"timed out|error|out of memory", d.get("remark", ""), re.I):
            raise RuntimeError(f"{urlparse(ep).netloc}: {d['remark'][:60]}")
        return d

    for attempt in range(2):
        ex = ThreadPoolExecutor(max_workers=len(OVERPASS))
        futs = [ex.submit(one, ep) for ep in OVERPASS]
        try:
            for f in as_completed(futs, timeout=45):
                try:
                    d = f.result()
                    ex.shutdown(wait=False, cancel_futures=True)
                    return d
                except Exception as e:
                    problems.append(str(e))
        except Exception:
            problems.append("timeout")
        ex.shutdown(wait=False, cancel_futures=True)
        time.sleep(2)
    raise RuntimeError("; ".join(problems[-3:]))


def osm_search(shop: Optional[str], lat: float, lon: float, radius_km: float = 30, limit: int = 14) -> list[dict[str, Any]]:
    tags = OSM_TAGS.get(shop or "", OSM_TAGS["hardware"])
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * max(0.2, math.cos(math.radians(lat))))
    bbox = f"{lat - dlat:.4f},{lon - dlon:.4f},{lat + dlat:.4f},{lon + dlon:.4f}"  # a box is much cheaper for the servers than a radius
    ck = f"{shop}|{bbox}"
    data = cache_get("osm", ck, 7)
    if data is None:
        q = "[out:json][timeout:30];(" + "".join(f'nwr[{t}]["name"]({bbox});' for t in tags) + ");out center tags 150;"
        data = _overpass(q)
        cache_put("osm", ck, data)
    out = []
    for e in data.get("elements", []):
        t = e.get("tags", {})
        la = e.get("lat") or (e.get("center") or {}).get("lat")
        lo = e.get("lon") or (e.get("center") or {}).get("lon")
        if not t.get("name") or la is None:
            continue
        web = t.get("website") or t.get("contact:website") or t.get("url")
        if web and not web.startswith("http"):
            web = "http://" + web
        out.append({
            "source": "OpenStreetMap", "source_url": f"https://www.openstreetmap.org/{e['type']}/{e['id']}", "osm_id": f"{e['type']}/{e['id']}",
            "name": t["name"].strip(), "lat": la, "lon": lo, "website": web,
            "phone": t.get("phone") or t.get("contact:phone") or t.get("contact:mobile"), "email": t.get("email") or t.get("contact:email"),
            "address": ", ".join(x for x in (t.get("addr:housenumber"), t.get("addr:street"), t.get("addr:suburb"), t.get("addr:city"), t.get("addr:postcode")) if x) or None,
            "city": t.get("addr:city"), "shop": t.get("shop") or t.get("craft") or t.get("trade"), "opening_hours": t.get("opening_hours"),
            "tags": {k: v for k, v in t.items() if k in ("shop", "craft", "trade", "office", "power", "amenity", "operator", "brand", "description", "wholesale")},
        })
    return _rank_dedupe(out, lat, lon, limit)


def _rank_dedupe(out: list[dict], lat: float, lon: float, limit: int) -> list[dict]:
    from procureai.market.db import haversine_km
    out.sort(key=lambda c: (not c.get("website"), not c.get("phone"), haversine_km((lat, lon), (c["lat"], c["lon"]))))
    seen, uniq = set(), []
    for c in out:
        k = re.sub(r"\W+", "", c["name"].lower())
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return uniq[:limit]


def nominatim_search(words: str, city: str, lat: float, lon: float, limit: int = 10) -> list[dict[str, Any]]:
    """Fallback when the Overpass servers are busy: OSM's geocoder, a different service (max 1 request/second)."""
    out = []
    for q in (f"{words} in {city}", f"{words} shop {city}"):
        try:
            r = httpx.get("https://nominatim.openstreetmap.org/search", params={"q": q, "format": "jsonv2", "extratags": 1, "addressdetails": 1,
                          "limit": limit, "countrycodes": "in"}, headers={"User-Agent": UA}, timeout=20)
            for e in r.json():
                t = e.get("extratags") or {}
                if not e.get("name") or e.get("category") not in ("shop", "craft", "office"):
                    continue
                web = t.get("website") or t.get("contact:website")
                a = e.get("address") or {}
                out.append({"source": "OpenStreetMap", "source_url": f"https://www.openstreetmap.org/{e['osm_type']}/{e['osm_id']}",
                            "osm_id": f"{e['osm_type']}/{e['osm_id']}", "name": e["name"], "lat": float(e["lat"]), "lon": float(e["lon"]),
                            "website": web if not web or web.startswith("http") else "http://" + web,
                            "phone": t.get("phone") or t.get("contact:phone"), "email": t.get("email") or t.get("contact:email"),
                            "address": ", ".join(x for x in (a.get("road"), a.get("suburb"), a.get("city"), a.get("postcode")) if x) or None,
                            "city": a.get("city"), "shop": e.get("type"), "tags": {e.get("category"): e.get("type")}})
        except Exception as ex:
            log.info("nominatim: %s", ex)
        time.sleep(1.1)
    return _rank_dedupe(out, lat, lon, limit)


def places_search(query: str, lat: float, lon: float, limit: int = 10, radius_m: float = 30000.0) -> list[dict[str, Any]]:
    """Google Places API (New): real businesses with Google rating, number of ratings and up to 5 reviews."""
    key = search_keys.get("google_places")
    if not key:
        return []
    fields = ["places.id", "places.displayName", "places.formattedAddress", "places.location", "places.rating", "places.userRatingCount",
              "places.nationalPhoneNumber", "places.internationalPhoneNumber", "places.websiteUri", "places.reviews", "places.businessStatus",
              "places.types", "places.googleMapsUri"]
    r = httpx.post("https://places.googleapis.com/v1/places:searchText", timeout=25,
                   headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": ",".join(fields), "Content-Type": "application/json"},
                   json={"textQuery": query, "regionCode": "IN", "languageCode": "en",
                         "locationBias": {"circle": {"center": {"latitude": lat, "longitude": lon}, "radius": radius_m}}})
    if r.status_code != 200:
        raise RuntimeError(f"Google Places: HTTP {r.status_code} {r.text[:120]}")
    out = []
    for p in r.json().get("places", [])[:limit]:
        loc = p.get("location") or {}
        if not loc or p.get("businessStatus") == "CLOSED_PERMANENTLY":
            continue
        reviews = [{"text": (rv.get("text") or rv.get("originalText") or {}).get("text", "")[:800], "rating": rv.get("rating"),
                    "date": (rv.get("publishTime") or "")[:10] or None, "by": (rv.get("authorAttribution") or {}).get("displayName") or "Google user",
                    "source": p.get("googleMapsUri")} for rv in p.get("reviews") or [] if (rv.get("text") or rv.get("originalText"))]
        out.append({"source": "Google Places", "source_url": p.get("googleMapsUri"), "place_id": p.get("id"),
                    "name": (p.get("displayName") or {}).get("text", "").strip(), "lat": loc["latitude"], "lon": loc["longitude"],
                    "website": p.get("websiteUri"), "phone": p.get("internationalPhoneNumber") or p.get("nationalPhoneNumber"), "email": None,
                    "address": p.get("formattedAddress"), "tags": {"types": ",".join(p.get("types") or [])},
                    "reviews": [x for x in reviews if len(x["text"]) > 10],
                    "rating": {"value": float(p["rating"]), "count": int(p.get("userRatingCount") or 0), "best": 5, "source": p.get("googleMapsUri")} if p.get("rating") else None})
    return [c for c in out if c["name"]]


def web_search(query: str, limit: int = 8, provider: Optional[str] = None, raise_errors: bool = False) -> list[dict[str, Any]]:
    """Official search APIs only (keys in Settings or BRAVE_API_KEY / TAVILY_API_KEY)."""
    res: list[dict[str, Any]] = []
    provider = provider or ("brave" if search_keys.get("brave") else "tavily" if search_keys.get("tavily") else None)
    key = search_keys.get(provider) if provider else None
    if not key:
        return []
    try:
        if provider == "brave":
            r = httpx.get("https://api.search.brave.com/res/v1/web/search", params={"q": query, "country": "IN", "count": limit},
                          headers={"X-Subscription-Token": key, "Accept": "application/json"}, timeout=20)
            if r.status_code != 200:
                raise RuntimeError(f"Brave Search: HTTP {r.status_code} {r.text[:120]}")
            for x in r.json().get("web", {}).get("results", []):
                res.append({"source": "Brave Search", "url": x.get("url"), "title": x.get("title"), "snippet": re.sub("<[^>]+>", "", x.get("description") or ""),
                            "rating": (x.get("rating") or {}).get("ratingValue"), "review_count": (x.get("rating") or {}).get("reviewCount")})
        else:
            r = httpx.post("https://api.tavily.com/search", json={"query": query, "max_results": limit, "country": "india"},
                           headers={"Authorization": f"Bearer {key}"}, timeout=30)
            if r.status_code != 200:
                raise RuntimeError(f"Tavily: HTTP {r.status_code} {r.text[:120]}")
            for x in r.json().get("results", []):
                res.append({"source": "Tavily", "url": x.get("url"), "title": x.get("title"), "snippet": x.get("content") or ""})
    except Exception as e:
        if raise_errors:
            raise
        log.warning("web search failed: %s", e)
    return [x for x in res if x.get("url")]


_robots: dict[str, Optional[RobotFileParser]] = {}


def allowed(url: str) -> bool:
    u = urlparse(url)
    base = f"{u.scheme}://{u.netloc}"
    if base not in _robots:
        rp = RobotFileParser()
        try:
            r = httpx.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=8, follow_redirects=True)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except Exception:
            rp.parse([])
        _robots[base] = rp
    return _robots[base].can_fetch(UA, url)


def fetch(url: str) -> Optional[dict[str, Any]]:
    """A public page as text + structured data, if robots.txt allows us to read it."""
    try:
        if not allowed(url):
            return {"url": url, "blocked": "robots.txt disallows automated reading"}
        r = httpx.get(url, headers={"User-Agent": UA, "Accept-Language": "en-IN,en"}, timeout=12, follow_redirects=True)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return {"url": url, "blocked": f"HTTP {r.status_code}"}
        raw = r.text[:1_500_000]
    except Exception as e:
        return {"url": url, "blocked": f"not reachable ({type(e).__name__})"}
    ld = []
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', raw, re.S | re.I):
        try:
            x = json.loads(m.group(1).strip())
            ld += x if isinstance(x, list) else x.get("@graph", [x]) if isinstance(x, dict) else []
        except Exception:
            pass
    title = htmllib.unescape(re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I).group(1).strip()) if re.search(r"<title", raw, re.I) else ""
    body = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    body = re.sub(r"<br\s*/?>|</(p|div|li|h\d|tr)>", "\n", body, flags=re.I)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", body))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    links = {
        "tel": sorted({re.sub(r"[^\d+]", "", m) for m in re.findall(r'href="tel:([^"]+)"', raw, re.I)})[:3],
        "mailto": sorted({m.split("?")[0] for m in re.findall(r'href="mailto:([^"]+)"', raw, re.I)})[:3],
        "pages": sorted({u for u in (urljoin(str(r.url), m) for m in re.findall(r'href="([^"#]+)"', raw))
                         if urlparse(u).netloc == urlparse(str(r.url)).netloc
                         and not re.search(r"\.(js|css|png|jpe?g|gif|svg|webp|pdf|ico|woff2?|xml)(\?|$)", u, re.I)
                         and re.search(r"product|catalog|office|review|testimonial|about", u, re.I)},
                        key=lambda u: (not re.search(r"review|testimonial", u, re.I), not re.search(r"product|catalog|office", u, re.I), len(u)))[:12],
    }
    return {"url": str(r.url), "title": title, "text": text[:60_000], "ld": ld, "links": links}


# ── extraction ──────────────────────────────────────────────────────────────

PHONE = re.compile(r"(?:\+91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}\b|\b0\d{2,4}[\s-]?\d{6,8}\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")


def _ld_find(ld: list, *types: str) -> list[dict]:
    out = []
    for x in ld:
        if isinstance(x, dict):
            t = x.get("@type")
            ts = t if isinstance(t, list) else [t]
            if any(str(tt) in types for tt in ts):
                out.append(x)
    return out


def structured(page: dict[str, Any]) -> dict[str, Any]:
    """Facts from schema.org data and plain patterns: no model involved."""
    ld = page.get("ld") or []
    biz = (_ld_find(ld, "LocalBusiness", "Organization", "Store", "HomeAndConstructionBusiness", "ElectronicsStore", "FurnitureStore",
                    "HardwareStore", "WholesaleStore") or [{}])[0]
    out: dict[str, Any] = {"name": biz.get("name"), "phone": biz.get("telephone"), "email": biz.get("email"), "reviews": []}
    addr = biz.get("address")
    if isinstance(addr, dict):
        out["city"] = addr.get("addressLocality")
        out["address"] = ", ".join(str(addr.get(k)) for k in ("streetAddress", "addressLocality", "postalCode") if addr.get(k))
    agg = biz.get("aggregateRating") or next((p.get("aggregateRating") for p in _ld_find(ld, "Product") if p.get("aggregateRating")), None)
    if isinstance(agg, dict) and agg.get("ratingValue"):
        try:
            out["rating"] = {"value": float(agg["ratingValue"]), "count": int(agg.get("reviewCount") or agg.get("ratingCount") or 0),
                             "best": float(agg.get("bestRating") or 5), "source": page["url"]}
        except Exception:
            pass
    for rv in (biz.get("review") or []) + [r for p in _ld_find(ld, "Product") for r in (p.get("review") or [])]:
        if isinstance(rv, dict) and rv.get("reviewBody"):
            rating = (rv.get("reviewRating") or {}).get("ratingValue") if isinstance(rv.get("reviewRating"), dict) else None
            author = rv.get("author")
            out["reviews"].append({"text": str(rv["reviewBody"])[:800], "rating": float(rating) if rating else None,
                                   "date": str(rv.get("datePublished") or "")[:10] or None,
                                   "by": (author.get("name") if isinstance(author, dict) else author) or "Online reviewer", "source": page["url"]})
    offers = [p.get("offers") for p in _ld_find(ld, "Product") if p.get("offers")]
    out["ld_products"] = [{"name": p.get("name"), "price": (p.get("offers") or {}).get("price") if isinstance(p.get("offers"), dict) else None}
                          for p in _ld_find(ld, "Product")][:10]
    text = page.get("text", "")
    out["phones"] = sorted({re.sub(r"[\s-]", "", m) for m in PHONE.findall(text)} | set(page["links"]["tel"]))[:3]
    out["emails"] = sorted({e for e in EMAIL.findall(text) if not e.lower().endswith((".png", ".jpg", ".webp"))} | set(page["links"]["mailto"]))[:3]
    out["gstin"] = (GSTIN.findall(text) or [None])[0]
    _ = offers
    return out


EXTRACT = """You read the text of a supplier's web page for a procurement team. Item they want: {item}.
Use ONLY what the page says. Copy text exactly; never guess.
Reply with JSON only:
{{"sells_item": true/false/null (does the page show they sell this item or close variants?),
 "item_evidence": exact short quote from the page showing it (or null),
 "products": up to 5 relevant product names exactly as written,
 "prices": up to 3 exact price quotes for the item from the page, e.g. "Rs. 4,500 / piece" (or []),
 "business_type": "manufacturer" | "distributor" | "dealer" | null (only if the page says so),
 "established": year the business was established if stated (or null),
 "certifications": exact certification mentions, e.g. "ISO 9001:2015" (or []),
 "reviews": up to 6 customer reviews/testimonials copied exactly, each {{"text": ..., "by": name or null, "rating": stars or null}} (or []),
 "customer_claims": up to 3 exact quotes where they state how many customers/clients/orders/projects they have served, e.g. "500+ happy clients" (or [])}}"""


def _in_page(s: Optional[str], text: str) -> bool:
    if not s:
        return False
    norm = lambda x: re.sub(r"\s+", " ", x).strip().lower()
    return norm(str(s))[:120] in norm(text)


CLAIM_WORDS = re.compile(r"customer|client|buyer|order|project|installation|dealer|partner|compan|business|institution|happy|served|deliver", re.I)


def llm_extract(page: dict[str, Any], item: str, chat_json: Callable[[list], dict]) -> dict[str, Any]:
    text = page.get("text", "")
    if len(text) < 200:
        return {}
    # the most relevant part of the page: around mentions of the item words
    words = [w for w in re.findall(r"\w{4,}", item.lower())][:3]
    idx = [m.start() for w in words for m in re.finditer(re.escape(w), text.lower())][:8]
    chunk = text[:5000] + ("\n...\n" + "\n...\n".join(text[max(0, i - 600):i + 900] for i in idx[:3]) if idx else "")
    out = chat_json([{"role": "system", "content": EXTRACT.format(item=item)}, {"role": "user", "content": chunk[:9000]}]) or {}
    # keep only what is really on the page
    res = {
        "sells_item": out.get("sells_item") if out.get("sells_item") in (True, False) else None,
        "item_evidence": out.get("item_evidence") if _in_page(out.get("item_evidence"), text) else None,
        "products": [p for p in (out.get("products") or []) if isinstance(p, str) and _in_page(p, text)][:5],
        "prices": [p for p in (out.get("prices") or []) if isinstance(p, str) and _in_page(p, text) and re.search(r"\d", p)][:3],
        "business_type": out.get("business_type") if out.get("business_type") in ("manufacturer", "distributor", "dealer") else None,
        "established": out.get("established") if isinstance(out.get("established"), int) and 1900 < out["established"] <= datetime.now().year
                       and str(out["established"]) in text else None,
        "certifications": [c for c in (out.get("certifications") or []) if isinstance(c, str) and _in_page(c, text)][:4],
        "reviews": [{"text": r["text"][:800], "by": r.get("by") if isinstance(r.get("by"), str) else None,
                     "rating": float(r["rating"]) if isinstance(r.get("rating"), (int, float)) and 0 < r["rating"] <= 5 else None, "source": page["url"]}
                    for r in (out.get("reviews") or []) if isinstance(r, dict) and isinstance(r.get("text"), str) and len(r["text"]) > 15 and _in_page(r["text"], text)][:6],
    }
    res["customer_claims"] = [c for c in (out.get("customer_claims") or []) if isinstance(c, str) and re.search(r"\d", c) and CLAIM_WORDS.search(c)
                              and _in_page(c, text)][:3]
    if res["sells_item"] and not res["item_evidence"] and not res["products"]:
        res["sells_item"] = None  # a claim we can't point to on the page isn't evidence
    return res


def parse_price(quotes: list[str]) -> Optional[float]:
    for q in quotes:
        m = re.search(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)", q, re.I) or re.search(r"([\d,]{2,}(?:\.\d+)?)", q)
        if m:
            try:
                v = float(m.group(1).replace(",", ""))
                if v > 0:
                    return v
            except ValueError:
                pass
    return None


# ── reviews for a business we already found (e.g. on the map) ──────────────

_GENERIC = {"the", "and", "of", "pvt", "ltd", "private", "limited", "llp", "co", "company", "india", "shop", "store", "stores", "mart",
            "traders", "trading", "enterprise", "enterprises", "agency", "agencies", "sales", "services", "service", "solutions",
            "industries", "industry", "corporation", "corp", "group", "brothers", "bros", "sons", "and", "amp", "new", "shree", "shri", "sri"}


def name_tokens(name: str) -> set[str]:
    words = set(re.findall(r"[a-z0-9]{2,}", (name or "").lower()))
    return (words - _GENERIC) or words


def same_name(ours: str, theirs: str) -> bool:
    """Is `theirs` (a search result, a listing title) this business? Its distinctive words must all appear;
    "Sharma Electricals" must not pick up "Sharma Furniture"."""
    a, b = name_tokens(ours), set(re.findall(r"[a-z0-9]{2,}", (theirs or "").lower()))
    return bool(a) and len(a & b) / len(a) >= (1.0 if len(a) <= 2 else 0.75)


def lookup_reviews(v: dict[str, Any], chat_json: Optional[Callable] = None, budget_s: float = 45) -> dict[str, Any]:
    """Find this business's public rating and reviews by NAME and LOCATION: Google Places (the same place within ~1.5 km),
    then web results (B2B listings, directories) whose page is clearly the same business. Only the business name and its
    city/area are sent to the search provider; nothing about what we are buying. Nothing is kept unless it matches."""
    t0 = time.time()
    name, city = v["name"], v.get("city") or ""
    area = ((v.get("contact") or {}).get("address") or "").split(",")
    where = ", ".join(x.strip() for x in area[-3:] if x.strip()) or city
    out: dict[str, Any] = {"found": [], "searched": [], "skipped": [], "no_provider": not sources()[1:]}
    hit = cache_get("reviews", v["id"], 7)
    if hit is not None:
        return dict(hit, cached=True)
    approx = (v.get("online") or {}).get("location_approx")
    if search_keys.get("google_places"):
        try:
            res = places_search(f"{name} {where}", v["lat"], v["lon"], limit=5, radius_m=3000.0)
            out["searched"].append(f"Google Places: “{name} {where}” ({len(res)} results)")
            from procureai.market import db
            for c in res:
                km = db.haversine_km((v["lat"], v["lon"]), (c["lat"], c["lon"]))
                if not same_name(name, c["name"]):
                    out["skipped"].append(f"{c['name']}: different name")
                    continue
                if km > (5 if approx else 1.5):
                    out["skipped"].append(f"{c['name']}: {km:.1f} km away, probably another branch or business")
                    continue
                if c.get("rating") or c.get("reviews"):
                    out["found"].append({"source": "Google Maps", "url": c.get("source_url"), "ratings":
                                         [{"source": "Google", "value": c["rating"]["value"], "best": 5, "count": c["rating"]["count"]}] if c.get("rating") else [],
                                         "reviews": [{"text": r["text"], "by": r.get("by"), "rating": r.get("rating"), "date": r.get("date")} for r in c["reviews"]],
                                         "phones": [c["phone"]] if c.get("phone") else [], "address": c.get("address")})
                break
        except Exception as e:
            out["searched"].append(f"Google Places failed: {e}")
    if search_keys.get("brave") or search_keys.get("tavily"):
        rs = web_search(f'"{name}" {city} reviews', limit=8)
        out["searched"].append(f"{rs[0]['source'] if rs else 'Web search'}: “{name}” {city} reviews ({len(rs)} results)")
        own = urlparse((v.get("contact") or {}).get("website") or "").netloc
        done_hosts = set()
        for w in rs:
            host = urlparse(w["url"]).netloc
            if host in done_hosts or (own and host == own) or time.time() - t0 > budget_s:
                continue
            if not same_name(name, w.get("title") or ""):
                out["skipped"].append(f"{host}: “{(w.get('title') or '')[:60]}” is not this business")
                continue
            done_hosts.add(host)
            got = {"source": host.replace("www.", ""), "url": w["url"], "ratings": [], "reviews": [], "phones": [], "address": None}
            if w.get("rating"):
                got["ratings"].append({"source": got["source"], "value": float(w["rating"]), "best": 5, "count": int(w.get("review_count") or 0)})
            page = fetch(w["url"])
            if page and not page.get("blocked"):
                st = structured(page)
                txt = page.get("text", "")
                same_place = (city.lower() in txt.lower()) or any(evidence_digits(p) in re.sub(r"\D", "", txt)
                                                                   for p in [(v.get("contact") or {}).get("phone")] if p)
                if not same_place:
                    out["skipped"].append(f"{host}: page doesn't mention {city} or their phone, may be another business with the same name")
                    continue
                if st.get("rating") and not got["ratings"]:
                    got["ratings"].append({"source": got["source"], "value": st["rating"]["value"], "best": st["rating"]["best"], "count": st["rating"]["count"]})
                got["reviews"] += [{"text": r["text"], "by": r.get("by"), "rating": r.get("rating"), "date": r.get("date")} for r in st["reviews"]]
                if not got["reviews"] and chat_json and time.time() - t0 < budget_s:
                    ex = llm_extract(page, (v.get("categories") or ["their products"])[0].replace("_", " "), chat_json)
                    got["reviews"] += [{"text": r["text"], "by": r.get("by"), "rating": r.get("rating"), "date": None} for r in ex.get("reviews", [])]
            elif page:
                out["skipped"].append(f"{host}: {page['blocked']}")
            if got["ratings"] or got["reviews"]:
                out["found"].append(got)
    out["seconds"] = round(time.time() - t0)
    if not out["no_provider"]:
        cache_put("reviews", v["id"], out)
    return out


def evidence_digits(phone: Optional[str]) -> str:
    return re.sub(r"\D", "", phone or "")[-10:] or "@@"


# ── vendor records ──────────────────────────────────────────────────────────

def vendor_id(name: str, lat: float, lon: float) -> str:
    return "ONL-" + hashlib.sha1(f"{name.lower()}|{lat:.3f}|{lon:.3f}".encode()).hexdigest()[:6].upper()


def nearest_city(lat: float, lon: float) -> tuple[str, dict[str, Any]]:
    from procureai.market import db
    return min(db.cities().items(), key=lambda kv: db.haversine_km((lat, lon), (kv[1]["lat"], kv[1]["lon"])))


def build_vendor(c: dict[str, Any], facts: dict[str, Any], ptype: str, t: dict[str, Any], found_at: str) -> dict[str, Any]:
    """A vendor record: real fields from the sources, simulated commercial terms for its agent, every field labelled."""
    vid = vendor_id(c["name"], c["lat"], c["lon"])
    r = rng_for(vid, ptype, "online")
    city, cinfo = nearest_city(c["lat"], c["lon"])
    kind = facts.get("business_type") or "dealer"
    real_price = parse_price(facts.get("prices") or [])
    ref = float(t.get("reference_price") or 1000)
    if real_price and not (ref * 0.2 <= real_price <= ref * 5):
        real_price = None  # a page price that far off is probably for something else (a set, a different size)
    lp = real_price or ref * r.uniform(0.95, 1.25)
    lp = round(lp, 2) if lp < 100 else float(round(lp))
    phone = c.get("phone") or (facts.get("phones") or [None])[0]
    email = c.get("email") or (facts.get("emails") or [None])[0]
    reviews = []
    for i, rv in enumerate(facts.get("reviews") or []):
        reviews.append({"id": f"{vid}-W{i + 1:02d}", "by": rv.get("by") or "Online reviewer", "rating": rv.get("rating"), "date": rv.get("date"),
                        "text": rv["text"], "source": rv.get("source"), "synthetic": False})
    real = ["name", "location"] + [k for k, v in (("phone", phone), ("email", email), ("website", c.get("website")), ("address", c.get("address")),
                                                     ("reviews", reviews), ("public_rating", facts.get("rating")), ("list_price", real_price),
                                                     ("established", facts.get("established")), ("certifications", facts.get("certifications"))) if v]
    return {
        "id": vid, "name": c["name"], "type": kind, "city": city, "state": cinfo["state"], "lat": c["lat"], "lon": c["lon"],
        "established": facts.get("established"), "employees": None, "gst_verified": None, "gstin_stated": facts.get("gstin"),
        "certifications": facts.get("certifications") or [],
        "contact": {"person": None, "phone": phone, "email": email, "website": c.get("website"), "address": c.get("address")},
        "payment_terms": r.choice(["50% advance, 50% before dispatch", "100% advance", "30% advance, 70% on delivery", "100% against delivery"]),
        "categories": [ptype],
        "products": [{
            "sku": f"WEB-{vid[4:]}-{ptype[:6].upper()}", "type": ptype, "name": t["label"], "brand": None, "specs": {}, "to_spec": True,
            "unit": t["unit"], "unit_weight_kg": t.get("unit_weight_kg", 1.0), "hsn": t.get("hsn", "—"), "gst_pct": t.get("gst_pct", 18),
            "stock": int(r.choice([0, 1, 1, 2]) * r.randint(20, 600)), "list_price": lp, "floor_price": round(lp * r.uniform(0.82, 0.93), 2),
            "moq": r.choice([1, 5, 10, 25]), "bulk_tiers": [{"min_qty": 100, "discount_pct": 3}, {"min_qty": 1000, "discount_pct": 6}],
            "dispatch_days": r.randint(2, 7), "supply": {"kind": "restock", "per_month": r.randint(200, 4000), "start_lag_days": r.randint(5, 15)},
            "warranty_months": r.choice([0, 6, 12, 12]), "price_source": facts.get("price_url") if real_price else "simulated",
            "price_quote": (facts.get("prices") or [None])[0] if real_price else None,
        }],
        "reviews": reviews, "public_rating": facts.get("rating"), "signals": facts.get("signals") or {}, "history": [], "flags": [], "blacklisted": False,
        "private": {
            "negotiation": {"style": r.choice(["firm", "moderate", "flexible"]), "opening_markup_pct": round(r.uniform(2, 9), 1), "concession": r.choice([0.3, 0.4, 0.5]),
                            "max_rounds": r.choice([2, 3, 3]), "quote_delay_days": [0.4, 2.0], "reply_delay_days": [0.1, 0.6], "no_response_prob": 0.05,
                            "freight_flex": r.choice(["never", "partial", "full"])},
            "reliability": {"tier": "unknown", "on_time_prob": 0.7, "delay_days": [2, 8], "honesty": 0.7, "damage_rate": 0.01},
        },
        "online": {
            "found_via": c["source"], "source_url": c.get("source_url"), "osm_id": c.get("osm_id"), "found_at": found_at,
            "pages_read": facts.get("pages_read", []), "pages_blocked": facts.get("pages_blocked", []),
            "sells_item": facts.get("sells_item"), "item_evidence": facts.get("item_evidence"), "products_seen": facts.get("products") or [],
            "supplier_check": facts.get("supplier_check"), "location_approx": bool(c.get("location_approx")), "place_id": c.get("place_id"),
            "real_fields": real,
            "simulated_fields": ["agent conversation", "stock", "dispatch time", "payment terms", "negotiation behaviour", "delivery performance"]
                                + ([] if real_price else ["rate"]),
            "discovery_chat": [],
        },
        "synthetic": False, "simulated_agent": True,
    }


# ── is this really a supplier? ──────────────────────────────────────────────

NOT_SUPPLIER = re.compile(
    r"electricity (distribution|supply|board)|power (distribution|supply) (co|company|ltd|limited)|\bdiscom\b|\butility\b|electricity\b.*\b(ltd|limited)"
    r"|municipal|nagar (nigam|palika)|\bgovt\b|government|police|\bbank\b|\batm\b|hospital|clinic|school|college|university|temple|mandir|church|mosque"
    r"|petrol|fuel station|restaurant|hotel|\bcafe\b|salon|parlour|gym\b", re.I)


def obviously_not_supplier(c: dict[str, Any]) -> Optional[str]:
    """Cheap rules for listings that are clearly not shops selling goods (e.g. a power utility tagged shop=electrical)."""
    tags = c.get("tags") or {}
    if tags.get("power") or tags.get("office") in ("government", "energy_supplier", "utility") or tags.get("amenity"):
        return "a utility/office/amenity, not a shop"
    if m := NOT_SUPPLIER.search(c["name"] + " " + str(tags.get("operator", ""))):
        return f"name suggests it isn't a supplier (“{m.group(0)}”)"
    return None


SUPPLIER_CHECK = """A procurement team wants to buy: {item}.
Decide if this business would sell that item to a business customer (retailer, dealer, distributor, wholesaler or manufacturer of it or close variants).
A shop or store that sells it (or that category of goods) at retail counts as a supplier: we can buy from shops too.
NOT a supplier: a power/electricity utility, an electrician or contractor offering only services, a repair shop, a bank, a school,
a business in a clearly different trade. If the information is thin, answer "unclear" rather than "not_supplier".
Reply with JSON only: {{"verdict": "supplier" | "not_supplier" | "unclear", "reason": "max 12 words"}}"""


def supplier_check(c: dict[str, Any], item: str, page_text: str, chat_json: Callable) -> dict[str, str]:
    desc = (f"Name: {c['name']}\nListed as: {json.dumps(c.get('tags') or {})}\nAddress: {c.get('address') or '-'}\n"
            f"Search snippet: {c.get('snippet') or '-'}\nWebsite text (start): {page_text[:1500] or '-'}")
    out = chat_json([{"role": "system", "content": SUPPLIER_CHECK.format(item=item)}, {"role": "user", "content": desc}]) or {}
    v = out.get("verdict") if out.get("verdict") in ("supplier", "not_supplier", "unclear") else "unclear"
    reason = str(out.get("reason") or "")[:100]
    if v == "not_supplier" and (not (page_text or c.get("snippet")) or re.search(r"\b(retail|shop|store|dealer|sells?)\b", reason, re.I)
                                and not re.search(r"\b(not|no|only|doesn'?t|service)\b", reason, re.I)):
        # a small model judging from a name and a map tag alone is too unreliable to drop a real shop: keep it, flagged
        v = "unclear"
    return {"verdict": v, "reason": reason}


# ── trust signals that don't need reviews ───────────────────────────────────

def domain_age(url: Optional[str]) -> Optional[dict[str, Any]]:
    """When the website's domain was registered (RDAP, the official successor of WHOIS; no key)."""
    if not url:
        return None
    host = urlparse(url).netloc.lower().split(":")[0]
    host = re.sub(r"^www\.", "", host)
    parts = host.split(".")
    dom = ".".join(parts[-3:]) if len(parts) >= 3 and parts[-2] in ("co", "org", "net", "gov", "ac") and parts[-1] == "in" else ".".join(parts[-2:])
    if not dom or "." not in dom:
        return None
    hit = cache_get("rdap", dom, 30)
    if hit is not None:
        return hit or None
    res: dict[str, Any] = {}
    try:
        r = httpx.get(f"https://rdap.org/domain/{dom}", headers={"User-Agent": UA}, timeout=15, follow_redirects=True)
        if r.status_code == 200:
            ev = {e.get("eventAction"): e.get("eventDate") for e in r.json().get("events", [])}
            if ev.get("registration"):
                res = {"domain": dom, "registered": ev["registration"][:10], "source": f"https://rdap.org/domain/{dom}"}
    except Exception as e:
        log.info("rdap %s: %s", dom, e)
    cache_put("rdap", dom, res)
    return res or None


def osm_since(osm_id: Optional[str]) -> Optional[str]:
    """When the business was first mapped on OpenStreetMap (a physical shop someone recorded)."""
    if not osm_id:
        return None
    hit = cache_get("osmhist", osm_id, 30)
    if hit is not None:
        return hit or None
    since = ""
    try:
        r = httpx.get(f"https://api.openstreetmap.org/api/0.6/{osm_id}/history.json", headers={"User-Agent": UA}, timeout=15)
        if r.status_code == 200:
            els = r.json().get("elements", [])
            since = min((e.get("timestamp", "") for e in els if e.get("timestamp")), default="")[:10]
    except Exception as e:
        log.info("osm history %s: %s", osm_id, e)
    cache_put("osmhist", osm_id, since)
    return since or None


GST_STATES = {"01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand", "06": "Haryana",
              "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "18": "Assam", "19": "West Bengal", "20": "Jharkhand",
              "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat", "27": "Maharashtra", "29": "Karnataka",
              "30": "Goa", "32": "Kerala", "33": "Tamil Nadu", "36": "Telangana", "37": "Andhra Pradesh"}


def gstin_check(g: Optional[str], state: Optional[str]) -> Optional[dict[str, Any]]:
    """Offline checks on a GSTIN printed on the website: format, check digit, and whether its state matches the address.
    (Confirming it is active needs the GST portal, which this prototype doesn't use.)"""
    if not g:
        return None
    g = g.strip().upper()
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    ok_format = bool(GSTIN.fullmatch(g))
    ok_check = False
    if ok_format:
        total = 0
        for i, ch in enumerate(g[:14]):
            prod = chars.index(ch) * (2 if i % 2 else 1)
            total += prod // 36 + prod % 36
        ok_check = chars[(36 - total % 36) % 36] == g[14]
    gst_state = GST_STATES.get(g[:2])
    return {"gstin": g, "format_ok": ok_format, "checksum_ok": ok_check, "state": gst_state,
            "state_matches": (gst_state == state) if gst_state and state else None}


def collect_signals(c: dict[str, Any], facts: dict[str, Any], state: Optional[str]) -> dict[str, Any]:
    """Trust evidence that doesn't depend on reviews. Every value is real and carries its source."""
    web = c.get("website")
    sig: dict[str, Any] = {"https": web.startswith("https")} if web else {}
    if da := domain_age(web):
        sig["domain"] = da
    if since := osm_since(c.get("osm_id")):
        sig["osm_since"] = since
    if g := gstin_check(facts.get("gstin"), state):
        sig["gstin"] = g
    site_phones = {re.sub(r"\D", "", p)[-10:] for p in facts.get("phones") or []}
    listed = re.sub(r"\D", "", c.get("phone") or "")[-10:]
    if listed and site_phones:
        sig["phone_consistent"] = listed in site_phones
    emails = facts.get("emails") or ([c["email"]] if c.get("email") else [])
    if emails and web:
        host = re.sub(r"^www\.", "", urlparse(web).netloc.lower())
        sig["email_on_own_domain"] = any(e.lower().split("@")[-1].endswith(host.split(":")[0]) for e in emails)
        sig["free_email"] = any(re.search(r"@(gmail|yahoo|hotmail|outlook|rediffmail)\.", e, re.I) for e in emails)
    sig["physical_address"] = bool(c.get("address"))
    if claims := [c for c in facts.get("customer_claims") or [] if CLAIM_WORDS.search(c)]:
        sig["customer_claims"] = claims[:3]
    if (rt := facts.get("rating")) and rt.get("count"):
        sig["public_ratings"] = {"count": rt["count"], "value": rt["value"], "source": rt.get("source")}
    return sig


def _read_business(c: dict[str, Any], item: dict[str, Any], chat_json: Optional[Callable], deadline: float) -> dict[str, Any]:
    """Read one business's website (cached for a week) and extract facts. Runs in a worker thread."""
    facts: dict[str, Any] = {"pages_read": [], "pages_blocked": [], "reviews": list(c.get("reviews") or []), "rating": c.get("rating"), "first_text": ""}
    if not c.get("website"):
        return facts
    ck = f"{c['website']}|{item['key']}"
    hit = cache_get("pages", ck, 7)
    if hit:
        hit["reviews"] = list(c.get("reviews") or []) + [r for r in hit.get("reviews", []) if r.get("source") != c.get("source_url")]
        hit["rating"] = c.get("rating") or hit.get("rating")
        return hit
    page = fetch(c["website"])
    pages = [page] if page else []
    if page and not page.get("blocked") and time.time() < deadline - 15:
        for extra in page["links"]["pages"][:1]:  # a reviews / products page if linked
            if p2 := fetch(extra):
                pages.append(p2)
    for p in pages:
        if p.get("blocked"):
            facts["pages_blocked"].append({"url": p["url"], "why": p["blocked"]})
            continue
        facts["pages_read"].append(p["url"])
        facts["first_text"] = facts["first_text"] or (p.get("title", "") + "\n" + p.get("text", "")[:1500])
        st = structured(p)
        for k in ("phones", "emails"):
            facts[k] = sorted(set(facts.get(k, [])) | set(st.get(k) or []))[:3]
        facts["gstin"] = facts.get("gstin") or st.get("gstin")
        facts["rating"] = facts.get("rating") or st.get("rating")
        facts["reviews"] += st["reviews"]
        if not c.get("address") and st.get("address"):
            facts["address"] = st["address"]
        if chat_json and time.time() < deadline:
            ex = llm_extract(p, item["label"], chat_json)
            for k in ("sells_item", "item_evidence", "business_type", "established"):
                if ex.get(k) is not None and facts.get(k) is None:
                    facts[k] = ex[k]
            facts["products"] = (facts.get("products") or []) + ex.get("products", [])
            if ex.get("prices") and not facts.get("prices"):
                facts["prices"], facts["price_url"] = ex["prices"], p["url"]
            facts["certifications"] = sorted(set((facts.get("certifications") or []) + ex.get("certifications", [])))
            facts["customer_claims"] = (facts.get("customer_claims") or []) + ex.get("customer_claims", [])
            have = {r["text"][:60] for r in facts["reviews"]}
            facts["reviews"] += [r for r in ex.get("reviews", []) if r["text"][:60] not in have]
    if facts["pages_read"]:
        cache_put("pages", ck, {k: v for k, v in facts.items() if k != "rating" or v})
    return facts


def discover(item: dict[str, Any], dest: dict[str, Any], progress: Callable[[str], None], chat_json: Optional[Callable] = None,
             review_llm: Optional[Callable] = None, limit: int = 6, budget_s: float = 75) -> dict[str, Any]:
    """Search, filter, read, extract, check. `item` = {key, label, osm_shop, search_terms, product_type dict}.
    Network work, no locks held. Sources are asked in parallel; websites are read in parallel within a time budget."""
    if not ENABLED:
        return {"vendors": [], "searched": [], "excluded": [], "error": "Online search is switched off (KAYA_ONLINE=off)."}
    t0 = time.time()
    found_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    searched: list[str] = []
    cands: list[dict[str, Any]] = []
    query = f"{item.get('search_terms') or item['label'] + ' supplier'} {dest['city']}"
    names = ["OpenStreetMap"] + [search_keys.PROVIDERS[k]["label"] for k in ("google_places", "brave", "tavily") if search_keys.get(k)]
    progress(f"Searching {', '.join(names)} for {item['label'].lower()} suppliers near {dest['city']}…")

    def osm():
        try:
            res = osm_search(item.get("osm_shop"), dest["lat"], dest["lon"])
            return res, f"OpenStreetMap: {len(res)} businesses tagged shop={item.get('osm_shop') or 'hardware'} near {dest['city']}"
        except Exception as e:
            log.info("overpass failed (%s); trying Nominatim", e)
            res = nominatim_search(item["label"], dest["city"], dest["lat"], dest["lon"])
            return res, (f"OpenStreetMap (Overpass busy, used the Nominatim geocoder instead): {len(res)} businesses" if res
                         else "OpenStreetMap: servers busy and the fallback found nothing")

    def places():
        if not search_keys.get("google_places"):
            return [], None
        try:
            res = places_search(query, dest["lat"], dest["lon"])
            return res, f"Google Places: {len(res)} businesses for “{query}”"
        except Exception as e:
            return [], f"Google Places failed: {e}"

    def web():
        if not (search_keys.get("brave") or search_keys.get("tavily")):
            return [], None
        rs = web_search(query)
        out = []
        for w in rs:
            host = urlparse(w["url"]).netloc
            out.append({"source": w["source"], "source_url": w["url"], "name": re.split(r"\s[-|–:]\s", w.get("title") or host)[0][:80],
                        "lat": dest["lat"], "lon": dest["lon"], "website": w["url"], "phone": None, "email": None, "address": None,
                        "snippet": w.get("snippet"), "location_approx": True,
                        "rating": {"value": float(w["rating"]), "count": int(w.get("review_count") or 0), "best": 5, "source": w["url"]} if w.get("rating") else None})
        return out, f"{rs[0]['source'] if rs else 'Web search'}: {len(rs)} results for “{query}”"

    with ThreadPoolExecutor(max_workers=3) as ex:
        for res, note in (f.result() for f in [ex.submit(osm), ex.submit(places), ex.submit(web)]):
            cands += res
            if note:
                searched.append(note)
    # Google Places / web results first (they carry ratings and reviews), then OSM; one entry per business name
    order = {"Google Places": 0, "Brave Search": 1, "Tavily": 1, "OpenStreetMap": 2}
    cands.sort(key=lambda c: order.get(c["source"], 3))
    seen, uniq = set(), []
    for c in cands:
        k = re.sub(r"\W+", "", c["name"].lower())[:24]
        if k and k not in seen:
            seen.add(k)
            uniq.append(c)
    excluded = []
    keep = []
    for c in uniq:
        if why := obviously_not_supplier(c):
            excluded.append({"name": c["name"], "reason": why, "source": c["source"]})
        else:
            keep.append(c)
    if not keep:
        return {"vendors": [], "searched": searched, "excluded": excluded, "error": None}
    pick = keep[: limit + 4]
    progress(f"Found {len(uniq)} businesses ({len(excluded)} clearly not suppliers). Reading {sum(1 for c in pick if c.get('website'))} websites in parallel…")

    deadline = t0 + budget_s
    results: dict[int, dict] = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(_read_business, c, item, chat_json, deadline): i for i, c in enumerate(pick)}
        done, not_done = wait(futs, timeout=max(5, deadline - time.time()))
        for f in done:
            try:
                results[futs[f]] = f.result()
            except Exception as e:
                log.info("read failed: %s", e)
        for f in not_done:
            f.cancel()
    vendors = []
    state_of = lambda c: nearest_city(c["lat"], c["lon"])[1]["state"]
    for i, c in enumerate(pick):
        facts = results.get(i) or {"pages_read": [], "pages_blocked": [{"url": c.get("website") or "", "why": "not read within the time limit"}] if c.get("website") else [],
                                    "reviews": list(c.get("reviews") or []), "rating": c.get("rating"), "first_text": ""}
        if facts.get("address") and not c.get("address"):
            c["address"] = facts["address"]
        if chat_json:
            chk = supplier_check(c, item["label"], facts.get("first_text", ""), chat_json)
            if chk["verdict"] == "not_supplier" and not facts.get("sells_item"):
                excluded.append({"name": c["name"], "reason": chk["reason"] or "not a supplier of this item", "source": c["source"]})
                continue
            facts["supplier_check"] = chk
        if c["source"] != "OpenStreetMap" and facts.get("sells_item") is False:
            excluded.append({"name": c["name"], "reason": "their page doesn't show this item", "source": c["source"]})
            continue
        facts["signals"] = collect_signals(c, facts, state_of(c))
        v = build_vendor(c, facts, item["key"], item["product_type"], found_at)
        if v["reviews"]:
            from procureai.market.reviews import analyse
            ra = analyse(v["reviews"], llm=review_llm)
            v["online"]["review_analysis"] = {k: ra[k] for k in ("rating", "stated_avg", "review_count", "confidence", "summary", "flags", "aspects")}
        vendors.append(v)
    need = [v for v in vendors if not v["reviews"] and not v.get("public_rating")]
    left = deadline + 30 - time.time()
    if need and len(sources()) > 1 and left > 8:
        # businesses from the map carry no reviews: look each one up by name and location
        progress(f"Looking up ratings and reviews for {len(need)} of them by name…")
        from procureai.market import evidence
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = {ex.submit(lookup_reviews, v, chat_json, min(30.0, left)): v for v in need}
            wait(futs, timeout=left)
            for f, v in futs.items():
                if f.done() and not f.exception():
                    for g in f.result()["found"]:
                        if e := evidence.add_found(v["id"], g, "KayaAI (online lookup)"):
                            v["reviews"] += [dict(r, id=f"{v['id']}-{e['id']}-{i}", synthetic=False, found_online=True) for i, r in enumerate(e["reviews"])]
    vendors.sort(key=lambda v: ({True: 0, None: 1, False: 2}[v["online"]["sells_item"]], -len(v["reviews"]),
                                -len(v["online"]["products_seen"]), not v["contact"].get("website")))
    return {"vendors": vendors[:limit], "searched": searched, "excluded": excluded, "error": None, "seconds": round(time.time() - t0)}
