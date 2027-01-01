"""Document type recommendation after an upload, and creating a new type from the document itself."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Document
from app.repositories.base import get_owned
from app.security.context import Principal, require
from app.services import document_service, type_suggestion_service

router = APIRouter(prefix="/documents", tags=["Documents"])


class NewTypeIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


@router.get("/{document_id}/type-suggestions")
def type_suggestions(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    items = type_suggestion_service.suggest(db, doc)
    return {"suggestions": items, "best": items[0] if items and items[0]["confidence"] >= 40 else None,
            "has_text": bool((doc.content_text or "").strip()), "can_create": True}


@router.post("/{document_id}/new-type", status_code=201)
def create_type_from_document(document_id: uuid.UUID, body: NewTypeIn, p: Principal = Depends(require("document:update")),
                              db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """The person names a new type for this document (none of the existing ones fits): it is created — audited, to be
    completed later by an administrator (fields, workflow) — and given to the document."""
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    ty = type_suggestion_service.create_from_document(db, doc, name=body.name, description=body.description, user_id=p.user.id)
    document_service.update_document(db, p.tenant_id, doc.id, title=None, folder_id=None, move_to_root=False,
                                     document_type_id=ty.id, clear_document_type=False, tags=None)
    p.audit(db, "document_type.created_from_upload", resource_type="document_type", resource_id=ty.id,
            details={"code": ty.code, "name": ty.name, "document_id": str(doc.id)})
    db.commit()
    return {"id": str(ty.id), "code": ty.code, "name": ty.name, "color": ty.color}
