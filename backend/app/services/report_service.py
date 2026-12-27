"""Reporting engine: aggregates documents (or workflow instances) along one or two dimensions.

A report is always computed *as the person viewing it*: the document-type access matrix and every filter apply to
the viewer, so sharing a report never shares documents its audience is not allowed to see.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Numeric, String, and_, case, cast, distinct, func, literal, select
from sqlalchemy.orm import Session, aliased

from app.core.errors import ValidationFailed
from app.models import (
    Document,
    DocumentMetadataValue,
    DocumentTag,
    DocumentType,
    Folder,
    MetadataDefinition,
    User,
    WorkflowInstance,
)
from app.schemas.views import DocumentFilters
from app.security import doc_access
from app.services import document_service

DOC_DIMENSIONS = {"document_type": "Type de document", "status": "Statut", "month": "Mois", "week": "Semaine",
                  "year": "Année", "folder": "Dossier", "owner": "Propriétaire", "binder": "Classeur", "tag": "Étiquette"}
WF_DIMENSIONS = {"definition": "Workflow", "status": "Statut du circuit", "state": "État / étape", "month": "Mois",
                 "document_type": "Type de document", "starter": "Lancé par"}
STATUS_LABELS = {"uploaded": "Importé", "processing": "En traitement", "pending_validation": "À valider",
                 "published": "Publié", "rejected": "Rejeté", "archived": "Archivé", "running": "En cours",
                 "approved": "Approuvé", "cancelled": "Annulé", "completed": "Terminé"}


class ReportDefinition(BaseModel):
    source: Literal["documents", "workflows"] = "documents"
    filters: DocumentFilters = Field(default_factory=DocumentFilters)
    group_by: str = "document_type"
    split_by: str | None = None
    metric: Literal["count", "size", "sum", "avg", "duration"] = "count"
    metric_field: str | None = Field(default=None, max_length=80, description="Numeric metadata for sum / avg")
    chart: Literal["bar", "line", "pie", "table", "kpi"] = "bar"
    limit: int = Field(default=20, ge=1, le=200)

    @field_validator("group_by", "split_by")
    @classmethod
    def _dim(cls, v: str | None) -> str | None:
        if v is None or v == "":
            return None
        if v.startswith("meta:") and 5 < len(v) <= 85:
            return v
        if v in DOC_DIMENSIONS or v in WF_DIMENSIONS:
            return v
        raise ValueError(f"unknown dimension: {v}")

    def check(self) -> None:
        dims = WF_DIMENSIONS if self.source == "workflows" else DOC_DIMENSIONS
        for d in (self.group_by, self.split_by):
            if d and not (d in dims or (self.source == "documents" and d.startswith("meta:"))):
                raise ValidationFailed(f"Dimension « {d} » non disponible pour cette source")
        if self.metric in ("sum", "avg") and (self.source != "documents" or not self.metric_field):
            raise ValidationFailed("Somme / moyenne : choisissez une métadonnée numérique")
        if self.metric == "duration" and self.source != "workflows":
            raise ValidationFailed("La durée moyenne ne s'applique qu'aux workflows")
        if self.metric == "size" and self.source != "documents":
            raise ValidationFailed("Le volume ne s'applique qu'aux documents")
        if self.split_by and self.split_by == self.group_by:
            raise ValidationFailed("Les deux dimensions doivent être différentes")


def _documents_base(db: Session, tenant_id: uuid.UUID, f: DocumentFilters, user_id: uuid.UUID):  # type: ignore[no-untyped-def]
    from app.services.folder_service import _descendant_ids

    folder_ids = _descendant_ids(db, tenant_id, f.folder_id) if f.folder_id and f.recursive else None
    return document_service.build_search(
        tenant_id, q=f.q, folder_id=f.folder_id, recursive_folder_ids=folder_ids, document_type_id=f.document_type_id,
        status=f.status, tag=f.tag, owner_id=user_id if f.mine else None,
        created_from=datetime.combine(f.created_from, datetime.min.time()) if f.created_from else None,
        created_to=datetime.combine(f.created_to, datetime.max.time()) if f.created_to else None,
        trashed=False, sort="created_at", order="desc", metadata_filters=f.meta or None, object_id=f.object_id,
        access=doc_access.condition(db), attention=f.attention, on_hold=f.on_hold, **_checkout(db, tenant_id, user_id, f),
    ).order_by(None).subquery()


def _checkout(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, f: Any) -> dict:
    from app.services import checkout_service

    v = getattr(f, "checked_out", None)
    if v == "overdue":
        return {"checked_out_before": checkout_service.cutoff(checkout_service.alert_hours(db, tenant_id))}
    if v == "mine":
        return {"checked_out_by": user_id}
    return {"checked_out": True} if v == "any" else {}


def _meta_defs(db: Session, tenant_id: uuid.UUID, technical_name: str) -> list[uuid.UUID]:
    ids = list(db.scalars(select(MetadataDefinition.id).where(MetadataDefinition.tenant_id == tenant_id,
                                                              MetadataDefinition.technical_name == technical_name)))
    if not ids:
        raise ValidationFailed(f"Métadonnée inconnue : {technical_name}")
    return ids


def _doc_dimension(db: Session, tenant_id: uuid.UUID, base, dim: str, stmt):  # type: ignore[no-untyped-def]
    c = base.c
    if dim == "document_type":
        t = aliased(DocumentType)
        return func.coalesce(t.name, "Non classé"), stmt.outerjoin(t, t.id == c.document_type_id)
    if dim == "status":
        return cast(c.status, String), stmt
    if dim in ("month", "week", "year"):
        fmt = {"month": "YYYY-MM", "week": 'IYYY-"S"IW', "year": "YYYY"}[dim]
        return func.to_char(c.created_at, fmt), stmt
    if dim == "folder":
        fo = aliased(Folder)
        return func.coalesce(fo.name, "Racine"), stmt.outerjoin(fo, fo.id == c.folder_id)
    if dim == "owner":
        u = aliased(User)
        return func.coalesce(u.full_name, "—"), stmt.outerjoin(u, u.id == c.owner_id)
    if dim == "binder":
        return func.coalesce(c.binder, "Sans classeur"), stmt
    if dim == "tag":
        tg = aliased(DocumentTag)
        return func.coalesce(tg.tag, "Sans étiquette"), stmt.outerjoin(tg, tg.document_id == c.id)
    if dim.startswith("meta:"):
        mv = aliased(DocumentMetadataValue)
        defs = _meta_defs(db, tenant_id, dim[5:])
        return func.coalesce(mv.value.op("#>>")(literal("{}")), "—"), stmt.outerjoin(
            mv, and_(mv.document_id == c.id, mv.definition_id.in_(defs)))
    raise ValidationFailed(f"Dimension inconnue : {dim}")


def _wf_dimension(base_wf, dim: str, stmt):  # type: ignore[no-untyped-def]
    w = base_wf
    if dim == "definition":
        return w.definition_name, stmt
    if dim == "status":
        return cast(w.status, String), stmt
    if dim == "state":
        return func.coalesce(w.current_state, cast(w.status, String)), stmt
    if dim == "month":
        return func.to_char(w.created_at, "YYYY-MM"), stmt
    if dim == "document_type":
        d, t = aliased(Document), aliased(DocumentType)
        return func.coalesce(t.name, "Non classé"), stmt.join(d, d.id == w.document_id).outerjoin(t, t.id == d.document_type_id)
    if dim == "starter":
        u = aliased(User)
        return func.coalesce(u.full_name, "Automatique"), stmt.outerjoin(u, u.id == w.started_by)
    raise ValidationFailed(f"Dimension inconnue : {dim}")


def _label(dim: str, key: str) -> str:
    if dim in ("status", "state"):
        return STATUS_LABELS.get(key, key)
    return key


def run(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, definition: ReportDefinition) -> dict[str, Any]:
    definition.check()
    dims = [d for d in (definition.group_by, definition.split_by) if d]
    base = _documents_base(db, tenant_id, definition.filters, user_id)

    if definition.source == "documents":
        stmt = select(base.c.id).select_from(base)
        keys = []
        for d in dims:
            expr, stmt = _doc_dimension(db, tenant_id, base, d, stmt)
            keys.append(expr)
        if definition.metric == "count":
            value = func.count(distinct(base.c.id))
        elif definition.metric == "size":
            value = func.coalesce(func.sum(base.c.file_size), 0)
        else:
            mv = aliased(DocumentMetadataValue)
            defs = _meta_defs(db, tenant_id, definition.metric_field or "")
            raw = mv.value.op("#>>")(literal("{}"))
            num = case((raw.op("~")(r"^\s*-?[0-9]+([.,][0-9]+)?\s*$"), cast(func.replace(raw, ",", "."), Numeric)), else_=None)
            stmt = stmt.outerjoin(mv, and_(mv.document_id == base.c.id, mv.definition_id.in_(defs)))
            value = func.coalesce(func.sum(num) if definition.metric == "sum" else func.avg(num), 0)
    else:
        w = aliased(WorkflowInstance)
        stmt = select(w.id).select_from(w).where(w.tenant_id == tenant_id, w.document_id.in_(select(base.c.id)))
        keys = []
        for d in dims:
            expr, stmt = _wf_dimension(w, d, stmt)
            keys.append(expr)
        if definition.metric == "duration":
            value = func.coalesce(func.avg(func.extract("epoch", w.finished_at - w.created_at)) / 86400.0, 0)
        else:
            value = func.count(distinct(w.id))

    q = stmt.with_only_columns(*[k.label(f"k{i}") for i, k in enumerate(keys)], value.label("v"))
    if keys:
        q = q.group_by(*keys)
    rows = db.execute(q).all()

    def num(v: Any) -> float | int:
        f = float(v or 0)
        return int(f) if f.is_integer() else round(f, 2)

    if not dims:
        total = num(rows[0].v) if rows else 0
        return {"definition": definition.model_dump(mode="json"), "rows": [], "series": [], "total": total,
                "computed_at": datetime.utcnow().isoformat() + "Z"}

    chronological = definition.group_by in ("month", "week", "year")
    table: dict[str, dict[str, Any]] = {}
    series: list[str] = []
    for r in rows:
        k0 = str(r.k0 if r.k0 is not None else "—")
        row = table.setdefault(k0, {"key": k0, "label": _label(definition.group_by, k0), "value": 0, "series": {}})
        v = num(r.v)
        if definition.split_by:
            k1 = _label(definition.split_by, str(r.k1 if r.k1 is not None else "—"))
            row["series"][k1] = row["series"].get(k1, 0) + v
            if k1 not in series:
                series.append(k1)
        row["value"] = num(row["value"] + v) if definition.metric != "avg" and definition.metric != "duration" else v
    out = list(table.values())
    out.sort(key=(lambda r: r["key"]) if chronological else (lambda r: (-r["value"], r["label"])))
    if not chronological:
        out = out[: definition.limit]
    total = num(sum(r["value"] for r in out)) if definition.metric in ("count", "size", "sum") else None
    return {"definition": definition.model_dump(mode="json"), "rows": out, "series": sorted(series), "total": total,
            "computed_at": datetime.utcnow().isoformat() + "Z"}


def catalogue(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    numeric = {"integer", "decimal", "currency"}
    fields = db.execute(select(MetadataDefinition.technical_name, MetadataDefinition.display_name, MetadataDefinition.data_type)
                        .where(MetadataDefinition.tenant_id == tenant_id, MetadataDefinition.document_type_id.is_not(None))
                        .order_by(MetadataDefinition.display_name)).all()
    seen: dict[str, dict[str, Any]] = {}
    for tech, name, dt in fields:
        seen.setdefault(tech, {"technical_name": tech, "label": name, "numeric": str(getattr(dt, "value", dt)) in numeric})
    return {"documents": DOC_DIMENSIONS, "workflows": WF_DIMENSIONS, "metadata": list(seen.values())}
