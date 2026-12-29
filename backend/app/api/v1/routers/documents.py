"""Document API: upload, explore, view, version, validate, trash."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, ValidationFailed
from app.core.logging import get_logger
from app.database.session import get_db
from app.models import Document, DocumentStatus, OcrPage, ProcessingJob, StepStatus
from app.repositories.base import get_owned
from app.schemas.common import Message, Page
from app.schemas.ged import (
    CopyRequest,
    DocumentDetail,
    DocumentOut,
    DocumentUpdate,
    JobOut,
    MetadataPatch,
    OcrPageOut,
    RelationIn,
    RelationOut,
    VersionOut,
)
from app.security.context import Principal, require
from app.services import document_service
from app.storage.providers import get_storage
from app.workers.celery_app import enqueue_processing

router = APIRouter(prefix="/documents", tags=["Documents"])
log = get_logger(__name__)


def _detail(db: Session, doc: Document) -> DocumentDetail:
    names = document_service.user_names(db, [doc.owner_id, doc.checked_out_by, doc.status_reason_by])
    base = DocumentOut.model_validate(doc).model_dump()
    return DocumentDetail(**base, metadata=document_service.metadata_view(db, doc),
                          owner_name=names.get(doc.owner_id) if doc.owner_id else None,
                          checked_out_by_name=names.get(doc.checked_out_by) if doc.checked_out_by else None,
                          status_reason_by_name=names.get(doc.status_reason_by) if doc.status_reason_by else None)


def _parse_csv(value: str | None) -> list[str]:
    return [v for v in (value or "").split(",") if v.strip()]


@router.get("", response_model=Page[DocumentOut])
def list_documents(
    p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function"),
    q: str | None = Query(default=None, max_length=300), folder_id: uuid.UUID | None = None,
    recursive: bool = False, document_type_id: uuid.UUID | None = None, status: DocumentStatus | None = None,
    tag: str | None = None, owner_id: uuid.UUID | None = None, created_from: datetime | None = None,
    created_to: datetime | None = None, trashed: bool = False, mine: bool = False,
    object_id: uuid.UUID | None = None, binder: str | None = Query(default=None, max_length=300),
    attention: bool = Query(default=False, description="Rejected (incl. in a workflow) or on hold"),
    on_hold: bool = Query(default=False, description="Put on hold with a reason"),
    checked_out: Literal["any", "overdue", "mine"] | None = Query(
        default=None, description="Extracted documents (check-out): any, past the alert delay (48 h by default), or by me"),
    meta: list[str] = Query(default=[], description="Metadata filters as technical_name:value"),
    sort: Literal["created_at", "updated_at", "title", "file_size", "status", "relevance"] = "created_at",
    order: Literal["asc", "desc"] = "desc", page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
) -> Page[DocumentOut]:
    metadata_filters = dict(m.split(":", 1) for m in meta if ":" in m)
    items, total = document_service.search_documents(
        db, p.tenant_id, page, page_size, q=q, folder_id=folder_id, recursive=recursive,
        document_type_id=document_type_id, status=status, tag=tag, owner_id=p.user.id if mine else owner_id,
        created_from=created_from, created_to=created_to, trashed=trashed, sort=sort, order=order,
        metadata_filters=metadata_filters, object_id=object_id, binder=binder, attention=attention, on_hold=on_hold,
        **_checkout_filter(db, p, checked_out),
    )
    return Page(items=[DocumentOut.model_validate(d) for d in items], total=total, page=page, page_size=page_size)


def _checkout_filter(db: Session, p: Principal, value: str | None) -> dict:
    from app.services import checkout_service

    if not value:
        return {}
    if value == "overdue":
        return {"checked_out_before": checkout_service.cutoff(checkout_service.alert_hours(db, p.tenant_id))}
    if value == "mine":
        return {"checked_out_by": p.user.id}
    return {"checked_out": True}


@router.post("", response_model=DocumentDetail, status_code=201)
def upload(
    file: UploadFile = File(...), folder_id: uuid.UUID | None = Form(default=None),
    document_type_id: uuid.UUID | None = Form(default=None), title: str | None = Form(default=None, max_length=500),
    tags: str | None = Form(default=None), p: Principal = Depends(require("document:create")),
    db: Session = Depends(get_db, scope="function"),
) -> DocumentDetail:
    outcome = document_service.upload_document(
        db, tenant_id=p.tenant_id, user_id=p.user.id, stream=file.file, filename=file.filename or "document",
        folder_id=folder_id, document_type_id=document_type_id, title=title, tags=_parse_csv(tags),
    )
    doc = outcome.document
    p.audit(db, "document.uploaded", resource_type="document", resource_id=doc.id,
            details={"file": doc.original_file_name, "size": doc.file_size, "sha256": doc.sha256,
                     "duplicate_of": str(outcome.duplicate_of.id) if outcome.duplicate_of else None})
    from app.services.webhook_service import document_payload, emit

    emit(db, p.tenant_id, "document.uploaded", document_payload(doc))
    from app.services.event_rules import dispatch

    dispatch(db, p.tenant_id, "document.created", doc)
    db.commit()  # the worker must see the committed row
    enqueue_processing(p.tenant_id, doc.id)
    db.refresh(doc)
    return _detail(db, doc)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                 db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    p.audit(db, "document.viewed", resource_type="document", resource_id=doc.id)
    from app.services.event_rules import dispatch

    dispatch(db, p.tenant_id, "document.opened", doc)
    return _detail(db, doc)


@router.patch("/{document_id}", response_model=DocumentDetail)
def update_document(document_id: uuid.UUID, body: DocumentUpdate, p: Principal = Depends(require("document:update")),
                    db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.update_document(db, p.tenant_id, document_id, **body.model_dump())
    p.audit(db, "document.updated", resource_type="document", resource_id=doc.id,
            details=body.model_dump(exclude_none=True, mode="json"))
    from app.services.event_rules import dispatch

    dispatch(db, p.tenant_id, "document.updated", doc)
    return _detail(db, doc)


@router.put("/{document_id}/metadata", response_model=DocumentDetail)
def update_metadata(document_id: uuid.UUID, body: MetadataPatch, p: Principal = Depends(require("metadata:update")),
                    db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.set_metadata(db, p.tenant_id, document_id, p.user.id, body.values, body.validate_fields,
                                        can_validate=p.can("metadata:validate"))
    p.audit(db, "document.metadata_updated", resource_type="document", resource_id=doc.id,
            details={"fields": sorted(body.values), "validated": body.validate_fields})
    from app.services.event_rules import dispatch

    if body.values:
        dispatch(db, p.tenant_id, "document.metadata_changed", doc)
    return _detail(db, doc)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=4000)
    follow_up_days: int | None = Field(default=None, ge=1, le=90)


@router.post("/{document_id}/reject", response_model=DocumentDetail)
def reject(document_id: uuid.UUID, body: ReasonIn, p: Principal = Depends(require("document:validate")),
           db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.reject_document(db, p.tenant_id, document_id, reason=body.reason, user_id=p.user.id)
    p.audit(db, "document.rejected", resource_type="document", resource_id=doc.id, details={"reason": doc.status_reason})
    return _detail(db, doc)


@router.post("/{document_id}/hold", response_model=DocumentDetail)
def hold(document_id: uuid.UUID, body: ReasonIn, p: Principal = Depends(require("document:update")),
         db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.hold_document(db, p.tenant_id, document_id, reason=body.reason, user_id=p.user.id,
                                         follow_up_days=body.follow_up_days)
    p.audit(db, "document.on_hold", resource_type="document", resource_id=doc.id, details={"reason": doc.status_reason})
    return _detail(db, doc)


@router.post("/{document_id}/release", response_model=DocumentDetail)
def release(document_id: uuid.UUID, p: Principal = Depends(require("document:update")),
            db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.release_document(db, p.tenant_id, document_id)
    p.audit(db, "document.released", resource_type="document", resource_id=doc.id)
    return _detail(db, doc)


@router.get("/{document_id}/download")
def download(document_id: uuid.UUID, version: int | None = None, inline: bool = False, original: bool = False,
             p: Principal = Depends(require("document:download")), db: Session = Depends(get_db, scope="function")) -> StreamingResponse:
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    if doc.scan_status == StepStatus.failed:
        raise Forbidden("This file was quarantined by the antivirus", code="quarantined")
    v = document_service.get_version(db, p.tenant_id, doc.id, version or doc.current_version)
    from app.services import protection_service

    rule = protection_service.rule_for(db, p.tenant_id, doc.document_type_id)
    if rule and original and not p.can("tenant_settings:administer"):
        raise Forbidden("Only an administrator can download the original of a protected document", code="protected")
    if rule and not original and (v.mime_type == "application/pdf" or v.mime_type.startswith("image/")):
        code = protection_service.new_code()
        data = b"".join(get_storage(doc.storage_provider).iter_chunks(v.storage_path))
        protected = protection_service.protect(data, v.mime_type, rule, code)
        p.audit(db, "document.downloaded" if not inline else "document.previewed", resource_type="document", resource_id=doc.id,
                details={"version": v.version_number, "protected": True, "fingerprint": f"{code:012x}"})
        db.commit()
        name = v.file_name.rsplit(".", 1)[0] + ".pdf"
        return StreamingResponse(iter([protected]), media_type="application/pdf", headers={
            "Content-Disposition": f"{'inline' if inline else 'attachment'}; filename*=UTF-8''{quote(name)}",
            "Content-Length": str(len(protected)), "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
            "X-Document-Protected": "1", "X-Document-Id": str(doc.id), "X-Document-Version": str(v.version_number)})
    p.audit(db, "document.downloaded" if not inline else "document.previewed", resource_type="document",
            resource_id=doc.id, details={"version": v.version_number, **({"original_of_protected": True} if rule else {})})
    if not inline:
        from app.services.event_rules import dispatch

        dispatch(db, p.tenant_id, "document.downloaded", doc)
    db.commit()
    storage = get_storage(doc.storage_provider)
    disposition = "inline" if inline else "attachment"
    return StreamingResponse(
        storage.iter_chunks(v.storage_path), media_type=v.mime_type,
        headers={"Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(v.file_name)}",
                 "Content-Length": str(v.file_size), "X-Content-Type-Options": "nosniff",
                 "Cache-Control": "private, no-store", "X-Document-Id": str(doc.id), "X-Document-Version": str(v.version_number)},
    )


def _previewable_version(db: Session, p: Principal, document_id: uuid.UUID, version: int | None):
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    if doc.scan_status == StepStatus.failed:
        raise Forbidden("This file was quarantined by the antivirus", code="quarantined")
    return doc, document_service.get_version(db, p.tenant_id, doc.id, version or doc.current_version)


@router.get("/{document_id}/preview")
def preview(document_id: uuid.UUID, version: int | None = None,
            p: Principal = Depends(require("document:download")), db: Session = Depends(get_db, scope="function")) -> dict:
    """Server-side rendering for TIFF, Word, Excel and PowerPoint (formats browsers cannot show)."""
    from app.services import preview_service

    doc, v = _previewable_version(db, p, document_id, version)
    data = preview_service.build(p.tenant_id, sha256=v.sha256, mime_type=v.mime_type,
                                 storage_provider=doc.storage_provider, storage_path=v.storage_path)
    p.audit(db, "document.previewed", resource_type="document", resource_id=doc.id,
            details={"version": v.version_number, "renderer": data.get("kind")})
    db.commit()
    return {**data, "version": v.version_number}


@router.get("/{document_id}/preview/pdf")
def preview_pdf(document_id: uuid.UUID, version: int | None = None,
                p: Principal = Depends(require("document:download")), db: Session = Depends(get_db, scope="function")):
    """Office / OpenDocument rendered as PDF by LibreOffice, for the viewer (read-only copy; the original is unchanged)."""
    from fastapi.responses import FileResponse

    from app.services import preview_service

    doc, v = _previewable_version(db, p, document_id, version)
    try:
        path = preview_service.pdf_path(p.tenant_id, v.sha256)
    except Exception:  # noqa: BLE001 — cache evicted or another instance: rebuild once
        preview_service.build(p.tenant_id, sha256=v.sha256, mime_type=v.mime_type,
                              storage_provider=doc.storage_provider, storage_path=v.storage_path)
        path = preview_service.pdf_path(p.tenant_id, v.sha256)
    return FileResponse(path, media_type="application/pdf", headers={
        "Content-Disposition": "inline", "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        "X-Document-Id": str(doc.id)})


@router.get("/{document_id}/preview/pages/{page}")
def preview_page(document_id: uuid.UUID, page: int, version: int | None = None,
                 p: Principal = Depends(require("document:download")), db: Session = Depends(get_db, scope="function")):
    from fastapi.responses import FileResponse

    from app.services import preview_service

    doc, v = _previewable_version(db, p, document_id, version)
    try:
        path = preview_service.page_path(p.tenant_id, v.sha256, page)
    except Exception:  # noqa: BLE001 — cache evicted or another instance: rebuild once
        preview_service.build(p.tenant_id, sha256=v.sha256, mime_type=v.mime_type,
                              storage_provider=doc.storage_provider, storage_path=v.storage_path)
        path = preview_service.page_path(p.tenant_id, v.sha256, page)
    return FileResponse(path, media_type="image/png",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/{document_id}/versions", response_model=list[VersionOut])
def versions(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
             db: Session = Depends(get_db, scope="function")) -> list:
    from app.models import DocumentVersion

    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    rows = list(db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == document_id,
                                                         DocumentVersion.tenant_id == p.tenant_id)
                           .order_by(DocumentVersion.version_number.desc())))
    names = document_service.user_names(db, [v.author_id for v in rows])
    return [VersionOut.model_validate(v).model_copy(update={
        "author_name": names.get(v.author_id) if v.author_id else None,
        "is_current": v.version_number == doc.current_version}) for v in rows]


@router.post("/{document_id}/versions/{number}/restore", response_model=DocumentDetail, status_code=201)
def restore_version(document_id: uuid.UUID, number: int, p: Principal = Depends(require("document:update")),
                    db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.restore_version(db, tenant_id=p.tenant_id, user_id=p.user.id, document_id=document_id,
                                           number=number)
    p.audit(db, "document.version_restored", resource_type="document", resource_id=doc.id,
            details={"from_version": number, "new_version": doc.current_version})
    db.commit()
    enqueue_processing(p.tenant_id, doc.id)
    db.refresh(doc)
    return _detail(db, doc)


@router.get("/{document_id}/versions/{number}/download-url")
def download_url(document_id: uuid.UUID, number: int, p: Principal = Depends(require("document:download")),
                 db: Session = Depends(get_db, scope="function")) -> dict:
    """Short-lived link for one version. Object stores that support it (Cloudflare R2) get a presigned URL valid
    5 minutes; others get the authenticated streaming endpoint. Authorisation is always decided here, from the
    verified document — never from an object key sent by the client."""
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    if doc.scan_status == StepStatus.failed:
        raise Forbidden("This file was quarantined by the antivirus", code="quarantined")
    v = document_service.get_version(db, p.tenant_id, doc.id, number)
    storage = get_storage(doc.storage_provider)
    from app.services import protection_service

    protected = protection_service.rule_for(db, p.tenant_id, doc.document_type_id) is not None
    url = storage.generate_presigned_download_url(v.storage_path, file_name=v.file_name, expires_in=300) \
        if storage.supports_presigned_urls and not protected else None  # protected copies are always made by the API
    p.audit(db, "document.download_link", resource_type="document", resource_id=doc.id,
            details={"version": number, "mode": "presigned" if url else "proxy"})
    db.commit()
    if url:
        return {"mode": "presigned", "url": url, "expires_in": 300}
    return {"mode": "proxy", "url": f"/api/v1/documents/{doc.id}/download?version={number}", "expires_in": None}


@router.post("/{document_id}/versions", response_model=DocumentDetail, status_code=201)
def new_version(document_id: uuid.UUID, file: UploadFile = File(...), comment: str | None = Form(default=None),
                change_reason: str | None = Form(default=None), p: Principal = Depends(require("document:update")),
                db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.add_version(db, tenant_id=p.tenant_id, user_id=p.user.id, document_id=document_id,
                                       stream=file.file, filename=file.filename or "document", comment=comment,
                                       change_reason=change_reason)
    p.audit(db, "document.version_added", resource_type="document", resource_id=doc.id,
            details={"version": doc.current_version, "comment": comment})
    db.commit()
    enqueue_processing(p.tenant_id, doc.id)
    db.refresh(doc)
    return _detail(db, doc)


@router.get("/{document_id}/pages", response_model=list[OcrPageOut])
def pages(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
          db: Session = Depends(get_db, scope="function")) -> list:
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    return list(db.scalars(select(OcrPage).where(OcrPage.document_id == doc.id, OcrPage.tenant_id == p.tenant_id,
                                                 OcrPage.version_number == doc.current_version)
                           .order_by(OcrPage.page_number)))


@router.get("/{document_id}/jobs", response_model=list[JobOut])
def jobs(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
         db: Session = Depends(get_db, scope="function")) -> list:
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    from app.workers.pipeline import STEPS

    rows = db.scalars(select(ProcessingJob).where(ProcessingJob.document_id == doc.id,
                                                  ProcessingJob.version_number == doc.current_version)).all()
    return sorted(rows, key=lambda j: STEPS.index(j.step) if j.step in STEPS else 99)


@router.get("/{document_id}/keywords")
def document_keywords(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                      db: Session = Depends(get_db, scope="function")) -> dict:
    """Tags and the most significant terms of the document's text (computed on demand)."""
    from app.services import keyword_service

    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    return {"tags": sorted(t.tag for t in doc.tags), "keywords": keyword_service.keywords(doc.content_text),
            "has_text": bool(doc.content_text)}


