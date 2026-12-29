"""Translations: organisation setting (automatic translation of incoming documents) and manual translation."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.database.session import get_db
from app.models import Document
from app.repositories.base import get_owned
from app.security import doc_access
from app.security.context import Principal, require
from app.services import translation_service as ts

router = APIRouter(tags=["Translations"])


@router.get("/translation/config")
def get_config(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return {**ts.config(db, p.tenant_id), "languages_available": ts.LANGUAGES}


class ConfigIn(BaseModel):
    enabled: bool | None = None
    languages: list[str] | None = Field(default=None, max_length=5)
    document_type_ids: list[str] | None = Field(default=None, max_length=100)
    skip_same_language: bool | None = None


@router.put("/translation/config")
def put_config(body: ConfigIn, p: Principal = Depends(require("tenant_settings:administer")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cfg = ts.save_config(db, p.tenant_id, body.model_dump(exclude_unset=True))
    p.audit(db, "translation.configure", resource_type="tenant", resource_id=p.tenant_id, details=cfg)
    db.commit()
    return {**cfg, "languages_available": ts.LANGUAGES}


class TranslateIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    languages: list[str] = Field(min_length=1, max_length=5)


@router.post("/documents/translate")
def translate(body: TranslateIn, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.workers.celery_app import translate_document_task

    docs = db.scalars(select(Document).where(Document.tenant_id == p.tenant_id, Document.id.in_(body.ids), Document.deleted_at.is_(None),
                                             doc_access.condition(db))).all()
    plan = [(d.id, ts.request(db, d, body.languages)) for d in docs]
    p.audit(db, "document.translation_requested", resource_type="document", details={"documents": len(docs), "languages": body.languages})
    db.commit()
    for did, langs in plan:
        if langs:
            translate_document_task.delay(str(p.tenant_id), str(did), langs, str(p.user.id))
    return {"documents": len(docs), "languages": body.languages}


@router.get("/documents/{document_id}/translations")
def list_translations(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                      db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return ts.status(db, get_owned(db, Document, p.tenant_id, document_id, label="Document"))


@router.get("/documents/{document_id}/translations/{lang}")
def get_translation(document_id: uuid.UUID, lang: str, p: Principal = Depends(require("document:read")),
                    db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return ts.get(db, get_owned(db, Document, p.tenant_id, document_id, label="Document"), lang)


class MagicIn(BaseModel):
    language: str = Field(min_length=2, max_length=5)


@router.post("/documents/{document_id}/magic-translate")
def magic_translate(document_id: uuid.UUID, body: MagicIn, p: Principal = Depends(require("document:create")),
                    db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """« Traduction magique » : the document translated into a new Word document (English, German, French,
    Arabic or Chinese), next to the original. Ready at once when this version was already translated."""
    from app.workers.celery_app import enqueue_processing, translate_document_task

    doc = db.scalar(select(Document).where(Document.tenant_id == p.tenant_id, Document.id == document_id,
                                           Document.deleted_at.is_(None), doc_access.condition(db)))
    if doc is None:
        raise NotFound("Document not found")
    out = ts.magic(db, doc, body.language, p.user.id)
    p.audit(db, "document.magic_translation", resource_type="document", resource_id=doc.id,
            details={"language": body.language, "status": out["status"], "result": out["document_id"]})
    db.commit()
    if out["status"] == "queued":
        translate_document_task.delay(str(p.tenant_id), str(doc.id), [body.language], str(p.user.id))
    elif out["created"]:
        enqueue_processing(p.tenant_id, uuid.UUID(out["document_id"]))
    return {**out, "language": body.language, "label": ts.LANGUAGES[body.language]}


@router.get("/translation/magic-languages")
def magic_languages(_: Principal = Depends(require("document:read"))) -> dict[str, str]:
    return ts.MAGIC_LANGUAGES
