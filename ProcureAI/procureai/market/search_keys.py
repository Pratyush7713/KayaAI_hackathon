"""API keys for the optional online search providers.

Keys come from the environment (BRAVE_API_KEY, TAVILY_API_KEY, GOOGLE_PLACES_API_KEY) or from
Settings → AI infrastructure in the app, which stores them in storage/config/search_keys.json on
this machine (file mode 600). The API never returns a key, only whether one is set.

Why these: free search pages (DuckDuckGo, Bing HTML) answer automated requests with a bot check,
and getting around that would break their terms. These providers offer official APIs:
  * Google Places: real businesses with their Google rating, number of ratings and up to 5 recent
    reviews: the best source of real reviews for Indian suppliers.
  * Brave Search, Tavily: web results (supplier sites, B2B listings, directories).
"""

from __future__ import annotations

import json
import os
from typing import Optional

from procureai.config import ROOT_DIR

FILE = ROOT_DIR / "storage" / "config" / "search_keys.json"
PROVIDERS = {
    "google_places": {"env": "GOOGLE_PLACES_API_KEY", "label": "Google Places", "gives": "businesses, Google rating, no. of ratings, reviews",
                      "signup": "https://developers.google.com/maps/documentation/places/web-service/get-api-key"},
    "brave": {"env": "BRAVE_API_KEY", "label": "Brave Search", "gives": "web results: supplier sites, B2B listings",
              "signup": "https://brave.com/search/api/"},
    "tavily": {"env": "TAVILY_API_KEY", "label": "Tavily", "gives": "web results: supplier sites, B2B listings",
               "signup": "https://tavily.com/"},
}


def _stored() -> dict[str, str]:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def get(provider: str) -> Optional[str]:
    return os.getenv(PROVIDERS[provider]["env"]) or _stored().get(provider) or None


def set_key(provider: str, key: Optional[str]) -> None:
    if provider not in PROVIDERS:
        raise KeyError(provider)
    d = _stored()
    if key:
        d[provider] = key.strip()
    else:
        d.pop(provider, None)
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(d), encoding="utf-8")
    try:
        os.chmod(FILE, 0o600)
    except OSError:
        pass


def status() -> list[dict]:
    out = []
    for k, p in PROVIDERS.items():
        key = get(k)
        out.append({"provider": k, "label": p["label"], "gives": p["gives"], "signup": p["signup"], "configured": bool(key),
                    "from": "environment" if os.getenv(p["env"]) else "settings" if key else None,
                    "hint": f"…{key[-4:]}" if key and len(key) > 8 else None})
    return out
