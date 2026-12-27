"""Electronic signature endpoints.

* Members: ``/documents/{id}/signatures`` (send, list), ``/signatures`` (inbox / sent), cancel, remind, links.
* Signers: ``/public/signatures/{token}`` — no account, token-based, rate limited, every answer audited.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.rate_limit import hit
from app.database.session import get_db, session_scope
from app.models import Document
from app.models.signature import SignatureRequest, SignatureSigner
from app.security.context import Principal, require
from app.services import document_service, signature_service
from app.services.license_service import check_module, require_module
from app.storage.providers import get_storage

router = APIRouter(tags=["signatures"])
ADMIN_PERMISSION = "user:update"  # tenant administrators can manage every request


class SignerIn(BaseModel):
    user_id: uuid.UUID | None = None
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _one_kind(self) -> SignerIn:
        if not self.user_id and not (self.email and (self.full_name or "").strip()):
            raise ValueError("A signer is either a member (user_id) or an external person (email + full_name)")
        return self


class SignatureIn(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    message: str | None = Field(default=None, max_length=4000)
    signers: list[SignerIn] = Field(min_length=1, max_length=signature_service.MAX_SIGNERS)
    sequential: bool = False
    expires_in_days: int = Field(default=14, ge=1, le=90)
    reminder_days: int = Field(default=3, ge=0, le=30)
    provider: Literal["native", "docusign"] = "native"


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class SignIn(BaseModel):
    typed_name: str = Field(min_length=2, max_length=200)
    consent: bool
    signature_image: str | None = Field(default=None, max_length=300_000)


class DeclineIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


def _client(request: Request) -> tuple[str | None, str | None]:
    return (request.client.host if request.client else None), request.headers.get("user-agent")


def _is_admin(p: Principal) -> bool:
    return ADMIN_PERMISSION in p.permissions


# ------------------------------------------------------------------ members
@router.post("/documents/{document_id}/signatures", status_code=201, dependencies=[Depends(require_module("signature"))])
def create(document_id: uuid.UUID, body: SignatureIn, p: Principal = Depends(require("document:update")),
           db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    req, links = signature_service.create_request(
        db, tenant_id=p.tenant_id, user=p.user, document_id=document_id, title=body.title, message=body.message,
        signers=[s.model_dump() for s in body.signers], sequential=body.sequential,
        expires_in_days=body.expires_in_days, reminder_days=body.reminder_days, provider=body.provider)
    p.audit(db, "signature.requested", resource_type="document", resource_id=document_id,
            details={"request_id": str(req.id), "signers": len(body.signers), "sequential": body.sequential, "provider": body.provider})
    db.commit()
    from app.services.notification_service import email_configured

    out = signature_service.request_out(db, req, viewer_id=p.user.id)
    out["email_status"] = "sent" if email_configured() or req.provider != "native" else "not_configured"
    out["links"] = [] if email_configured() else [{"email": e, "link": u} for e, u in links.items()]
    return out


class DocuSignIn(BaseModel):
    enabled: bool = False
    environment: Literal["demo", "production"] = "demo"
    integration_key: str | None = Field(default=None, max_length=100)
    user_id: str | None = Field(default=None, max_length=100)
    account_id: str | None = Field(default=None, max_length=100)
    private_key: str | None = Field(default=None, max_length=8000, description="Write-only RSA private key (PEM)")


@router.get("/esign/providers")
def esign_providers(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import esign_docusign

    return {"docusign": esign_docusign.enabled(db, p.tenant_id)}


@router.get("/esign/docusign")
def docusign_config(p: Principal = Depends(require("tenant_settings:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import esign_docusign

    return esign_docusign.public_config(db, p.tenant_id)


@router.put("/esign/docusign", dependencies=[Depends(require_module("signature"))])
def docusign_save(body: DocuSignIn, p: Principal = Depends(require("tenant_settings:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import esign_docusign

    out = esign_docusign.save(db, p.tenant_id, body.model_dump())
    p.audit(db, "esign.docusign_saved", resource_type="tenant_settings", details={"enabled": out["enabled"], "environment": out["environment"],
                                                                                  "key_changed": bool(body.private_key)})
    return out


@router.post("/esign/docusign/test", dependencies=[Depends(require_module("signature"))])
def docusign_test(p: Principal = Depends(require("tenant_settings:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import esign_docusign

    out = esign_docusign.test(db, p.tenant_id)
    p.audit(db, "esign.docusign_tested", resource_type="tenant_settings", details={"account": out.get("account_name")})
    db.commit()
    return out


@router.get("/documents/{document_id}/signatures")
def for_document(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                 db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    from app.repositories.base import get_owned

    get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    rows = db.scalars(select(SignatureRequest).where(SignatureRequest.tenant_id == p.tenant_id,
                                                     SignatureRequest.document_id == document_id)
                      .order_by(SignatureRequest.created_at.desc()).limit(50))
    return [signature_service.request_out(db, r, viewer_id=p.user.id) for r in rows]


@router.get("/signatures")
def inbox(scope: Literal["to_sign", "sent", "all"] = "to_sign", status: str | None = None,
          p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    stmt = select(SignatureRequest).where(SignatureRequest.tenant_id == p.tenant_id)
    mine = select(SignatureSigner.request_id).where(SignatureSigner.user_id == p.user.id)
    if scope == "to_sign":
        stmt = stmt.where(SignatureRequest.id.in_(mine))
    elif scope == "sent":
        stmt = stmt.where(SignatureRequest.created_by == p.user.id)
    elif not _is_admin(p):
        stmt = stmt.where(or_(SignatureRequest.created_by == p.user.id, SignatureRequest.id.in_(mine)))
    if status:
        stmt = stmt.where(SignatureRequest.status == status)
    rows = db.scalars(stmt.order_by(SignatureRequest.created_at.desc()).limit(300))
    return [signature_service.request_out(db, r, viewer_id=p.user.id) for r in rows]


@router.post("/signatures/{request_id}/cancel")
def cancel(request_id: uuid.UUID, body: ReasonIn, p: Principal = Depends(require("document:read")),
           db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    req = signature_service.cancel(db, p.tenant_id, request_id, p.user.id, _is_admin(p), body.reason)
    p.audit(db, "signature.cancelled", resource_type="document", resource_id=req.document_id,
            details={"request_id": str(req.id), "reason": body.reason})
    db.commit()
    return signature_service.request_out(db, req, viewer_id=p.user.id)


@router.post("/signatures/{request_id}/remind")
def remind(request_id: uuid.UUID, p: Principal = Depends(require("document:read")),
           db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services.notification_service import email_configured

    links = signature_service.remind(db, p.tenant_id, request_id, p.user.id, _is_admin(p))
    p.audit(db, "signature.reminded", resource_type="signature_request", resource_id=request_id,
            details={"signers": list(links)})
    db.commit()
    return {"email_status": "sent" if email_configured() else "not_configured",
            "links": [] if email_configured() else [{"email": e, "link": u} for e, u in links.items()]}


@router.post("/signatures/{request_id}/signers/{signer_id}/link")
def signer_link(request_id: uuid.UUID, signer_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    url = signature_service.signer_link(db, p.tenant_id, request_id, signer_id, p.user.id, _is_admin(p))
    p.audit(db, "signature.link_issued", resource_type="signature_request", resource_id=request_id,
            details={"signer_id": str(signer_id)})
    db.commit()
    return {"link": url}


# ------------------------------------------------------------------ signers (public)
def _resolve(token: str, request: Request) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    ip, _ = _client(request)
    hit(f"sign-ip:{ip}", 60, 60)
    with session_scope(bypass_rls=True) as db:
        req, signer = signature_service.resolve(db, token)
        check_module(db, req.tenant_id, "signature")
        return req.tenant_id, req.id, signer.id


def _load(db: Session, request_id: uuid.UUID, signer_id: uuid.UUID) -> tuple[SignatureRequest, SignatureSigner]:
    from app.security.service_scope import bind

    req = db.get(SignatureRequest, request_id)
    doc = db.get(Document, req.document_id)
    bind(db, doc.service_id if doc else None)  # the signed version is added within the document's service
    return req, db.get(SignatureSigner, signer_id)


@router.get("/public/signatures/{token}")
def public_view(token: str, request: Request) -> dict[str, Any]:
    tenant_id, rid, sid = _resolve(token, request)
    with session_scope(tenant_id=tenant_id) as db:
        req, signer = _load(db, rid, sid)
        return signature_service.public_view(db, req, signer)


@router.get("/public/signatures/{token}/file")
def public_file(token: str, request: Request) -> StreamingResponse:
    tenant_id, rid, sid = _resolve(token, request)
    with session_scope(tenant_id=tenant_id) as db:
        req, signer = _load(db, rid, sid)
        signature_service.check_open(db, req, signer, for_action=False)
        doc = db.get(Document, req.document_id)
        # Once completed, signers get the signed copy; before that, the exact version they are asked to sign.
        number = req.signed_version_number if req.status == "completed" and req.signed_version_number else req.version_number
        version = document_service.get_version(db, tenant_id, doc.id, number)
        provider, path, size, name = doc.storage_provider, version.storage_path, version.file_size, version.file_name
    return StreamingResponse(
        get_storage(provider).iter_chunks(path), media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(name)}", "Content-Length": str(size),
                 "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.post("/public/signatures/{token}/sign")
def public_sign(token: str, body: SignIn, request: Request) -> dict[str, Any]:
    tenant_id, rid, sid = _resolve(token, request)
    ip, ua = _client(request)
    hit(f"sign-act:{sid}", 10, 300)
    with session_scope(tenant_id=tenant_id) as db:
        req, signer = _load(db, rid, sid)
        out = signature_service.sign(db, req, signer, typed_name=body.typed_name, consent=body.consent,
                                     image=body.signature_image, ip=ip, user_agent=ua)
        document_id = req.document_id
    if out["status"] == "completed":  # index the signed version, after commit
        from app.workers.celery_app import enqueue_processing

        enqueue_processing(tenant_id, document_id, only_steps=signature_service.SIGNED_VERSION_STEPS)
    return out


@router.post("/public/signatures/{token}/decline")
def public_decline(token: str, body: DeclineIn, request: Request) -> dict[str, Any]:
    tenant_id, rid, sid = _resolve(token, request)
    ip, ua = _client(request)
    hit(f"sign-act:{sid}", 10, 300)
    with session_scope(tenant_id=tenant_id) as db:
        req, signer = _load(db, rid, sid)
        return signature_service.decline(db, req, signer, reason=body.reason, ip=ip, user_agent=ua)
