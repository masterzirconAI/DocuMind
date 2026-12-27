"""External sharing service: create, resolve, list documents, log access, revoke."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import DomainError, NotFound, Unauthorized, ValidationFailed
from app.models import (
    Document,
    DocumentStatus,
    DocumentTag,
    DocumentType,
    ExternalShare,
    ExternalShareAccess,
    Folder,
    Tenant,
    User,
)
from app.repositories.base import get_owned
from app.security.crypto import hash_password, verify_password
from app.services.ai_service import get_setting
from app.services.notification_service import email_configured

MAX_DOCUMENTS = 200


class ShareGone(DomainError):
    status_code = 410
    code = "share_expired"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def share_link(token: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}/s/{token}"


# ------------------------------------------------------------------ create
def create(db: Session, *, tenant_id: uuid.UUID, user: User, recipient_email: str, recipient_name: str | None,
           message: str | None, document_ids: list[uuid.UUID], filter_: dict[str, Any] | None, expires_in_days: int,
           allow_download: bool, password: str | None, send_invitation: bool = True) -> tuple[ExternalShare, str]:
    if not external_enabled(db, tenant_id):
        raise ValidationFailed("Le partage externe n'est pas activé par l'administrateur de l'organisation", code="sharing_disabled")
    max_days = int(get_setting(db, tenant_id, "sharing.max_days", 90))
    if not 1 <= expires_in_days <= max_days:
        raise ValidationFailed(f"The link must expire within 1 to {max_days} days", code="invalid_expiry")
    if password is not None and len(password) < 8:
        raise ValidationFailed("The password must have at least 8 characters", code="weak_password")
    filter_ = {k: v for k, v in (filter_ or {}).items() if v}
    if document_ids and filter_:
        raise ValidationFailed("Share either a selection of documents or a filter, not both", code="invalid_share")
    if document_ids:
        mode = "documents"
        ids = list(dict.fromkeys(document_ids))
        if len(ids) > MAX_DOCUMENTS:
            raise ValidationFailed(f"At most {MAX_DOCUMENTS} documents per share", code="invalid_share")
        for doc_id in ids:
            doc = get_owned(db, Document, tenant_id, doc_id, label="Document")
            if doc.status in (DocumentStatus.rejected, DocumentStatus.archived):
                raise ValidationFailed(f"« {doc.title} » is rejected or archived and cannot be shared", code="invalid_share")
    elif filter_:
        mode = "filter"
        ids = []
        if filter_.get("folder_id"):
            get_owned(db, Folder, tenant_id, uuid.UUID(str(filter_["folder_id"])), label="Folder")
        if filter_.get("document_type_id"):
            get_owned(db, DocumentType, tenant_id, uuid.UUID(str(filter_["document_type_id"])), label="Document type")
        if filter_.get("tag"):
            filter_["tag"] = str(filter_["tag"]).strip().lower()[:80]
    else:
        raise ValidationFailed("Select at least one document or define a filter", code="invalid_share")

    token = secrets.token_urlsafe(32)
    share = ExternalShare(
        service_id=db.info.get("service_id"),
        tenant_id=tenant_id, token_hash=token_hash(token), created_by=user.id,
        recipient_email=recipient_email.strip().lower(), recipient_name=(recipient_name or "").strip() or None,
        message=(message or "").strip()[:4000] or None, mode=mode, document_ids=[str(i) for i in ids],
        filter={k: str(v) for k, v in filter_.items()}, allow_download=allow_download,
        password_hash=hash_password(password) if password else None,
        expires_at=datetime.now(UTC) + timedelta(days=expires_in_days),
        email_status="queued" if email_configured() else "not_configured", access_count=0)
    db.add(share)
    db.flush()
    if email_configured() and send_invitation:
        from app.workers.celery_app import enqueue_email

        org = db.get(Tenant, tenant_id)
        count = f"{len(ids)} document(s)" if mode == "documents" else "un espace documentaire"
        body = (f"Bonjour{(' ' + share.recipient_name) if share.recipient_name else ''},\n\n"
                f"{user.full_name} ({org.name if org else ''}) vous donne accès à {count}.\n"
                + (f"\nMessage : {share.message}\n" if share.message else "")
                + f"\nAccès : {share_link(token)}\nCe lien expire le {share.expires_at:%d/%m/%Y}."
                + ("\nUn mot de passe vous sera communiqué séparément." if share.password_hash else ""))
        enqueue_email(share.recipient_email, f"{user.full_name} a partagé des documents avec vous", body, tenant_id=share.tenant_id)
    return share, token


ENABLED_KEY = "sharing.external_enabled"


def external_enabled(db: Session, tenant_id: uuid.UUID) -> bool:
    """Sharing with people outside the platform needs three keys: the module enabled by the Pilot for the organisation
    (``require_module("sharing")``), a seat for the user when the module is sold per user, and this switch turned on by the
    organisation's administrator. Off by default."""
    return bool(get_setting(db, tenant_id, ENABLED_KEY, False))


def set_external_enabled(db: Session, tenant_id: uuid.UUID, enabled: bool) -> None:
    from app.models import TenantSetting

    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == ENABLED_KEY))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=ENABLED_KEY, value=bool(enabled)))
    else:
        row.value = bool(enabled)
    db.flush()


