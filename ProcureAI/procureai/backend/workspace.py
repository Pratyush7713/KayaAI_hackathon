"""Workspace endpoints used by the KayaAI web app.

Everything here runs locally: no endpoint calls an external service.
Persistence is append-only JSONL under storage/ (audit-friendly, survives restarts).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Literal, Optional

import httpx
from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from procureai.config import ROOT_DIR, get_settings
from procureai.document_processing.parser import DocumentParser
from procureai.document_processing.requirement_extractor import extract_requirement_from_file
from procureai.llm.provider import get_llm_provider
from procureai.schemas.common import new_id, utc_now
from procureai.tools.evidence_resolver import read_pages, resolve_evidence_file

router = APIRouter()
settings = get_settings()
STORAGE = ROOT_DIR / "storage"
ALLOWED_UPLOADS = {".pdf", ".docx", ".xlsx", ".xls", ".csv", ".txt"}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


# ---------------------------------------------------------------- persistence
def append_jsonl(name: str, row: dict[str, Any]) -> None:
    STORAGE.mkdir(parents=True, exist_ok=True)
    with (STORAGE / name).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, default=str) + "\n")


def read_jsonl(name: str, limit: int = 500) -> list[dict[str, Any]]:
    p = STORAGE / name
    if not p.exists():
        return []
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return list(reversed(rows))[:limit]


# ---------------------------------------------------------------- system
def _gpu() -> Optional[dict[str, Any]]:
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return {"available": False, "detail": (out.stderr or "nvidia-smi returned no data").strip()[:200]}
        name, total, used, util = [x.strip() for x in out.stdout.splitlines()[0].split(",")]
        return {"available": True, "name": name, "memory_total_mb": int(total),
                "memory_used_mb": int(used), "utilization_pct": int(util)}
    except Exception as exc:  # pragma: no cover - hardware specific
        return {"available": False, "detail": str(exc)[:200]}


def _memory() -> Optional[dict[str, int]]:
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            info[k] = int(v.strip().split()[0]) // 1024
        return {"total_mb": info["MemTotal"], "available_mb": info["MemAvailable"]}
    except Exception:
        return None


def _ollama_models() -> dict[str, Any]:
    try:
        r = httpx.get(f"{settings.llm_base_url}/api/tags", timeout=2)
        r.raise_for_status()
        return {"reachable": True, "models": [m.get("name") for m in r.json().get("models", [])]}
    except Exception as exc:
        return {"reachable": False, "models": [], "detail": type(exc).__name__}


@router.get("/system/status")
def system_status() -> dict[str, Any]:
    llm = get_llm_provider()
    ollama = _ollama_models()
    storage_ok = STORAGE.exists() and STORAGE.is_dir()
    return {
        "checked_at": utc_now().isoformat(),
        "deployment_mode": "private" if settings.app_env == "private" else settings.app_env,
        "offline_mode": settings.offline_mode,
        "cloud_llm_enabled": settings.cloud_benchmark_enabled,
        "llm": {
            "runtime": "ollama" if settings.llm_provider == "ollama" else settings.llm_provider,
            "configured_model": settings.llm_model,
            "active_provider": llm.name,
            "active_model": llm.model_name,
            "available": llm.available(),
            "base_url": settings.llm_base_url,
            "ollama": ollama,
            "configured_model_pulled": settings.llm_model in ollama["models"],
        },
        "embedding_model": settings.embedding_model,
        "storage": {"backend": "jsonl", "path": str(STORAGE), "ok": storage_ok},
        "database_url_configured": settings.database_url.split("://")[0],
        "gpu": _gpu(),
        "memory": _memory(),
        "agents_service": "ok",
        "hardware_notes": settings.hardware_notes,
        "network_egress": "none – no endpoint calls external services",
    }


# ---------------------------------------------------------------- vendors
def _catalog() -> dict[str, Any]:
    return json.loads((settings.sample_data_dir / "vendors" / "catalog.json").read_text(encoding="utf-8"))


def _quals() -> dict[str, Any]:
    p = settings.sample_data_dir / "vendors" / "qualifications.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _quotes() -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((settings.sample_data_dir / "quotations").glob("quo_*.json"))]


@router.get("/vendors")
def list_vendors(
    q: Optional[str] = None,
    category: Optional[str] = None,
    role: Optional[str] = None,
    location: Optional[str] = None,
) -> dict[str, Any]:
    cat = _catalog()
    quals = _quals()
    quotes = _quotes()
    out = []
    for v in cat["vendors"]:
        hay = " ".join([v["company_name"], " ".join(v.get("categories", [])), v.get("location") or ""]).lower()
        if q and q.lower() not in hay:
            continue
        if category and not any(category.lower() in c.lower() for c in v.get("categories", [])):
            continue
        if role and v.get("role") != role:
            continue
        if location and location.lower() not in (v.get("location") or "").lower():
            continue
        out.append({
            **v,
            "products": [p for p in cat.get("products", []) if p["vendor_id"] == v["vendor_id"]],
            "documents": quals.get(v["vendor_id"], []),
            "quotations": [x for x in quotes if x["vendor_id"] == v["vendor_id"]],
            "source": {"file": "data/sample/vendors/catalog.json", "record_id": v["vendor_id"],
                       "dataset": cat.get("dataset"), "synthetic": True},
        })
    return {"dataset": cat.get("dataset"), "built_how": cat.get("built_how"), "vendors": out,
            "limitations": ["Local vendor database (synthetic demo dataset). Not a live internet search."]}


@router.get("/vendors/{vendor_id}")
def get_vendor(vendor_id: str) -> dict[str, Any]:
    for v in list_vendors()["vendors"]:
        if v["vendor_id"] == vendor_id:
            return v
    raise HTTPException(404, f"Vendor {vendor_id} not found in local database")


@router.get("/products")
def list_products(q: Optional[str] = None) -> dict[str, Any]:
    prods = _catalog().get("products", [])
    if q:
        prods = [p for p in prods if q.lower() in json.dumps(p).lower()]
    return {"products": prods}


# ---------------------------------------------------------------- documents & evidence
def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name)[:120] or "upload"


@router.post("/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    extract_requirement: bool = Query(default=True),
) -> dict[str, Any]:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_UPLOADS:
        raise HTTPException(415, f"Unsupported file type {suffix or '(none)'}; allowed: {sorted(ALLOWED_UPLOADS)}")
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File exceeds 25 MB limit")
    doc_id = new_id("DOC")
    dest = settings.upload_dir / f"{doc_id}_{_safe_name(file.filename or 'upload')}"
    dest.write_bytes(data)
    t0 = time.perf_counter()
    record: dict[str, Any] = {
        "document_id": doc_id, "file_name": file.filename, "stored_as": dest.name,
        "file_type": suffix.lstrip("."), "size_bytes": len(data), "uploaded_at": utc_now().isoformat(),
    }
    try:
        parsed = DocumentParser().parse(dest)
        record.update(status="parsed", pages=len(parsed.pages), tables=len(parsed.tables),
                      preview=parsed.full_text[:1200], parse_warnings=parsed.metadata.get("warning"))
        if extract_requirement:
            req = extract_requirement_from_file(str(dest))
            record["extracted_requirement"] = req.model_dump(mode="json")
            record["extraction_note"] = (
                "Rule-based extraction. Fields not found are left empty – review and correct before running agents."
            )
    except Exception as exc:
        record.update(status="failed", error=f"{type(exc).__name__}: {exc}"[:500])
    record["processing_ms"] = int((time.perf_counter() - t0) * 1000)
    append_jsonl("documents.jsonl", {k: v for k, v in record.items() if k not in {"preview", "extracted_requirement"}})
    return record


@router.get("/documents")
def list_documents() -> dict[str, Any]:
    uploaded = read_jsonl("documents.jsonl")
    sample = []
    for p in sorted(settings.sample_data_dir.rglob("*.txt")):
        sample.append({"file_name": p.name, "path": str(p.relative_to(ROOT_DIR)),
                       "folder": p.parent.name, "size_bytes": p.stat().st_size, "synthetic": True})
    return {"uploaded": uploaded, "sample": sample}


@router.get("/evidence")
def get_evidence(file_name: str, page: Optional[int] = None) -> dict[str, Any]:
    path = resolve_evidence_file(file_name)
    if path is None:
        raise HTTPException(404, f"Source document '{file_name}' not found in local data store")
    pages = read_pages(path)
    if page is not None and not (1 <= page <= len(pages)):
        raise HTTPException(416, f"Page {page} out of range (document has {len(pages)} pages)")
    return {"file_name": file_name, "resolved_path": str(path.relative_to(ROOT_DIR)),
            "page_count": len(pages), "page": page,
            "pages": [{"page": i + 1, "text": t} for i, t in enumerate(pages)]}


# ---------------------------------------------------------------- approvals (human-in-the-loop audit log)
class ApprovalDecision(BaseModel):
    subject_type: Literal["vendor_selection", "rfq_distribution", "purchase_order", "technical_assessment",
                          "requirement", "other"]
    subject_id: str
    decision: Literal["approved", "rejected", "clarification_requested", "rerun_requested", "alternate_selected"]
    decided_by: str
    role: str
    comment: Optional[str] = None
    agent_run_ids: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)


@router.post("/approvals")
def record_approval(d: ApprovalDecision) -> dict[str, Any]:
    row = {"approval_id": new_id("APR"), "recorded_at": utc_now().isoformat(), **d.model_dump()}
    append_jsonl("approvals.jsonl", row)
    return row


@router.get("/approvals")
def list_approvals() -> list[dict[str, Any]]:
    return read_jsonl("approvals.jsonl")
