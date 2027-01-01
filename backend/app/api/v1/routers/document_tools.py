"""Actions offered on a selected document: binder (existing or new), who may see its type (role access matrix),
and the comments left by external recipients of a share."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.core.rate_limit import hit
from app.database.session import get_db, session_scope
from app.models import Document, DocumentType, ExternalShare, ExternalShareComment, Role
from app.repositories.base import get_owned
from app.security import doc_access
from app.security.context import Principal, require
from app.services import share_service

router = APIRouter(tags=["Document actions"])


# ------------------------------------------------------------------ binder
class BinderIn(BaseModel):
    name: str | None = Field(default=None, max_length=300)


@router.post("/documents/{document_id}/binder")
def set_binder(document_id: uuid.UUID, body: BinderIn, p: Principal = Depends(require("document:update")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Put the document in a binder (classeur): an existing one or a new name; empty = take it out."""
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    name = (body.name or "").strip() or None
    existed = bool(name and db.scalar(select(Document.id).where(Document.tenant_id == p.tenant_id, Document.binder == name,
                                                                Document.id != doc.id, Document.deleted_at.is_(None)).limit(1)))
    before, doc.binder = doc.binder, name
    p.audit(db, "document.binder_set", resource_type="document", resource_id=doc.id,
            details={"from": before, "to": name, "new_binder": bool(name) and not existed})
    db.commit()
    return {"binder": name, "new": bool(name) and not existed}


# ------------------------------------------------------------------ type access (roles)
def _key(doc: Document) -> str:
    return str(doc.document_type_id) if doc.document_type_id else doc_access.UNCLASSIFIED


def _access_view(db: Session, tenant_id: uuid.UUID, doc: Document) -> dict[str, Any]:
    key = _key(doc)
    tname = db.scalar(select(DocumentType.name).where(DocumentType.id == doc.document_type_id)) if doc.document_type_id else None
    roles = []
    for r in db.scalars(select(Role).where(Role.tenant_id == tenant_id).order_by(Role.name)):
        perms = {rp.permission_code for rp in r.permissions}
        scope = r.document_type_scope
        roles.append({"id": str(r.id), "name": r.name, "code": r.code, "is_system": r.is_system,
                      "reads_documents": "document:read" in perms, "all_types": scope is None,
                      "has_access": "document:read" in perms and (scope is None or key in {str(x) for x in scope}),
                      "locked": r.code == "tenant_admin"})
    return {"document_type": {"id": str(doc.document_type_id), "name": tname} if doc.document_type_id else None, "roles": roles}


class AccessIn(BaseModel):
    role_id: uuid.UUID
    grant: bool


