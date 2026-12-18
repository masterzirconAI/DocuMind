"""Auto-generated document titles and binders (classeurs) from metadata.

Templates use ``{technical_name}`` placeholders plus ``{type}``, ``{year}``, ``{month}``, ``{date}``,
``{file_name}``. Reference fields render their label (object or document). A title is generated only
while the user has not renamed the document (``title_auto``); a binder needs its key field to be filled.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, DocumentMetadataValue, MetadataDataType, MetadataDefinition

PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")


def _values(db: Session, doc: Document) -> dict[str, Any]:
    rows = db.execute(select(MetadataDefinition, DocumentMetadataValue.value)
                      .join(DocumentMetadataValue, DocumentMetadataValue.definition_id == MetadataDefinition.id)
                      .where(DocumentMetadataValue.document_id == doc.id)).all()
    out: dict[str, Any] = {}
    refs = [str(v) for d, v in rows if d.data_type == MetadataDataType.reference and v]
    labels: dict[str, str] = {}
    if refs:
        from app.services.document_service import document_lookup_labels
        from app.services.object_service import reference_labels

        labels = {**reference_labels(db, doc.tenant_id, refs), **document_lookup_labels(db, doc.tenant_id, refs)}
    for d, v in rows:
        if v in (None, "", []):
            continue
        out[d.technical_name] = labels.get(str(v), v) if d.data_type == MetadataDataType.reference else v
    created = (doc.created_at.date() if doc.created_at else date.today())
    out.update({"type": doc.document_type.name if doc.document_type else "", "year": str(created.year),
                "month": f"{created.month:02d}", "date": created.isoformat(),
                "file_name": doc.original_file_name.rsplit(".", 1)[0]})
    return out


def render(template: str, values: dict[str, Any]) -> str | None:
    """Fill the template; None if a placeholder has no value (never produce half-empty names)."""
    missing = [n for n in PLACEHOLDER.findall(template) if values.get(n) in (None, "")]
    if missing:
        return None
    text = PLACEHOLDER.sub(lambda m: str(values[m.group(1)]), template)
    return re.sub(r"\s+", " ", text).strip()[:500] or None


def apply(db: Session, doc: Document) -> dict[str, str | None]:
    dtype = doc.document_type
    if dtype is None or not (dtype.title_template or dtype.binder_rule):
        return {}
    values = _values(db, doc)
    changed: dict[str, str | None] = {}
    if dtype.title_template and doc.title_auto:
        title = render(dtype.title_template, values)
        if title and title != doc.title:
            doc.title = title
            changed["title"] = title
    rule = dtype.binder_rule or {}
    if rule.get("key_field") and values.get(rule["key_field"]) not in (None, ""):
        binder = render(rule.get("name_template") or "{" + rule["key_field"] + "}", values)
        if binder != doc.binder:
            doc.binder = binder
            changed["binder"] = binder
    if changed:
        db.flush()
    return changed
