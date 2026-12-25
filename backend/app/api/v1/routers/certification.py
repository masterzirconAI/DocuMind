"""Public verification and tenant-authorised issuance of system document certificates."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rate_limit import hit
from app.database.session import get_db, set_session_tenant
from app.models import Document, DocumentCertification
from app.repositories.base import get_owned
from app.security.context import Principal, require
from app.services.certification_service import certify_document, verify_certificate
from app.storage.providers import get_storage

router = APIRouter(tags=["Document certification"])


@router.post("/documents/{document_id}/certify")
def issue_certificate(document_id: uuid.UUID,
                      p: Principal = Depends(require("document:certify")),
                      db: Session = Depends(get_db, scope="function")) -> dict:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    certificate = certify_document(db, doc)
    p.audit(db, "document.certified", resource_type="document", resource_id=doc.id,
            details={"version": certificate.version_number, "verification_id": certificate.verification_id})
    db.commit()
    return {
        "status": certificate.status,
        "verification_id": certificate.verification_id,
        "version": certificate.version_number,
        "certified_sha256": certificate.certified_sha256,
        "download_path": f"/documents/{doc.id}/certified",
    }


@router.get("/verify/{verification_id}")
def public_verify(verification_id: str, request: Request, db: Session = Depends(get_db, scope="function")) -> dict:
    # The unguessable verification token is the only public lookup capability. Each check re-hashes the files
    # and calls Key Vault, so anonymous callers are rate limited per IP.
    hit(f"cert-verify:{request.client.host if request.client else 'unknown'}", 30, 60)
    set_session_tenant(db, None, bypass_rls=True)
    return verify_certificate(db, verification_id)


@router.get("/documents/{document_id}/certifications")
def list_certifications(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                        db: Session = Depends(get_db, scope="function")) -> list[dict]:
    from app.core.config import get_settings

    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    settings = get_settings()
    base = (settings.certification_public_base_url or settings.public_app_url).rstrip("/")
    rows = db.scalars(select(DocumentCertification).where(
        DocumentCertification.tenant_id == p.tenant_id, DocumentCertification.document_id == doc.id,
    ).order_by(DocumentCertification.issued_at.desc()).limit(50))
    return [{"verification_id": c.verification_id, "version": c.version_number, "status": c.status,
             "current": c.version_number == doc.current_version and c.revoked_at is None,
             "issued_at": c.issued_at.isoformat(), "revoked_at": c.revoked_at.isoformat() if c.revoked_at else None,
             "revoked_reason": c.revoked_reason, "document_sha256": c.document_sha256,
             "has_certified_pdf": bool(c.certified_storage_path),
             "verification_url": f"{base}/verify/{c.verification_id}"} for c in rows]


@router.get("/documents/{document_id}/certified")
def download_certified(document_id: uuid.UUID,
                       p: Principal = Depends(require("document:download")),
                       db: Session = Depends(get_db, scope="function")) -> StreamingResponse:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    cert = db.scalar(select(DocumentCertification).where(
        DocumentCertification.tenant_id == p.tenant_id,
        DocumentCertification.document_id == doc.id,
        DocumentCertification.version_number == doc.current_version,
        DocumentCertification.revoked_at.is_(None),
        DocumentCertification.status == "authentic",
    ).order_by(DocumentCertification.issued_at.desc()))
    if cert is None or not cert.certified_storage_path:
        from app.core.errors import NotFound
        raise NotFound("Current certified PDF not found")
    storage = get_storage(doc.storage_provider)
    data = storage.open(cert.certified_storage_path)
    return StreamingResponse(data, media_type="application/pdf",
                             headers={"Content-Disposition": f'attachment; filename="certified-{doc.id}.pdf"',
                                      "Cache-Control": "private, no-store",
                                      "X-Content-Type-Options": "nosniff"})



class RevokeCertificateIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


@router.post("/documents/{document_id}/certifications/{verification_id}/revoke")
def revoke_certificate(document_id: uuid.UUID, verification_id: str, body: RevokeCertificateIn,
                       p: Principal = Depends(require("document:certify")),
                       db: Session = Depends(get_db, scope="function")) -> dict:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    cert = db.scalar(select(DocumentCertification).where(
        DocumentCertification.tenant_id == p.tenant_id,
        DocumentCertification.document_id == doc.id,
        DocumentCertification.verification_id == verification_id,
    ))
    if cert is None:
        from app.core.errors import NotFound
        raise NotFound("Certificate not found")
    if cert.revoked_at is None:
        cert.revoked_at = datetime.now(UTC)
        cert.revoked_reason = body.reason.strip()
        cert.status = "revoked"
    p.audit(db, "document.certificate_revoked", resource_type="document", resource_id=doc.id,
            details={"verification_id": verification_id, "reason": body.reason.strip()})
    return {"status": cert.status, "revoked_at": cert.revoked_at.isoformat(),
            "verification_id": cert.verification_id}