# ------------------------------------------------------------------ public side
def resolve(db: Session, token: str) -> ExternalShare:
    """Look the share up by token (platform session: the tenant is not known yet)."""
    share = db.scalar(select(ExternalShare).where(ExternalShare.token_hash == token_hash(token)))
    if share is None:
        raise NotFound("This link is invalid")
    if share.revoked_at is not None:
        raise ShareGone("This link has been revoked", code="share_revoked")
    if share.expires_at <= datetime.now(UTC):
        raise ShareGone("This link has expired")
    if not external_enabled(db, share.tenant_id):  # the administrator switched external sharing off: links pause
        raise ShareGone("External sharing is paused by the organisation", code="share_paused")
    return share


def issue_access(share: ExternalShare) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    return jwt.encode({"sub": str(share.id), "typ": "share", "iat": now, "exp": min(now + timedelta(hours=2), share.expires_at)},
                      s.secret_key, algorithm=s.jwt_algorithm)


def check_access(share: ExternalShare, access: str | None) -> None:
    if share.password_hash is None:
        return
    if not access:
        raise Unauthorized("Password required", code="share_password_required")
    s = get_settings()
    try:
        claims = jwt.decode(access, s.secret_key, algorithms=[s.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise Unauthorized("Access expired: enter the password again", code="share_password_required") from exc
    if claims.get("typ") != "share" or claims.get("sub") != str(share.id):
        raise Unauthorized("Invalid access", code="share_password_required")


def unlock(share: ExternalShare, password: str) -> str:
    if share.password_hash is None or verify_password(password, share.password_hash):
        return issue_access(share)
    raise Unauthorized("Wrong password", code="share_wrong_password")


def documents_query(db: Session, share: ExternalShare, *, q: str | None = None,
                    document_type_id: uuid.UUID | None = None):  # type: ignore[no-untyped-def]
    from app.security.service_scope import bind, documents_in_scope

    bind(db, share.service_id)
    stmt = select(Document).where(Document.tenant_id == share.tenant_id, Document.deleted_at.is_(None),
                                  Document.status.notin_([DocumentStatus.rejected]),
                                  documents_in_scope(share.service_id))
    if share.mode == "documents":
        stmt = stmt.where(Document.id.in_([uuid.UUID(i) for i in share.document_ids]))
    else:
        f = share.filter
        stmt = stmt.where(Document.status == DocumentStatus.published)
        from app.security import doc_access  # a live filter never exceeds what its author may see

        stmt = stmt.where(doc_access.condition(db, doc_access.compute(db, share.tenant_id, share.created_by)))
        if f.get("folder_id"):
            root = uuid.UUID(f["folder_id"])
            tree = select(Folder.id).where(Folder.id == root).cte(recursive=True)
            tree = tree.union_all(select(Folder.id).where(Folder.parent_id == tree.c.id, Folder.deleted_at.is_(None)))
            stmt = stmt.where(Document.folder_id.in_(select(tree.c.id)))
        if f.get("document_type_id"):
            stmt = stmt.where(Document.document_type_id == uuid.UUID(f["document_type_id"]))
        if f.get("tag"):
            stmt = stmt.where(Document.id.in_(select(DocumentTag.document_id).where(DocumentTag.tag == f["tag"])))
    if q:
        like = f"%{q.strip().lower()[:100]}%"
        stmt = stmt.where(func.lower(Document.title).like(like) | func.lower(Document.original_file_name).like(like))
    if document_type_id:
        stmt = stmt.where(Document.document_type_id == document_type_id)
    return stmt


def get_shared_document(db: Session, share: ExternalShare, document_id: uuid.UUID) -> Document:
    doc = db.scalar(documents_query(db, share).where(Document.id == document_id))
    if doc is None:
        raise NotFound("Document not found in this share")
    return doc


def log(db: Session, share: ExternalShare, action: str, *, document_id: uuid.UUID | None = None,
        ip: str | None = None, user_agent: str | None = None) -> None:
    db.add(ExternalShareAccess(tenant_id=share.tenant_id, share_id=share.id, document_id=document_id, action=action,
                               ip_address=ip, user_agent=(user_agent or "")[:300] or None))
    if action in ("open", "view", "download"):
        share.access_count += 1
        share.last_accessed_at = datetime.now(UTC)


def share_out(db: Session, s: ExternalShare, *, link: str | None = None) -> dict[str, Any]:
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_([s.created_by]))).all())
    status = ("revoked" if s.revoked_at else "expired" if s.expires_at <= datetime.now(UTC) else "active")
    titles = []
    if s.mode == "documents" and s.document_ids:
        titles = list(db.scalars(select(Document.title).where(Document.id.in_([uuid.UUID(i) for i in s.document_ids[:5]]))))
    return {"id": str(s.id), "recipient_email": s.recipient_email, "recipient_name": s.recipient_name,
            "message": s.message, "mode": s.mode, "document_ids": s.document_ids, "document_titles": titles,
            "filter": s.filter, "allow_download": s.allow_download, "password_protected": s.password_hash is not None,
            "expires_at": s.expires_at, "revoked_at": s.revoked_at, "status": status, "email_status": s.email_status,
            "access_count": s.access_count, "last_accessed_at": s.last_accessed_at, "created_at": s.created_at,
            "created_by_name": names.get(s.created_by), "link": link}
