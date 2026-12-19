"""Tenant-aware data access helpers.

Every lookup filters on ``tenant_id`` explicitly (defence in depth on top of
RLS). Fetching an object of another tenant behaves exactly like a missing
object (404), so ids cannot be probed across tenants.
"""

from __future__ import annotations

import uuid
from typing import TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound

M = TypeVar("M")


def get_owned(db: Session, model: type[M], tenant_id: uuid.UUID, obj_id: uuid.UUID, *,
              include_deleted: bool = False, label: str | None = None) -> M:
    stmt = select(model).where(model.id == obj_id, model.tenant_id == tenant_id)  # type: ignore[attr-defined]
    if hasattr(model, "deleted_at") and not include_deleted:
        stmt = stmt.where(model.deleted_at.is_(None))  # type: ignore[attr-defined]
    if getattr(model, "__tablename__", None) in {"documents", "folders", "document_types", "object_types", "business_objects", "workflow_definitions", "event_rules"}:
        if model.__tablename__ in {"document_types", "object_types", "business_objects"}:
            from app.security.service_scope import visible_in_service

            stmt = stmt.where(visible_in_service(db, model))
        else:
            service_id = db.info.get("service_id")
            if service_id is None:
                stmt = stmt.where(model.service_id.is_(None))  # type: ignore[attr-defined]
            else:
                from sqlalchemy import or_
                stmt = stmt.where(or_(model.service_id.is_(None), model.service_id == service_id))  # type: ignore[attr-defined]
    if getattr(model, "__tablename__", None) in {"workflow_instances", "workflow_tasks"}:
        from sqlalchemy import or_

        from app.models import Document, WorkflowInstance

        service_id = db.info.get("service_id")
        doc_scope = (Document.service_id.is_(None) if service_id is None else
                     or_(Document.service_id.is_(None), Document.service_id == service_id))
        from app.security.doc_access import condition

        visible_doc_ids = select(Document.id).where(Document.tenant_id == tenant_id, doc_scope, condition(db))
        if model.__tablename__ == "workflow_instances":
            stmt = stmt.where(model.document_id.in_(visible_doc_ids))  # type: ignore[attr-defined]
        else:
            visible_instances = select(WorkflowInstance.id).where(
                WorkflowInstance.tenant_id == tenant_id,
                WorkflowInstance.document_id.in_(visible_doc_ids),
            )
            stmt = stmt.where(model.instance_id.in_(visible_instances))  # type: ignore[attr-defined]
    if getattr(model, "__tablename__", None) == "documents":
        from app.security.doc_access import condition

        stmt = stmt.where(condition(db))  # access matrix by document type
    obj = db.scalar(stmt)
    if obj is None:
        raise NotFound(f"{label or model.__name__} not found")
    return obj


def paginate(db: Session, stmt: Select, page: int, page_size: int) -> tuple[list, int]:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    items = db.scalars(stmt.limit(page_size).offset((page - 1) * page_size)).unique().all()
    return list(items), int(total)
