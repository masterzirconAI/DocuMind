"""Public verification and tenant-authorised issuance of system document certificates."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db, set_session_tenant
from app.models import Document
from app.repositories.base import get_owned
from app.security.context import Principal, require
from app.services.certification_service import certify_document, verify_certificate

router = APIRouter(tags=["Document certification"])


@router.post("/documents/{document_id}/certify")
def issue_certificate(document_id: uuid.UUID,
                      p: Principal = Depends(require("document:certify")),
                      db: Session = Depends(get_db)) -> dict:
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
def public_verify(verification_id: str, db: Session = Depends(get_db)) -> dict:
    # The unguessable verification token is the only public lookup capability.
    set_session_tenant(db, None, bypass_rls=True)
    return verify_certificate(db, verification_id)
