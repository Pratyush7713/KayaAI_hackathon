"""Document parsing with page-level evidence preservation."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from procureai.schemas.common import EvidenceReference, SourceType, new_id


@dataclass
class PageContent:
    page: int
    text: str


@dataclass
class ParsedDocument:
    document_id: str
    file_name: str
    file_path: str
    file_hash: str
    pages: list[PageContent] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def full_text(self) -> str:
        return "\n\n".join(f"[Page {p.page}]\n{p.text}" for p in self.pages if p.text.strip())

    def evidence(
        self,
        page: Optional[int] = None,
        excerpt: Optional[str] = None,
        section: Optional[str] = None,
        table_or_row: Optional[str] = None,
    ) -> EvidenceReference:
        return EvidenceReference(
            source_type=SourceType.DOCUMENT,
            document_id=self.document_id,
            file_name=self.file_name,
            page=page,
            section=section,
            table_or_row=table_or_row,
            excerpt=(excerpt[:500] if excerpt else None),
        )


class DocumentParser:
    def parse(self, path: str | Path) -> ParsedDocument:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(path)
        raw = path.read_bytes()
        file_hash = hashlib.sha256(raw).hexdigest()
        doc_id = new_id("DOC")
        suffix = path.suffix.lower()

        if suffix == ".pdf":
            return self._parse_pdf(path, doc_id, file_hash)
        if suffix in {".xlsx", ".xls"}:
            return self._parse_excel(path, doc_id, file_hash)
        if suffix in {".docx"}:
            return self._parse_docx(path, doc_id, file_hash)
        if suffix in {".txt", ".md", ".csv", ".json"}:
            text = path.read_text(encoding="utf-8", errors="replace")
            # Form-feed (\f) is the conventional plain-text page break; keep page numbers citable.
            chunks = text.split("\f") if suffix == ".txt" else [text]
            return ParsedDocument(
                document_id=doc_id,
                file_name=path.name,
                file_path=str(path),
                file_hash=file_hash,
                pages=[PageContent(page=i, text=t) for i, t in enumerate(chunks, start=1)],
            )
        # Fallback: treat as text
        text = path.read_text(encoding="utf-8", errors="replace")
        return ParsedDocument(
            document_id=doc_id,
            file_name=path.name,
            file_path=str(path),
            file_hash=file_hash,
            pages=[PageContent(page=1, text=text)],
            metadata={"warning": f"Unhandled extension {suffix}; treated as text"},
        )

    def _parse_pdf(self, path: Path, doc_id: str, file_hash: str) -> ParsedDocument:
        pages: list[PageContent] = []
        tables: list[dict[str, Any]] = []
        try:
            import fitz  # PyMuPDF

            with fitz.open(path) as pdf:
                for i, page in enumerate(pdf, start=1):
                    pages.append(PageContent(page=i, text=page.get_text("text")))
        except Exception as exc:
            pages = [PageContent(page=1, text=f"[PDF parse error: {exc}]")]

        try:
            import pdfplumber

            with pdfplumber.open(path) as pdf:
                for i, page in enumerate(pdf.pages, start=1):
                    for t_idx, table in enumerate(page.extract_tables() or []):
                        tables.append({"page": i, "table_index": t_idx, "rows": table})
        except Exception:
            pass

        return ParsedDocument(
            document_id=doc_id,
            file_name=path.name,
            file_path=str(path),
            file_hash=file_hash,
            pages=pages,
            tables=tables,
        )

    def _parse_excel(self, path: Path, doc_id: str, file_hash: str) -> ParsedDocument:
        from openpyxl import load_workbook

        wb = load_workbook(path, data_only=True)
        pages: list[PageContent] = []
        tables: list[dict[str, Any]] = []
        for sheet_idx, sheet in enumerate(wb.worksheets, start=1):
            rows = []
            lines = [f"Sheet: {sheet.title}"]
            for row in sheet.iter_rows(values_only=True):
                values = ["" if c is None else str(c) for c in row]
                if any(v.strip() for v in values):
                    rows.append(values)
                    lines.append(" | ".join(values))
            pages.append(PageContent(page=sheet_idx, text="\n".join(lines)))
            tables.append({"page": sheet_idx, "sheet": sheet.title, "rows": rows})
        return ParsedDocument(
            document_id=doc_id,
            file_name=path.name,
            file_path=str(path),
            file_hash=file_hash,
            pages=pages,
            tables=tables,
        )

    def _parse_docx(self, path: Path, doc_id: str, file_hash: str) -> ParsedDocument:
        from docx import Document

        doc = Document(path)
        paras = [p.text for p in doc.paragraphs if p.text.strip()]
        text = "\n".join(paras)
        return ParsedDocument(
            document_id=doc_id,
            file_name=path.name,
            file_path=str(path),
            file_hash=file_hash,
            pages=[PageContent(page=1, text=text)],
        )


def find_param_in_text(text: str, patterns: list[str]) -> Optional[tuple[str, str]]:
    """Return (matched_raw, value_group) for first pattern hit."""
    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if m:
            return m.group(0), (m.group(1) if m.lastindex else m.group(0))
    return None
