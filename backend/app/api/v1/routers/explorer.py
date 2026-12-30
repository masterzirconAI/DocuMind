"""Document explorer helpers: key metadata for list rows, folder statistics and a document's « dossier »
(parent, attached documents, relations, same binder). Access rules apply everywhere (``doc_access.condition``)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Document, DocumentMetadataValue, MetadataDefinition
from app.models.ged import MetadataDataType
from app.repositories.base import get_owned
from app.schemas.ged import DocumentOut
from app.security.context import Principal, require
from app.services import document_service

router = APIRouter(prefix="/explorer", tags=["Explorer"])
READ = require("document:read")
SKIP_TYPES = {MetadataDataType.reference, MetadataDataType.multi_select}


class IdsIn(BaseModel):
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)


def _fmt(v: Any, data_type: MetadataDataType) -> str | None:
    if v is None or v == "":
        return None
    if data_type == MetadataDataType.boolean:
        return "Oui" if v else "Non"
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v)[:120]


@router.post("/key-metadata")
def key_metadata(body: IdsIn, p: Principal = Depends(READ), db: Session = Depends(get_db, scope="function")) -> dict[str, list[dict[str, Any]]]:
    """Up to three filled, non-sensitive metadata per document (in the type's field order) for list rows."""
    from app.security.doc_access import condition

    if not body.ids:
        return {}
    visible = set(db.scalars(select(Document.id).where(Document.tenant_id == p.tenant_id, Document.id.in_(body.ids), condition(db))))
    rows = db.execute(select(DocumentMetadataValue.document_id, DocumentMetadataValue.value, MetadataDefinition.display_name,
                             MetadataDefinition.technical_name, MetadataDefinition.data_type)
                      .join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
                      .where(DocumentMetadataValue.tenant_id == p.tenant_id, DocumentMetadataValue.document_id.in_(visible),
                             MetadataDefinition.visible.is_(True), MetadataDefinition.sensitive.is_(False))
                      .order_by(MetadataDefinition.position, MetadataDefinition.display_name))
    out: dict[str, list[dict[str, Any]]] = {}
    for doc_id, value, label, name, data_type in rows:
        if data_type in SKIP_TYPES:
            continue
        text = _fmt(value, data_type)
        items = out.setdefault(str(doc_id), [])
        if text is not None and len(items) < 3:
            items.append({"label": label, "name": name, "value": text, "type": data_type.value})
    return out


@router.get("/stats")
def folder_stats(folder_id: uuid.UUID | None = None, p: Principal = Depends(READ),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Counts by status and total size for a folder (with its sub-folders) or the whole space."""
    from app.security.doc_access import condition
    from app.services.folder_service import _descendant_ids

    stmt = document_service.build_search(
        p.tenant_id, q=None, folder_id=folder_id, recursive_folder_ids=_descendant_ids(db, p.tenant_id, folder_id) if folder_id else None,
        document_type_id=None, status=None, tag=None, owner_id=None, created_from=None, created_to=None, trashed=False,
        sort="created_at", order="desc", access=condition(db), service_id=db.info.get("service_id"))
    sub = stmt.order_by(None).subquery()
    by_status = {str(s.value if hasattr(s, "value") else s): (int(c), int(size or 0))
                 for s, c, size in db.execute(select(sub.c.status, func.count(), func.sum(sub.c.file_size)).group_by(sub.c.status))}
    total = sum(c for c, _ in by_status.values())
    return {"total": total, "size": sum(s for _, s in by_status.values()),
            "by_status": {k: c for k, (c, _) in by_status.items()},
            "published_pct": round(100 * by_status.get("published", (0, 0))[0] / total) if total else 0}


@router.get("/documents/{document_id}/dossier")
def dossier(document_id: uuid.UUID, p: Principal = Depends(READ), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Everything attached to a document: its parent, the documents split or attached from it, its relations and the
    other documents of the same binder (classeur)."""
    from app.security.doc_access import condition

    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    acc = condition(db)
    live = (Document.tenant_id == p.tenant_id, Document.deleted_at.is_(None), acc)
    out = lambda d: DocumentOut.model_validate(d).model_dump(mode="json")  # noqa: E731
    parent = db.scalar(select(Document).where(Document.id == doc.parent_document_id, *live)) if doc.parent_document_id else None
    children = db.scalars(select(Document).where(Document.parent_document_id == doc.id, *live).order_by(Document.created_at).limit(50)).all()
    relations = [{"relation_type": r.relation_type, "direction": d, "document": out(o)}
                 for r, d, o in document_service.list_relations(db, p.tenant_id, doc.id)
                 if db.scalar(select(Document.id).where(Document.id == o.id, *live))]
    binder = None
    if doc.binder:
        same = db.scalars(select(Document).where(Document.binder == doc.binder, Document.id != doc.id, *live)
                          .order_by(Document.created_at.desc()).limit(50)).all()
        binder = {"name": doc.binder, "documents": [out(d) for d in same]}
    return {"parent": out(parent) if parent else None, "children": [out(c) for c in children], "relations": relations,
            "binder": binder, "count": (1 if parent else 0) + len(children) + len(relations) + (len(binder["documents"]) if binder else 0)}
