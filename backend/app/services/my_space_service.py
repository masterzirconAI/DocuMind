"""« Mon espace » — the documents a person can see, organised the way they look for them:
department (service) → document type → year → month. The period is the document's own date when its type has
one (pay period, invoice date…), else the date it was deposited. Access rules apply (``doc_access.condition``)."""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, DocumentMetadataValue, MetadataDefinition, TenantService, TenantServiceMember
from app.models.ged import MetadataDataType

LIMIT = 5000
# preferred date fields, best first (technical names of the starter types and common custom ones)
PERIOD_FIELDS = ("periode", "period", "periode_paie", "mois", "mois_paie", "date_paie", "date_document", "date_facture",
                 "date_emission", "date_signature", "date")
NONE = "none"


def _parse(v: Any) -> date | None:
    if isinstance(v, str) and len(v) >= 7:
        for fmt, n in (("%Y-%m-%d", 10), ("%Y-%m", 7), ("%d/%m/%Y", 10)):
            try:
                return datetime.strptime(v[:n], fmt).date()
            except ValueError:
                continue
    return None


def departments(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.execute(select(TenantService).join(TenantServiceMember, TenantServiceMember.service_id == TenantService.id)
                      .where(TenantServiceMember.tenant_id == tenant_id, TenantServiceMember.user_id == user_id,
                             TenantService.is_active).order_by(TenantService.name)).scalars().all()
    return [{"id": str(s.id), "code": s.code, "name": s.name, "description": s.description} for s in rows]


def _documents(db: Session, tenant_id: uuid.UUID) -> list[tuple[Document, date]]:
    from app.security.doc_access import condition

    docs = db.scalars(select(Document).where(Document.tenant_id == tenant_id, Document.deleted_at.is_(None),
                                             Document.parent_document_id.is_(None), condition(db))
                      .order_by(Document.created_at.desc()).limit(LIMIT)).all()
    if not docs:
        return []
    ranked: dict[uuid.UUID, tuple[int, date]] = {}
    rows = db.execute(select(DocumentMetadataValue.document_id, DocumentMetadataValue.value, MetadataDefinition.technical_name)
                      .join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
                      .where(DocumentMetadataValue.tenant_id == tenant_id, MetadataDefinition.data_type == MetadataDataType.date,
                             DocumentMetadataValue.document_id.in_([d.id for d in docs])))
    for doc_id, value, name in rows:
        when = _parse(value)
        if when is None:
            continue
        rank = PERIOD_FIELDS.index(name) if name in PERIOD_FIELDS else len(PERIOD_FIELDS)
        if doc_id not in ranked or rank < ranked[doc_id][0]:
            ranked[doc_id] = (rank, when)
    return [(d, ranked[d.id][1] if d.id in ranked else d.created_at.date()) for d in docs]


def overview(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, Any]:
    deps = departments(db, tenant_id, user_id)
    names = {s.id: s.name for s in db.scalars(select(TenantService).where(TenantService.tenant_id == tenant_id))}
    tree: dict[str, dict[str, Any]] = {}
    for doc, when in _documents(db, tenant_id):
        skey = str(doc.service_id) if doc.service_id else NONE
        dep = tree.setdefault(skey, {"id": skey, "name": names.get(doc.service_id, "Documents généraux") if doc.service_id else "Documents généraux",
                                     "mine": skey in {d["id"] for d in deps}, "count": 0, "types": {}})
        dep["count"] += 1
        tkey = str(doc.document_type_id) if doc.document_type_id else NONE
        ty = dep["types"].setdefault(tkey, {"id": tkey, "name": doc.document_type.name if doc.document_type else "Non classés",
                                            "color": doc.document_type.color if doc.document_type else None,
                                            "icon": doc.document_type.icon if doc.document_type else None,
                                            "count": 0, "years": defaultdict(lambda: defaultdict(int)), "last": None})
        ty["count"] += 1
        ty["years"][when.year][when.month] += 1
        ty["last"] = max(ty["last"] or when, when)
    out = []
    for dep in sorted(tree.values(), key=lambda d: (not d["mine"], d["id"] == NONE, d["name"].lower())):
        types = []
        for ty in sorted(dep["types"].values(), key=lambda t: (t["id"] == NONE, t["name"].lower())):
            years = [{"year": y, "count": sum(m.values()),
                      "months": [{"month": mo, "count": c} for mo, c in sorted(m.items(), reverse=True)]}
                     for y, m in sorted(ty["years"].items(), reverse=True)]
            types.append({**{k: ty[k] for k in ("id", "name", "color", "icon", "count")},
                          "last": ty["last"].isoformat() if ty["last"] else None, "years": years})
        out.append({**{k: dep[k] for k in ("id", "name", "mine", "count")}, "types": types})
    return {"departments": deps, "tree": out, "truncated": len(out) and sum(d["count"] for d in out) >= LIMIT}


def documents(db: Session, tenant_id: uuid.UUID, *, service: str, doc_type: str, year: int | None,
              month: int | None) -> list[dict[str, Any]]:
    out = []
    for doc, when in _documents(db, tenant_id):
        if (str(doc.service_id) if doc.service_id else NONE) != service:
            continue
        if (str(doc.document_type_id) if doc.document_type_id else NONE) != doc_type:
            continue
        if (year and when.year != year) or (month and when.month != month):
            continue
        out.append({"id": str(doc.id), "title": doc.title, "original_file_name": doc.original_file_name,
                    "mime_type": doc.mime_type, "file_size": doc.file_size, "page_count": doc.page_count,
                    "status": doc.status.value if hasattr(doc.status, "value") else doc.status,
                    "period": when.isoformat(), "created_at": doc.created_at,
                    "document_type": {"name": doc.document_type.name, "color": doc.document_type.color} if doc.document_type else None})
    out.sort(key=lambda d: d["period"], reverse=True)
    return out
