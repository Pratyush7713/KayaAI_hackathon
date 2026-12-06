"""Citation integrity: every source an agent cites must exist, and the cited excerpt
must appear on the cited page. Guards the 'never invent sources' rule."""

from __future__ import annotations

import pytest

from procureai.orchestration.pipeline import ProcurementPipeline
from procureai.tools.evidence_resolver import read_pages, resolve_evidence_file
from procureai.tools.sample_loader import load_demo_bundle


def _collect(o, out):
    if isinstance(o, dict):
        if o.get("source_type") == "document" and o.get("file_name"):
            out.append(o)
        for v in o.values():
            _collect(v, out)
    elif isinstance(o, list):
        for v in o:
            _collect(v, out)
    return out


@pytest.fixture(scope="module")
def document_evidence():
    b = load_demo_bundle()
    res = ProcurementPipeline().run(
        b["requirement"], b["quotations"], b["submittals"],
        historical_lead_times=b["historical_lead_times"],
    )
    ev = _collect(res, [])
    assert ev, "pipeline produced no document evidence"
    return ev


def test_every_cited_document_exists(document_evidence):
    missing = sorted({e["file_name"] for e in document_evidence if resolve_evidence_file(e["file_name"]) is None})
    assert not missing, f"cited documents not found on disk: {missing}"


def test_every_excerpt_is_on_its_cited_page(document_evidence):
    bad = []
    for e in document_evidence:
        if not e.get("excerpt"):
            continue
        path = resolve_evidence_file(e["file_name"])
        pages = read_pages(path)
        if e.get("page"):
            if e["page"] > len(pages) or e["excerpt"] not in pages[e["page"] - 1]:
                bad.append((e["file_name"], e["page"], e["excerpt"]))
        elif not any(e["excerpt"] in p for p in pages):
            bad.append((e["file_name"], None, e["excerpt"]))
    assert not bad, f"excerpts not found where cited: {bad}"
