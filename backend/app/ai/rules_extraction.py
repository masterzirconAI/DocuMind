"""Metadata detection without AI: read « Label : value » pairs in the OCR text.

Used when the organisation has no AI provider (or as a first pass): for each field of the document type
we look for its display name, technical name or extraction hint followed by a separator, take the value
on the same line, then validate it with the field rules (type, list, pattern). Values found this way are
marked ``source = rules`` with a moderate confidence and always go through human validation.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import Document, DocumentMetadataValue, MetadataDataType, StepStatus
from app.services import metadata_service

PROTECTED = {"manual", "object", "default", "ai"}
CONFIDENCE = 0.6
SKIP = {MetadataDataType.reference, MetadataDataType.calculated, MetadataDataType.boolean,
        MetadataDataType.multi_select, MetadataDataType.long_text}
DATE_RE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b|\b(\d{4})-(\d{2})-(\d{2})\b")
AMOUNT_RE = re.compile(r"-?\d{1,3}(?:[ \u00a0.]\d{3})*(?:[,.]\d{1,2})?|-?\d+(?:[,.]\d{1,2})?")


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def _labels(field: Any) -> list[str]:
    labels = [field.display_name, field.technical_name.replace("_", " ")]
    hint = (field.extraction_prompt or "").strip()
    if hint and len(hint) <= 40:
        labels.append(hint)
    return [_fold(lbl) for lbl in labels if lbl]


def _normalise(field: Any, raw: str) -> str | None:
    raw = raw.strip().strip(".;")
    if not raw:
        return None
    if field.data_type == MetadataDataType.date:
        m = DATE_RE.search(raw)
        if not m:
            return None
        if m.group(1):
            return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        return f"{m.group(4)}-{m.group(5)}-{m.group(6)}"
    if field.data_type in (MetadataDataType.decimal, MetadataDataType.integer, MetadataDataType.currency):
        m = AMOUNT_RE.search(raw.replace("€", " ").replace("EUR", " "))
        if not m:
            return None
        num = m.group(0).replace("\u00a0", " ").replace(" ", "")
        if "," in num:
            num = num.replace(".", "").replace(",", ".")
        return num
    return raw[:500]


def extract(db: Session, doc: Document, pages: list[tuple[int, str]]) -> dict[str, Any]:
    dtype = doc.document_type
    if dtype is None:
        return {"skipped": "no_document_type"}
    existing = {v.definition_id: v for v in db.scalars(
        select(DocumentMetadataValue).where(DocumentMetadataValue.document_id == doc.id))}
    lines = [(n, line) for n, text in pages for line in (text or "").splitlines() if line.strip()]
    found, rejected = [], []
    for field in dtype.fields:
        if field.data_type in SKIP:
            continue
        row = existing.get(field.id)
        if row is not None and (row.validation_status == StepStatus.completed
                                or (row.source in PROTECTED and row.value not in (None, "", []))):
            continue
        labels = _labels(field)
        for page, line in lines:
            folded = _fold(line)
            hit = next((lbl for lbl in labels if lbl and lbl in folded), None)
            if hit is None:
                continue
            after = line[folded.index(hit) + len(hit):]
            after = re.sub(r"^\s*(?:n[°o]\.?|no\.?)?\s*[:=\-–]\s*|^\s+", "", after, flags=re.IGNORECASE)
            value = _normalise(field, after)
            if value is None:
                continue
            try:
                coerced = metadata_service.coerce_value(field, value)
            except ValidationFailed as exc:
                rejected.append({"field": field.technical_name, "reason": exc.message})
                continue
            if row is None:
                row = DocumentMetadataValue(tenant_id=doc.tenant_id, document_id=doc.id, definition_id=field.id)
                db.add(row)
            row.value, row.source, row.confidence = coerced, "rules", CONFIDENCE
            row.source_page, row.source_text = page, line.strip()[:2000]
            row.validation_status, row.validated_by, row.validated_at = StepStatus.pending, None, None
            found.append(field.technical_name)
            break
    db.flush()
    return {"method": "rules", "extracted": found, "rejected": rejected}
