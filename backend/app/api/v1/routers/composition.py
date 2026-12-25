"""Templates per document type, the writing assistant (Victor drafts, the user validates) and document protection."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.database.session import get_db
from app.models import AuditLog, Document, User
from app.repositories.base import get_owned
from app.security.context import Principal, require
from app.services import protection_service, template_service, writing_service
from app.workers.celery_app import enqueue_processing

router = APIRouter(tags=["Templates, writing and protection"])
ADMIN = require("tenant_settings:administer")


def _pdf(data: bytes, name: str) -> Response:
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"',
                                                                 "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


# ------------------------------------------------------------------ templates
@router.get("/templates")
def list_templates(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return template_service.listing(db, p.tenant_id)


@router.get("/templates/{type_id}")
def get_template(type_id: uuid.UUID, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    saved = template_service.get(db, p.tenant_id, type_id)
    return {"saved": saved is not None, "template": saved or template_service.suggest(db, p.tenant_id, type_id)}


@router.post("/templates/{type_id}/suggest")
def suggest_template(type_id: uuid.UUID, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return template_service.suggest(db, p.tenant_id, type_id)


class TemplateIn(BaseModel):
    source: str = "custom"
    name: str = Field(default="Modèle", max_length=80)
    primary: str
    accent: str
    font: str = "Helvetica"
    header: str = "logo_left"
    show_logo: bool = True
    show_metadata: bool = True
    footer: str = Field(default="", max_length=200)


@router.put("/templates/{type_id}")
def save_template(type_id: uuid.UUID, body: TemplateIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any] | None:
    out = template_service.save(db, p.tenant_id, type_id, body.model_dump())
    p.audit(db, "template.saved", resource_type="document_type", resource_id=type_id, details={"source": body.source})
    db.commit()
    return out


@router.delete("/templates/{type_id}")
def delete_template(type_id: uuid.UUID, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, bool]:
    template_service.save(db, p.tenant_id, type_id, None)
    p.audit(db, "template.deleted", resource_type="document_type", resource_id=type_id)
    db.commit()
    return {"ok": True}


@router.post("/templates/{type_id}/letterhead")
async def upload_letterhead(type_id: uuid.UUID, file: UploadFile = File(...), p: Principal = Depends(ADMIN),
                            db: Session = Depends(get_db, scope="function")) -> dict[str, Any] | None:
    data = await file.read(template_service.MAX_LETTERHEAD + 1)
    out = template_service.upload_letterhead(db, p.tenant_id, type_id, data, file.filename or "letterhead")
    p.audit(db, "template.letterhead_uploaded", resource_type="document_type", resource_id=type_id, details={"file": file.filename})
    db.commit()
    return out


@router.get("/templates/{type_id}/preview")
def preview_template(type_id: uuid.UUID, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> Response:
    sample = ("# Objet\nCe document montre la mise en page du modèle : en-tête, titre, bloc de métadonnées, corps et pied de page.\n\n"
              "## Points clés\n- Couleurs et police du modèle\n- **Texte en gras** et *italique*\n- Numéro de page en bas à droite\n\n"
              "Les documents rédigés avec Victor pour ce type utiliseront cette présentation.")
    return _pdf(template_service.render(db, p.tenant_id, type_id, title="Aperçu du modèle", body=sample,
                                        metadata=[("Référence", "EX-2026-001"), ("Date", "25/12/2026")]), "apercu.pdf")


# ------------------------------------------------------------------ writing assistant
class DraftIn(BaseModel):
    document_type_id: uuid.UUID
    instructions: str = Field(min_length=5, max_length=6000)
    language: str = Field(default="fr", max_length=10)
    source_document_id: uuid.UUID | None = None


@router.post("/writing/draft")
def draft(body: DraftIn, p: Principal = Depends(require("document:create")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    src = None
    if body.source_document_id:
        from app.security import doc_access

        doc = get_owned(db, Document, p.tenant_id, body.source_document_id, label="Document")
        if db.scalar(select(Document.id).where(Document.id == doc.id, doc_access.condition(db))) is None:
            raise ValidationFailed("Document de référence inaccessible")
        src = doc.content_text
    out = writing_service.draft(db, p.tenant_id, p.user.id, body.document_type_id, body.instructions, body.language, src)
    db.commit()
    return out


class ComposeIn(BaseModel):
    document_type_id: uuid.UUID
    title: str = Field(min_length=1, max_length=250)
    body: str = Field(min_length=1, max_length=60000)
    metadata: dict[str, Any] = Field(default_factory=dict)
    folder_id: uuid.UUID | None = None
    tags: list[str] = Field(default_factory=list, max_length=20)


@router.post("/writing/preview")
def writing_preview(body: ComposeIn, p: Principal = Depends(require("document:create")), db: Session = Depends(get_db, scope="function")) -> Response:
    dtype_fields = {f.technical_name: f.display_name for f in writing_service._type(db, p.tenant_id, body.document_type_id).fields}
    return _pdf(template_service.render(db, p.tenant_id, body.document_type_id, title=body.title, body=body.body,
                                        metadata=[(dtype_fields[k], str(v)) for k, v in body.metadata.items() if k in dtype_fields]), "brouillon.pdf")


@router.post("/writing/create", status_code=201)
def writing_create(body: ComposeIn, p: Principal = Depends(require("document:create")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    doc = writing_service.create(db, p.tenant_id, p.user.id, body.document_type_id, title=body.title, body=body.body,
                                 metadata=body.metadata, folder_id=body.folder_id, tags=body.tags)
    p.audit(db, "document.composed", resource_type="document", resource_id=doc.id, details={"type": str(body.document_type_id), "by": "victor"})
    from app.services.event_rules import dispatch

    dispatch(db, p.tenant_id, "document.created", doc)
    db.commit()
    enqueue_processing(p.tenant_id, doc.id)
    return {"id": str(doc.id), "title": doc.title}


# ------------------------------------------------------------------ protection
@router.get("/protection/types")
def protection_config(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return protection_service.config(db, p.tenant_id)


class ProtectionIn(BaseModel):
    anti_ocr: bool = True
    fingerprint: bool = True
    level: str = Field(default="light", pattern="^(light|strong)$")
    watermark: str = Field(default="", max_length=80)


@router.put("/protection/types/{type_id}")
def set_protection(type_id: uuid.UUID, body: ProtectionIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = protection_service.save(db, p.tenant_id, type_id, body.model_dump())
    p.audit(db, "protection.configured", resource_type="document_type", resource_id=type_id, details=body.model_dump())
    db.commit()
    return out


@router.delete("/protection/types/{type_id}")
def remove_protection(type_id: uuid.UUID, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = protection_service.save(db, p.tenant_id, type_id, None)
    p.audit(db, "protection.removed", resource_type="document_type", resource_id=type_id)
    db.commit()
    return out


@router.post("/protection/trace")
async def trace(file: UploadFile = File(...), p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Find which download a copy found elsewhere comes from."""
    data = await file.read(50 * 1024 * 1024)
    mime = "application/pdf" if data[:5] == b"%PDF-" else "image/png"
    code = protection_service.trace(data, mime)
    if code is None:
        return {"found": False}
    hexcode = f"{code:012x}"
    row = db.scalar(select(AuditLog).where(AuditLog.tenant_id == p.tenant_id, AuditLog.details["fingerprint"].astext == hexcode))
    if row is None:
        return {"found": True, "fingerprint": hexcode, "known": False}
    user = db.get(User, row.actor_user_id) if row.actor_user_id else None
    doc = db.get(Document, uuid.UUID(row.resource_id)) if row.resource_id else None
    p.audit(db, "protection.traced", resource_type="document", resource_id=row.resource_id, details={"fingerprint": hexcode})
    db.commit()
    return {"found": True, "known": True, "fingerprint": hexcode, "at": row.created_at.isoformat(), "action": row.action,
            "user": {"id": str(user.id), "name": user.full_name, "email": user.email} if user else None,
            "actor": row.actor_email, "share_id": (row.details or {}).get("share_id"),
            "document": {"id": str(doc.id), "title": doc.title} if doc else None, "ip": row.ip_address}