@router.post("/{document_id}/concatenate", response_model=DocumentDetail)
def concatenate(document_id: uuid.UUID, document_ids: str | None = Form(default=None, description="Comma-separated ids"),
                position: Literal["end", "start"] = Form(default="end"), comment: str | None = Form(default=None, max_length=1000),
                file: UploadFile | None = File(default=None), p: Principal = Depends(require("document:update")),
                db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    """Append other documents (or an uploaded file) to this one: the merged PDF becomes a new version."""
    from app.security import doc_access
    from app.services import merge_service

    try:
        ids = [uuid.UUID(x.strip()) for x in (document_ids or "").split(",") if x.strip()]
    except ValueError as exc:
        raise ValidationFailed("Identifiant de document invalide", code="invalid_id") from exc
    upload = (file.file, file.filename) if file is not None and file.filename else None
    doc = merge_service.concatenate(db, tenant_id=p.tenant_id, user_id=p.user.id, document_id=document_id, other_ids=ids,
                                    upload=upload, position=position, comment=comment, access=doc_access.condition(db))
    p.audit(db, "document.concatenated", resource_type="document", resource_id=doc.id,
            details={"sources": [str(i) for i in ids], "uploaded": upload[1] if upload else None, "position": position,
                     "version": doc.current_version})
    db.commit()
    enqueue_processing(p.tenant_id, doc.id)
    db.refresh(doc)
    return _detail(db, doc)


OCR_STEPS = ["text_extraction", "language", "indexing"]


@router.post("/{document_id}/ocr", response_model=Message)
def rerun_ocr(document_id: uuid.UUID, p: Principal = Depends(require("document:update")),
              db: Session = Depends(get_db, scope="function")) -> Message:
    """Re-run the OCR of the current version (text, language, index); progress is readable at /jobs."""
    from sqlalchemy import update

    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    if doc.ocr_status == StepStatus.running:
        raise Conflict("L'océrisation de ce document est déjà en cours", code="ocr_running")
    if doc.checked_out_by and doc.checked_out_by != p.user.id:
        raise Conflict("Document extrait par un autre utilisateur", code="checked_out")
    db.execute(update(ProcessingJob).where(ProcessingJob.document_id == doc.id, ProcessingJob.version_number == doc.current_version,
                                           ProcessingJob.step.in_(OCR_STEPS)).values(status=StepStatus.pending, error=None))
    doc.ocr_status = StepStatus.pending
    p.audit(db, "document.ocr_requested", resource_type="document", resource_id=doc.id, details={"version": doc.current_version})
    db.commit()
    enqueue_processing(p.tenant_id, doc.id, force=True, priority=True, only_steps=OCR_STEPS)
    return Message(message="OCR relancé")


@router.post("/{document_id}/reprocess", response_model=Message)
def reprocess(document_id: uuid.UUID, p: Principal = Depends(require("processing:administer")),
              db: Session = Depends(get_db, scope="function")) -> Message:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    p.audit(db, "document.reprocess_requested", resource_type="document", resource_id=doc.id)
    db.commit()
    enqueue_processing(p.tenant_id, doc.id, force=True, priority=True)
    return Message(message="Processing re-queued")


@router.post("/{document_id}/checkout", response_model=DocumentDetail)
def checkout(document_id: uuid.UUID, p: Principal = Depends(require("document:update")),
             db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.checkout(db, p.tenant_id, document_id, p.user.id)
    p.audit(db, "document.checked_out", resource_type="document", resource_id=doc.id)
    return _detail(db, doc)


@router.post("/{document_id}/checkin", response_model=DocumentDetail)
def checkin(document_id: uuid.UUID, force: bool = False, file: UploadFile | None = File(default=None),
            comment: str | None = Form(default=None, max_length=1000),
            p: Principal = Depends(require("document:update")),
            db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    """Release the lock. Optionally send the modified file at the same time: it becomes a new version first."""
    if force and not p.can("tenant_settings:administer"):
        raise Forbidden("Force check-in requires administrator rights")
    doc = checkin_document(db, p, document_id, force=force, file=file, comment=comment)
    return _detail(db, doc)


def checkin_document(db: Session, p: Principal, document_id: uuid.UUID, *, force: bool = False,
                     file: UploadFile | None = None, comment: str | None = None) -> Document:
    current = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    new_version = None
    if file is not None and file.filename:
        if current.checked_out_by and current.checked_out_by != p.user.id:
            raise Conflict("Seule la personne qui a extrait le document peut déposer sa nouvelle version", code="checked_out")
        doc = document_service.add_version(db, tenant_id=p.tenant_id, user_id=p.user.id, document_id=document_id,
                                           stream=file.file, filename=file.filename, comment=comment or "Réintégration (check-in)",
                                           change_reason="checkin")
        new_version = doc.current_version
        p.audit(db, "document.version_added", resource_type="document", resource_id=doc.id,
                details={"version": new_version, "comment": comment, "via": "checkin"})
    held = current.checked_out_at
    doc = document_service.checkin(db, p.tenant_id, document_id, p.user.id, force=force)
    p.audit(db, "document.checked_in", resource_type="document", resource_id=doc.id,
            details={"force": force, "new_version": new_version,
                     "held_hours": int((datetime.now(UTC) - held).total_seconds() // 3600) if held else None})
    if new_version:
        db.commit()
        enqueue_processing(p.tenant_id, doc.id)
        db.refresh(doc)
    return doc


@router.post("/{document_id}/copy", response_model=DocumentDetail, status_code=201)
def copy(document_id: uuid.UUID, body: CopyRequest, p: Principal = Depends(require("document:create", "document:read")),
         db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.copy_document(db, p.tenant_id, document_id, p.user.id, body.folder_id)
    p.audit(db, "document.copied", resource_type="document", resource_id=doc.id, details={"source": str(document_id)})
    return _detail(db, doc)


@router.delete("/{document_id}", response_model=Message)
def trash(document_id: uuid.UUID, p: Principal = Depends(require("document:delete")),
          db: Session = Depends(get_db, scope="function")) -> Message:
    from app.services.event_rules import dispatch

    doc = document_service.trash(db, p.tenant_id, document_id, p.user.id)
    dispatch(db, p.tenant_id, "document.deleted", doc)
    p.audit(db, "document.trashed", resource_type="document", resource_id=document_id)
    return Message(message="Document moved to the trash")


@router.get("/trash/settings")
def trash_settings(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict:
    """How long a deleted document stays restorable (two months at least)."""
    return {"retention_days": document_service.trash_retention_days(db, p.tenant_id), "minimum_days": document_service.TRASH_MIN_DAYS}


@router.post("/{document_id}/restore", response_model=DocumentDetail)
def restore(document_id: uuid.UUID, p: Principal = Depends(require("document:delete")),
            db: Session = Depends(get_db, scope="function")) -> DocumentDetail:
    doc = document_service.restore(db, p.tenant_id, document_id)
    p.audit(db, "document.restored", resource_type="document", resource_id=doc.id)
    return _detail(db, doc)


@router.delete("/{document_id}/purge", response_model=Message)
def purge(document_id: uuid.UUID, p: Principal = Depends(require("document:delete", "tenant_settings:administer")),
          db: Session = Depends(get_db, scope="function")) -> Message:
    doc = get_owned(db, Document, p.tenant_id, document_id, include_deleted=True, label="Document")
    provider = doc.storage_provider
    keys = document_service.purge(db, p.tenant_id, document_id)
    p.audit(db, "document.purged", resource_type="document", resource_id=document_id, details={"objects": len(keys)})
    db.commit()
    storage = get_storage(provider)
    for key in keys:
        try:
            storage.delete(key)
        except Exception:  # noqa: BLE001 — orphan objects are reconciled by a maintenance job
            log.warning("purge_object_delete_failed", extra={"key": key})
    return Message(message="Document permanently deleted")


@router.get("/{document_id}/relations", response_model=list[RelationOut])
def relations(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
              db: Session = Depends(get_db, scope="function")) -> list[RelationOut]:
    return [RelationOut(id=r.id, relation_type=r.relation_type, direction=d, document=DocumentOut.model_validate(o))
            for r, d, o in document_service.list_relations(db, p.tenant_id, document_id)]


@router.post("/{document_id}/relations", response_model=Message, status_code=201)
def add_relation(document_id: uuid.UUID, body: RelationIn, p: Principal = Depends(require("document:update")),
                 db: Session = Depends(get_db, scope="function")) -> Message:
    rel = document_service.add_relation(db, p.tenant_id, document_id, body.target_document_id, body.relation_type,
                                        p.user.id)
    p.audit(db, "document.relation_added", resource_type="document", resource_id=document_id,
            details={"target": str(body.target_document_id), "type": body.relation_type, "relation_id": str(rel.id)})
    return Message(message="Relation created")


@router.get("/binders/list", tags=["Documents"])
def binders(document_type_id: uuid.UUID | None = None, p: Principal = Depends(require("document:read")),
            db: Session = Depends(get_db, scope="function")) -> list[dict]:
    """Binders (classeurs) built by the document types' naming rules, with their document counts."""
    from sqlalchemy import func

    from app.models import DocumentType
    from app.security.doc_access import condition

    stmt = (select(Document.binder, DocumentType.name, func.count())
            .join(DocumentType, DocumentType.id == Document.document_type_id)
            .where(Document.tenant_id == p.tenant_id, Document.deleted_at.is_(None), Document.binder.is_not(None),
                   condition(db))
            .group_by(Document.binder, DocumentType.name).order_by(Document.binder))
    if document_type_id:
        stmt = stmt.where(Document.document_type_id == document_type_id)
    return [{"binder": b, "document_type": t, "count": c} for b, t, c in db.execute(stmt)]


# ------------------------------------------------------------------ smart upload: duplicates, metadata discovery
class DuplicatesIn(BaseModel):
    hashes: list[str] = Field(default_factory=list, max_length=200)


@router.post("/duplicates")
def find_duplicates(body: DuplicatesIn, p: Principal = Depends(require("document:create")),
                    db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Before uploading: which of these files (SHA-256 computed in the browser) already exist in the organisation?
    Documents the user may not open are reported only as « exists », without details."""
    from sqlalchemy import select as _select

    from app.security import doc_access

    wanted = {h.lower() for h in body.hashes if len(h) == 64}
    out: dict[str, Any] = {}
    if not wanted:
        return out
    rows = db.scalars(_select(Document).where(Document.tenant_id == p.tenant_id, Document.deleted_at.is_(None),
                                              Document.sha256.in_(wanted)).order_by(Document.created_at)).all()
    visible = {d.id for d in db.scalars(_select(Document).where(Document.id.in_([r.id for r in rows]), doc_access.condition(db)))} if rows else set()
    for d in rows:
        entry = out.setdefault(d.sha256, {"visible": [], "hidden": 0})
        if d.id in visible:
            entry["visible"].append({"id": str(d.id), "title": d.title, "created_at": d.created_at.isoformat(),
                                     "type": d.document_type.name if d.document_type else None, "status": d.status.value})
        else:
            entry["hidden"] += 1
    return out


@router.get("/{document_id}/metadata-discovery")
def metadata_discovery(document_id: uuid.UUID, refresh: bool = False, p: Principal = Depends(require("document:read")),
                       db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Every « label : value » found after OCR, compared with the fields configured for the document type."""
    from sqlalchemy import select as _select

    from app.models import ProcessingJob
    from app.services import metadata_discovery as md

    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    out = md.discover(db, doc, user_id=p.user.id, refresh=refresh)
    job = db.scalar(_select(ProcessingJob).where(ProcessingJob.document_id == doc.id, ProcessingJob.step == "text_extraction",
                                                 ProcessingJob.version_number == doc.current_version))
    out["checksums"] = {"file_sha256": doc.sha256, "content_sha256": (job.result or {}).get("content_sha256") if job else None,
                        "duplicate_of_id": str(doc.duplicate_of_id) if doc.duplicate_of_id else None}
    out["can_import"] = p.can("document_type:update") and doc.document_type is not None
    db.commit()
    return out


class DiscoveryImportIn(BaseModel):
    fields: list[str] | None = Field(default=None, max_length=100)  # None = all the missing ones


@router.post("/{document_id}/metadata-discovery/import")
def metadata_discovery_import(document_id: uuid.UUID, body: DiscoveryImportIn, p: Principal = Depends(require("document:update")),
                              db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import metadata_discovery as md

    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    out = md.import_fields(db, doc, p, body.fields)
    p.audit(db, "document_type.fields_discovered", resource_type="document_type", resource_id=doc.document_type_id,
            details={"document_id": str(doc.id), "added": out["added"]})
    db.commit()
    return out


# ------------------------------------------------------------------ spreadsheets: understand the rows and where they belong
@router.get("/{document_id}/spreadsheet-analysis")
def spreadsheet_analysis(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                         db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import spreadsheet_service

    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    return spreadsheet_service.analyse(db, doc)


class SpreadsheetImportIn(BaseModel):
    sheet: str = Field(min_length=1, max_length=200)
    object_type_id: uuid.UUID
    mapping: dict[str, str] = Field(default_factory=dict)  # column → code | name | <technical_name>
    link: bool = True
    update_existing: bool = False


@router.post("/{document_id}/spreadsheet-import")
def spreadsheet_import(document_id: uuid.UUID, body: SpreadsheetImportIn, p: Principal = Depends(require("document:read")),
                       db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.services import spreadsheet_service

    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    out = spreadsheet_service.import_rows(db, doc, p, sheet=body.sheet, object_type_id=body.object_type_id, mapping=body.mapping,
                                          link=body.link, update_existing=body.update_existing)
    p.audit(db, "document.spreadsheet_imported", resource_type="document", resource_id=doc.id,
            details={"sheet": body.sheet, "object_type_id": str(body.object_type_id), **{k: v for k, v in out.items() if k != "errors"}})
    db.commit()
    return out
