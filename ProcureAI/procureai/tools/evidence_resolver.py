"""Resolve an EvidenceReference.file_name to a real file and page text.

Evidence file names appear in several forms ("nexus_datasheet.txt",
"data/sample/datasheets/nexus_datasheet.txt", "sample/qual/nexus_iec.txt").
This resolver maps them to files inside the allowed data roots only (no path traversal)
so the UI evidence viewer and the citation-integrity tests read the same bytes.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Optional

from procureai.config import ROOT_DIR, get_settings


def _roots() -> list[Path]:
    s = get_settings()
    return [p.resolve() for p in (s.sample_data_dir, s.upload_dir, s.processed_dir)]


def _inside(path: Path, roots: list[Path]) -> bool:
    rp = path.resolve()
    return any(rp == r or r in rp.parents for r in roots)


@lru_cache(maxsize=1)
def _index() -> dict[str, list[Path]]:
    idx: dict[str, list[Path]] = {}
    for root in _roots():
        if root.exists():
            for p in root.rglob("*"):
                if p.is_file():
                    idx.setdefault(p.name, []).append(p)
    return idx


def resolve_evidence_file(file_name: Optional[str]) -> Optional[Path]:
    if not file_name:
        return None
    roots = _roots()
    candidate = Path(file_name)
    for base in (ROOT_DIR, ROOT_DIR / "data", *roots):
        p = (base / candidate)
        if p.is_file() and _inside(p, roots):
            return p.resolve()
    _index.cache_clear()  # uploads may have arrived since last call
    matches = _index().get(candidate.name, [])
    # prefer the match whose path ends with the given relative path
    for m in matches:
        if str(m).endswith(str(candidate)):
            return m
    return matches[0] if matches else None


def read_pages(path: Path) -> list[str]:
    from procureai.document_processing.parser import DocumentParser

    return [p.text for p in DocumentParser().parse(path).pages]