@router.get("/documents/{document_id}/type-access")
def type_access(document_id: uuid.UUID, p: Principal = Depends(require("role:read")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    return _access_view(db, p.tenant_id, doc)


@router.put("/documents/{document_id}/type-access")
def set_type_access(document_id: uuid.UUID, body: AccessIn, p: Principal = Depends(require("role:update")),
                    db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Give or take away a role's access to every document of this document's type (the role's access matrix)."""
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    role = get_owned(db, Role, p.tenant_id, body.role_id, label="Role")
    if role.code == "tenant_admin":
        raise ValidationFailed("Administrators always see every document type", code="role_locked")
    key = _key(doc)
    if role.document_type_scope is None:
        if body.grant:
            return _access_view(db, p.tenant_id, doc)
        every = [str(i) for i in db.scalars(select(DocumentType.id).where(DocumentType.tenant_id == p.tenant_id))]
        scope = [x for x in [*every, doc_access.UNCLASSIFIED] if x != key]
    else:
        scope = [str(x) for x in role.document_type_scope]
        if body.grant and key not in scope:
            scope.append(key)
        if not body.grant:
            scope = [x for x in scope if x != key]
    role.document_type_scope = scope
    p.audit(db, "role.document_type_access_changed", resource_type="role", resource_id=role.id,
            details={"role": role.code, "document_type": key, "grant": body.grant})
    db.commit()
    return _access_view(db, p.tenant_id, doc)


# ------------------------------------------------------------------ external comments
def _comment_out(c: ExternalShareComment) -> dict[str, Any]:
    return {"id": str(c.id), "author_name": c.author_name, "author_email": c.author_email, "body": c.body, "created_at": c.created_at}


@router.get("/documents/{document_id}/external-comments")
def external_comments(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                      db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    rows = db.scalars(select(ExternalShareComment).where(ExternalShareComment.tenant_id == p.tenant_id,
                                                         ExternalShareComment.document_id == doc.id)
                      .order_by(ExternalShareComment.created_at.desc()).limit(200))
    return [_comment_out(c) for c in rows]


def _share(token: str, request: Request, access: str | None) -> ExternalShare:
    ip = request.client.host if request.client else None
    hit(f"share-ip:{ip}", 120, 60)
    with session_scope(bypass_rls=True) as db:
        share = share_service.resolve(db, token)
        db.expunge(share)
    share_service.check_access(share, access)
    return share


def _keywords(db: Session, doc: Document) -> list[str]:
    from app.models import DocumentMetadataValue, MetadataDefinition

    words = [t.tag for t in doc.tags]
    if doc.document_type:
        words.insert(0, doc.document_type.name)
    rows = db.execute(select(MetadataDefinition.display_name, DocumentMetadataValue.value)
                      .join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
                      .where(DocumentMetadataValue.document_id == doc.id, MetadataDefinition.sensitive.is_(False),
                             MetadataDefinition.visible.is_(True)).order_by(MetadataDefinition.position).limit(6))
    words += [f"{label} : {value}" for label, value in rows if value not in (None, "", [])]
    return list(dict.fromkeys(words))[:12]


@router.get("/public/shares/{token}/documents/{document_id}/details")
def public_details(token: str, document_id: uuid.UUID, request: Request, access: str | None = None,
                   x_share_access: str | None = Header(default=None)) -> dict[str, Any]:
    """What the recipient sees next to the document: the sender's message, keywords and the comments on it."""
    share = _share(token, request, x_share_access or access)
    with session_scope(tenant_id=share.tenant_id) as db:
        doc = share_service.get_shared_document(db, share, document_id)
        comments = db.scalars(select(ExternalShareComment).where(ExternalShareComment.share_id == share.id,
                                                                 ExternalShareComment.document_id == doc.id)
                              .order_by(ExternalShareComment.created_at))
        return {"title": doc.title, "message": share.message, "keywords": _keywords(db, doc),
                "comments": [_comment_out(c) for c in comments], "can_comment": True, "allow_download": share.allow_download}


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    author_name: str | None = Field(default=None, max_length=200)


@router.post("/public/shares/{token}/documents/{document_id}/comments", status_code=201)
def public_comment(token: str, document_id: uuid.UUID, body: CommentIn, request: Request, access: str | None = None,
                   x_share_access: str | None = Header(default=None)) -> dict[str, Any]:
    """The only thing an external recipient can do: leave a comment (the sender is notified)."""
    share = _share(token, request, x_share_access or access)
    hit(f"share-comment:{share.id}", 20, 3600)
    with session_scope(tenant_id=share.tenant_id) as db:
        doc = share_service.get_shared_document(db, share, document_id)
        c = ExternalShareComment(tenant_id=share.tenant_id, share_id=share.id, document_id=doc.id,
                                 author_name=(body.author_name or share.recipient_name or "").strip() or None,
                                 author_email=share.recipient_email, body=body.body.strip())
        db.add(c)
        db.flush()
        from app.services.audit_service import record
        from app.services.notification_service import notify

        record(db, tenant_id=share.tenant_id, actor_user_id=None, actor_email=f"share:{share.id}", action="share.comment_added",
               resource_type="document", resource_id=str(doc.id), details={"share_id": str(share.id)})
        notify(db, share.tenant_id, [share.created_by], kind="share_comment",
               title=f"{c.author_name or share.recipient_email} a commenté « {doc.title} »", body=c.body[:500],
               link=f"/documents/{doc.id}")
        return _comment_out(c)
