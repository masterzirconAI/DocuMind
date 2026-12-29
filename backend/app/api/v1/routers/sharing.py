"""External sharing API.

* ``/shares``: members holding ``document:share`` create, list and revoke links; administrators
  (``tenant_settings:administer``) see every share of the organisation.
* ``/public/shares/{token}``: the recipient's side — no account, token-based, rate limited, logged.
"""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden
from app.core.rate_limit import hit
from app.database.session import get_db, session_scope
from app.models import Document, DocumentType, ExternalShare, ExternalShareAccess, StepStatus, Tenant, User
from app.repositories.base import get_owned
from app.security.context import Principal, require
from app.services import document_service, share_service
from app.services.license_service import check_module, require_module
from app.storage.providers import get_storage

router = APIRouter(tags=["External sharing"])


class ShareFilter(BaseModel):
    folder_id: uuid.UUID | None = None
    document_type_id: uuid.UUID | None = None
    tag: str | None = Field(default=None, max_length=80)


class ShareIn(BaseModel):
    recipient_email: EmailStr
    recipient_name: str | None = Field(default=None, max_length=200)
    message: str | None = Field(default=None, max_length=4000)
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=share_service.MAX_DOCUMENTS)
    filter: ShareFilter | None = None
    expires_in_days: int = Field(default=7, ge=1, le=365)
    allow_download: bool = True
    password: str | None = Field(default=None, max_length=200)


class UnlockIn(BaseModel):
    password: str = Field(min_length=1, max_length=200)


def _client(request: Request) -> tuple[str | None, str | None]:
    return (request.client.host if request.client else None), request.headers.get("user-agent")


# ------------------------------------------------------------------ members
class SharingSettingsIn(BaseModel):
    external_enabled: bool


