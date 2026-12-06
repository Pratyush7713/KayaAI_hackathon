"""Photos people attach in the assistant or in a vendor conversation (e.g. damaged goods as complaint evidence).

Stored on this machine under storage/uploads; nothing is sent to any outside service. Vendors here are simulated
agents, so "sending" a photo means it is attached to the message in our records, where the vendor's agent and the
vendor portal can see it.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import uuid4

from procureai.backend.workspace import STORAGE

DIR = Path(STORAGE) / "uploads"
INDEX = DIR / "index.json"
MAX_BYTES = 8 * 1024 * 1024
MAX_PER_MESSAGE = 10
# checked against the file's first bytes, not its name or the browser's claim
KINDS = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/webp": (b"RIFF",), "image/gif": (b"GIF87a", b"GIF89a")}
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
_LOCK = threading.Lock()


class UploadError(Exception):
    pass


def _sniff(data: bytes) -> Optional[str]:
    for kind, magics in KINDS.items():
        if any(data.startswith(m) for m in magics) and (kind != "image/webp" or data[8:12] == b"WEBP"):
            return kind
    return None


def _load() -> dict[str, Any]:
    try:
        return json.loads(INDEX.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save(data: bytes, name: str, user: str) -> dict[str, Any]:
    if not data:
        raise UploadError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise UploadError(f"{name}: too large (max {MAX_BYTES // (1024 * 1024)} MB).")
    kind = _sniff(data)
    if not kind:
        raise UploadError(f"{name}: only photos can be attached (JPEG, PNG, WebP or GIF).")
    fid = uuid4().hex[:16]
    meta = {"id": fid, "name": (Path(name or "photo").name or "photo")[:120], "type": kind, "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(), "by": user, "uploaded_at": datetime.now(timezone.utc).isoformat(),
            "url": f"/files/{fid}"}
    with _LOCK:
        DIR.mkdir(parents=True, exist_ok=True)
        (DIR / f"{fid}.{EXT[kind]}").write_bytes(data)
        idx = _load()
        idx[fid] = meta
        INDEX.write_text(json.dumps(idx, indent=1))
    return meta


def get(fid: str) -> Optional[dict[str, Any]]:
    return _load().get(fid)


def path(fid: str) -> Optional[Path]:
    m = get(fid)
    if not m:
        return None
    p = DIR / f"{fid}.{EXT[m['type']]}"
    return p if p.exists() else None


def resolve(ids: list[str], user: str) -> list[dict[str, Any]]:
    """The attachments of a message: only files this user uploaded, in order, without duplicates."""
    idx = _load()
    out, seen = [], set()
    for i in ids[:MAX_PER_MESSAGE]:
        m = idx.get(str(i))
        if m and m["by"] == user and i not in seen:
            seen.add(i)
            out.append({k: m[k] for k in ("id", "name", "type", "size", "url")})
    return out
