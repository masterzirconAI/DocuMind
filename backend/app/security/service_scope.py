"""Reusable service visibility predicates.

A service sees tenant-global resources, its own resources, and explicitly shared
reference resources. Resources owned by other services remain invisible.
"""
from __future__ import annotations

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.models import ServiceResourceShare

_KIND = {
    "document_types": "document_type",
    "object_types": "object_type",
    "business_objects": "business_object",
}


def visible_in_service(db: Session, model):
    service_id = db.info.get("service_id")
    if service_id is None:
        return model.service_id.is_(None)
    kind = _KIND.get(getattr(model, "__tablename__", ""))
    shared = False
    if kind:
        shared = exists(select(1).where(
            ServiceResourceShare.tenant_id == model.tenant_id,
            ServiceResourceShare.service_id == service_id,
            ServiceResourceShare.resource_kind == kind,
            ServiceResourceShare.resource_id == model.id,
        ))
    return or_(model.service_id.is_(None), model.service_id == service_id, shared)


def bind(db: Session, service_id) -> None:  # type: ignore[no-untyped-def]
    """Restore an explicit service context in a session opened without a user request (token flows, workers)."""
    db.info["service_id"] = service_id


def documents_in_scope(service_id):  # type: ignore[no-untyped-def]
    """Documents visible from ``service_id``: tenant-global ones plus that service's own (None = global only)."""
    from app.models import Document

    return Document.service_id.is_(None) if service_id is None else or_(
        Document.service_id.is_(None), Document.service_id == service_id)