@router.get("/shares/settings")
def sharing_settings(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services.license_service import module_enabled
    from app.services.user_admin_service import holds_licence

    module = module_enabled(db, p.tenant_id, "sharing")
    return {"module_enabled": module, "external_enabled": share_service.external_enabled(db, p.tenant_id),
            "has_licence": module and holds_licence(db, p.tenant_id, p.user.id, "sharing"), "can_share": "document:share" in p.permissions}


@router.put("/shares/settings", dependencies=[Depends(require_module("sharing"))])
def update_sharing_settings(body: SharingSettingsIn, p: Principal = Depends(require("tenant_settings:administer")),
                            db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    share_service.set_external_enabled(db, p.tenant_id, body.external_enabled)
    p.audit(db, "sharing.external_" + ("enabled" if body.external_enabled else "disabled"), resource_type="tenant_settings")
    return sharing_settings(p, db)


@router.post("/shares", status_code=201, dependencies=[Depends(require_module("sharing"))])
def create_share(body: ShareIn, p: Principal = Depends(require("document:share", "document:read")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    share, token = share_service.create(
        db, tenant_id=p.tenant_id, user=p.user, recipient_email=str(body.recipient_email),
        recipient_name=body.recipient_name, message=body.message, document_ids=body.document_ids,
        filter_=body.filter.model_dump(mode="json") if body.filter else None, expires_in_days=body.expires_in_days,
        allow_download=body.allow_download, password=body.password or None)
    p.audit(db, "share.created", resource_type="external_share", resource_id=share.id,
            details={"recipient": share.recipient_email, "mode": share.mode, "documents": len(share.document_ids),
                     "filter": share.filter, "expires_at": share.expires_at.isoformat(),
                     "allow_download": share.allow_download, "password": share.password_hash is not None})
    from app.services.webhook_service import emit

    emit(db, p.tenant_id, "share.created", {"share_id": str(share.id), "recipient": share.recipient_email,
                                             "mode": share.mode, "documents": share.document_ids,
                                             "expires_at": share.expires_at.isoformat()})
    db.commit()
    return share_service.share_out(db, share, link=share_service.share_link(token))


@router.get("/shares")
def list_shares(all: bool = False, p: Principal = Depends(require("document:read")),
                db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    stmt = select(ExternalShare).where(ExternalShare.tenant_id == p.tenant_id)
    if not (all and "tenant_settings:administer" in p.permissions):
        stmt = stmt.where(ExternalShare.created_by == p.user.id)
    return [share_service.share_out(db, s) for s in db.scalars(stmt.order_by(ExternalShare.created_at.desc()).limit(300))]


def _own_share(db: Session, p: Principal, share_id: uuid.UUID) -> ExternalShare:
    share = get_owned(db, ExternalShare, p.tenant_id, share_id, label="Share")
    if share.created_by != p.user.id and "tenant_settings:administer" not in p.permissions:
        raise Forbidden("Only the author or an administrator can manage this share", code="permission_denied")
    return share


@router.post("/shares/{share_id}/revoke")
def revoke_share(share_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from datetime import UTC, datetime

    share = _own_share(db, p, share_id)
    if share.revoked_at is None:
        share.revoked_at, share.revoked_by = datetime.now(UTC), p.user.id
        p.audit(db, "share.revoked", resource_type="external_share", resource_id=share.id,
                details={"recipient": share.recipient_email})
    db.commit()
    return share_service.share_out(db, share)


@router.get("/shares/{share_id}/accesses")
def share_accesses(share_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                   db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    share = _own_share(db, p, share_id)
    rows = db.execute(select(ExternalShareAccess, Document.title)
                      .outerjoin(Document, Document.id == ExternalShareAccess.document_id)
                      .where(ExternalShareAccess.share_id == share.id)
                      .order_by(ExternalShareAccess.created_at.desc()).limit(500)).all()
    return [{"action": a.action, "document_id": str(a.document_id) if a.document_id else None, "document_title": t,
             "ip_address": a.ip_address, "user_agent": a.user_agent, "created_at": a.created_at} for a, t in rows]


# ------------------------------------------------------------------ recipient (public)
def _resolve(token: str, request: Request) -> ExternalShare:
    ip, _ = _client(request)
    hit(f"share-ip:{ip}", 120, 60)
    with session_scope(bypass_rls=True) as db:
        share = share_service.resolve(db, token)
        check_module(db, share.tenant_id, "sharing")  # the Pilot disabled sharing → links stop working
        db.expunge(share)
    return share


@router.get("/public/shares/{token}")
def public_share(token: str, request: Request) -> dict[str, Any]:
    share = _resolve(token, request)
    ip, ua = _client(request)
    with session_scope(tenant_id=share.tenant_id) as db:
        org = db.get(Tenant, share.tenant_id)
        author = db.get(User, share.created_by)
        s = db.get(ExternalShare, share.id)
        assert s is not None
        share_service.log(db, s, "open", ip=ip, user_agent=ua)
        return {"organisation": org.name if org else None, "shared_by": author.full_name if author else None,
                "recipient_name": share.recipient_name, "message": share.message, "mode": share.mode,
                "document_count": len(share.document_ids) if share.mode == "documents" else None,
                "allow_download": share.allow_download, "password_required": share.password_hash is not None,
                "expires_at": share.expires_at}


@router.post("/public/shares/{token}/unlock")
def public_unlock(token: str, body: UnlockIn, request: Request) -> dict[str, str]:
    share = _resolve(token, request)
    hit(f"share-unlock:{share.id}", 10, 900)
    ip, ua = _client(request)
    try:
        access = share_service.unlock(share, body.password)
    except Exception:
        with session_scope(tenant_id=share.tenant_id) as db:
            s = db.get(ExternalShare, share.id)
            assert s is not None
            share_service.log(db, s, "unlock_failed", ip=ip, user_agent=ua)
        raise
    return {"access": access}


@router.get("/public/shares/{token}/documents")
def public_documents(token: str, request: Request, q: str | None = Query(default=None, max_length=100),
                     document_type_id: uuid.UUID | None = None, access: str | None = None,
                     x_share_access: str | None = Header(default=None)) -> dict[str, Any]:
    share = _resolve(token, request)
    share_service.check_access(share, x_share_access or access)
    with session_scope(tenant_id=share.tenant_id) as db:
        base = share_service.documents_query(db, share)
        types = db.execute(select(DocumentType.id, DocumentType.name).where(
            DocumentType.id.in_(select(base.with_only_columns(Document.document_type_id).subquery())))).all()
        docs = db.scalars(share_service.documents_query(db, share, q=q, document_type_id=document_type_id)
                          .order_by(Document.created_at.desc()).limit(500)).all()
        total = db.scalar(select(func.count()).select_from(base.subquery()))
        return {"total": total, "types": [{"id": str(i), "name": n} for i, n in types],
                "items": [{"id": str(d.id), "title": d.title, "file_name": d.file_name, "mime_type": d.mime_type,
                           "file_size": d.file_size, "page_count": d.page_count, "created_at": d.created_at,
                           "document_type": d.document_type.name if d.document_type else None} for d in docs]}


@router.get("/public/shares/{token}/documents/{document_id}/file")
def public_file(token: str, document_id: uuid.UUID, request: Request, download: bool = False,
                access: str | None = None, x_share_access: str | None = Header(default=None)) -> StreamingResponse:
    share = _resolve(token, request)
    share_service.check_access(share, x_share_access or access)
    if download and not share.allow_download:
        raise Forbidden("Downloading is not allowed for this share", code="download_disabled")
    ip, ua = _client(request)
    with session_scope(tenant_id=share.tenant_id) as db:
        doc = share_service.get_shared_document(db, share, document_id)
        if doc.scan_status == StepStatus.failed:
            raise Forbidden("This file was quarantined by the antivirus", code="quarantined")
        v = document_service.get_version(db, share.tenant_id, doc.id, doc.current_version)
        s = db.get(ExternalShare, share.id)
        assert s is not None
        from app.services import protection_service

        rule = protection_service.rule_for(db, share.tenant_id, doc.document_type_id)
        code = protection_service.new_code() if rule else None
        share_service.log(db, s, "download" if download else "view", document_id=doc.id, ip=ip, user_agent=ua)
        if code is not None:
            from app.services.audit_service import record

            record(db, tenant_id=share.tenant_id, actor_user_id=None, actor_email=f"share:{share.id}",
                   action="document.shared_copy", resource_type="document", resource_id=str(doc.id),
                   details={"protected": True, "fingerprint": f"{code:012x}", "share_id": str(share.id)}, ip_address=ip)
        provider, path, mime, name, size = doc.storage_provider, v.storage_path, v.mime_type, v.file_name, v.file_size
        sha = v.sha256
    disposition = "attachment" if download else "inline"
    from app.services import preview_service

    if not download and mime in preview_service.OFFICE and preview_service.soffice_path():
        # browsers cannot show Word / Excel / PowerPoint: the recipient sees the PDF rendering (same layout)
        try:
            data_ = preview_service.build(share.tenant_id, sha256=sha, mime_type=mime, storage_provider=provider, storage_path=path)
            if data_.get("kind") == "pdf":
                pdf = preview_service.pdf_path(share.tenant_id, sha).read_bytes()
                if rule and code is not None:
                    pdf = protection_service.protect(pdf, "application/pdf", rule, code)
                return StreamingResponse(iter([pdf]), media_type="application/pdf", headers={
                    "Content-Disposition": f"inline; filename*=UTF-8''{quote(name.rsplit('.', 1)[0] + '.pdf')}",
                    "Content-Length": str(len(pdf)), "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
                    "X-Robots-Tag": "noindex"})
        except Exception:  # noqa: BLE001 — fall back to the original file
            from app.core.logging import get_logger

            get_logger(__name__).warning("share.office_preview_failed")
    if rule and code is not None and (mime == "application/pdf" or mime.startswith("image/")):
        data = protection_service.protect(b"".join(get_storage(provider).iter_chunks(path)), mime, rule, code)
        return StreamingResponse(iter([data]), media_type="application/pdf", headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(name.rsplit('.', 1)[0] + '.pdf')}",
            "Content-Length": str(len(data)), "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
            "X-Robots-Tag": "noindex", "X-Document-Protected": "1"})
    return StreamingResponse(get_storage(provider).iter_chunks(path), media_type=mime, headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(name)}", "Content-Length": str(size),
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store", "X-Robots-Tag": "noindex"})

