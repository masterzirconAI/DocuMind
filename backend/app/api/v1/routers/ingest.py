"""Ingestion API — feed the GED from other software (ERP, CRM, scanners, scripts), in the manner of M-Files.

Everything is addressed by business codes rather than internal ids: document type code, folder path, référentiel code
and reference. Authenticate with an API key (``Authorization: Bearer dmk_…``, created in Intégrations → Clés API); the key
acts with its creator's rights limited to the key's scopes. Documents are then OCR'd, classified when no type is given,
and indexed by the usual pipeline.

* ``GET  /ingest/schema``               document types (fields), référentiels (fields): what can be sent
* ``POST /ingest/references``           create or update référentiel entries by reference (up to 500 per call)
* ``POST /ingest/documents``            one file + type + metadata + references (+ folder path, tags) in one call
* ``GET  /ingest/documents/{ref}``      state (version, check-out) and version history — ref = id or external_id
* ``POST /ingest/documents/{ref}/checkout`` / ``checkin`` (optional file → new version) / ``versions``
"""
from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.database.session import get_db
from app.models import BusinessObject, DocumentType, ObjectStatus, ObjectType
from app.security.context import Principal, require
from app.services import document_service, object_service

router = APIRouter(prefix="/ingest", tags=["Ingestion API"])
MAX_REFS = 500


def _type(db: Session, tenant_id: uuid.UUID, code: str) -> DocumentType:
    from app.security.service_scope import visible_in_service

    t = db.scalar(select(DocumentType).where(DocumentType.tenant_id == tenant_id, DocumentType.code == code,
                                             DocumentType.is_active.is_(True), visible_in_service(db, DocumentType)))
    if t is None:
        raise NotFound(f"Type de document « {code} » inconnu", code="unknown_document_type")
    return t


def _otype(db: Session, tenant_id: uuid.UUID, code: str) -> ObjectType:
    t = object_service.object_type_by_code(db, tenant_id, code)
    if t is None or not t.is_active:
        raise NotFound(f"Référentiel « {code} » inconnu", code="unknown_object_type")
    return t


@router.get("/schema")
def schema(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """What the API accepts: document types and référentiels of the organisation, with their fields."""
    from app.security.service_scope import visible_in_service

    def fields(fs) -> list[dict[str, Any]]:  # noqa: ANN001
        return [{"name": f.technical_name, "label": f.display_name, "type": f.data_type.value, "required": f.required,
                 "values": f.allowed_values, "references": (f.validation_rules or {}).get("object_type_code")} for f in fs]
    types = db.scalars(select(DocumentType).where(DocumentType.tenant_id == p.tenant_id, DocumentType.is_active.is_(True),
                                                  visible_in_service(db, DocumentType)).order_by(DocumentType.code)).all()
    objs = db.scalars(select(ObjectType).where(ObjectType.tenant_id == p.tenant_id, ObjectType.is_active.is_(True),
                                               visible_in_service(db, ObjectType)).order_by(ObjectType.code)).all()
    return {"document_types": [{"code": t.code, "name": t.name, "fields": fields(t.fields)} for t in types],
            "reference_types": [{"code": o.code, "name": o.name, "fields": fields(o.fields)} for o in objs]}


class RefItem(BaseModel):
    reference: str = Field(min_length=1, max_length=120, description="Business key, unique within the référentiel")
    name: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=2000)
    attributes: dict[str, Any] = Field(default_factory=dict)
    archived: bool = False


class RefsIn(BaseModel):
    type: str = Field(min_length=1, max_length=60, description="Référentiel code, e.g. fournisseur")
    items: list[RefItem] = Field(min_length=1, max_length=MAX_REFS)


def _upsert_ref(db: Session, p: Principal, otype: ObjectType, item: RefItem) -> tuple[BusinessObject, str]:
    existing = db.scalar(select(BusinessObject).where(BusinessObject.tenant_id == p.tenant_id, BusinessObject.object_type_id == otype.id,
                                                      BusinessObject.code == item.reference.strip()))
    obj = object_service.save_object(db, p.tenant_id, p.user.id, object_id=existing.id if existing else None, object_type_id=otype.id,
                                     code=item.reference, name=item.name, description=item.description,
                                     status=ObjectStatus.archived if item.archived else ObjectStatus.active,
                                     attributes={**(existing.attributes if existing else {}), **item.attributes})
    return obj, "updated" if existing else "created"


@router.post("/references")
def upsert_references(body: RefsIn, p: Principal = Depends(require("business_object:create", "business_object:update")),
                      db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Create or update référentiel entries, matched by reference. Every item is checked before anything is saved."""
    otype = _otype(db, p.tenant_id, body.type)
    results, errors = [], []
    for i, item in enumerate(body.items):
        try:
            with db.begin_nested():
                obj, action = _upsert_ref(db, p, otype, item)
            results.append({"reference": obj.code, "id": str(obj.id), "action": action})
        except Exception as exc:  # noqa: BLE001 — report the item and go on
            errors.append({"index": i, "reference": item.reference, "error": getattr(exc, "message", str(exc))[:300]})
    p.audit(db, "ingest.references", resource_type="object_type", resource_id=otype.id,
            details={"created": sum(r["action"] == "created" for r in results), "updated": sum(r["action"] == "updated" for r in results),
                     "errors": len(errors)})
    return {"type": otype.code, "results": results, "errors": errors}


def _folder(db: Session, p: Principal, path: str | None) -> uuid.UUID | None:
    if not path or not path.strip("/ "):
        return None
    from app.models import Folder
    from app.services.structure_builder import _ensure_folder

    clean = "/".join(s.strip() for s in path.replace("\\", "/").split("/") if s.strip())
    _ensure_folder(db, p.tenant_id, p.service_id, clean, p.user.id)
    parent = None
    from sqlalchemy import func

    for seg in clean.split("/"):
        parent = db.scalar(select(Folder.id).where(Folder.tenant_id == p.tenant_id, Folder.deleted_at.is_(None),
                                                   (Folder.parent_id == parent) if parent else Folder.parent_id.is_(None),
                                                   func.lower(Folder.name) == seg.lower()))
    return parent


@router.post("/documents", status_code=201)
def ingest_document(
    file: UploadFile = File(...),
    type: str | None = Form(default=None, description="Document type code; omitted → the AI classifies the document"),
    title: str | None = Form(default=None, max_length=500),
    folder: str | None = Form(default=None, max_length=1000, description="Folder path, created if missing: « Comptabilité/Factures »"),
    metadata: str | None = Form(default=None, description='JSON object {field_name: value}'),
    references: str | None = Form(default=None, description='JSON list [{"type": "fournisseur", "reference": "F001", "name": "Atlas", "role": "related"}]'),
    tags: str | None = Form(default=None, description="Comma-separated tags"),
    external_id: str | None = Form(default=None, max_length=200, description="Your identifier, stored as the tag ext:<id>"),
    p: Principal = Depends(require("document:create")), db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    """One call: the file, its type, its metadata and the référentiel entries it relates to. A reference that does not exist
    yet is created when a name is given (needs the right to create entries), otherwise the call is refused."""
    try:
        meta = json.loads(metadata) if metadata else {}
        refs = json.loads(references) if references else []
    except json.JSONDecodeError as exc:
        raise ValidationFailed(f"JSON invalide : {exc.msg}", code="invalid_json") from exc
    if not isinstance(meta, dict) or not isinstance(refs, list) or len(refs) > 50:
        raise ValidationFailed("metadata doit être un objet JSON, references une liste (50 au plus)")
    dtype = _type(db, p.tenant_id, type) if type else None
    if meta and dtype is None:
        raise ValidationFailed("Indiquez le type de document pour envoyer des métadonnées", code="type_required")
    if dtype is not None:
        known = {f.technical_name for f in dtype.fields}
        unknown = sorted(set(meta) - known)
        if unknown:
            raise ValidationFailed(f"Champs inconnus pour « {dtype.code} » : {', '.join(unknown)}", code="unknown_fields", details={"fields": unknown})
    # resolve the references first: nothing is created if one is wrong
    resolved: list[tuple[uuid.UUID, str]] = []
    for r in refs:
        if not isinstance(r, dict) or not r.get("type") or not r.get("reference"):
            raise ValidationFailed('Chaque référence : {"type": "<référentiel>", "reference": "<code>"}', code="invalid_reference")
        otype = _otype(db, p.tenant_id, str(r["type"]))
        obj = db.scalar(select(BusinessObject).where(BusinessObject.tenant_id == p.tenant_id, BusinessObject.object_type_id == otype.id,
                                                     BusinessObject.code == str(r["reference"]).strip()))
        if obj is None:
            if not r.get("name"):
                raise NotFound(f"Référence « {r['reference']} » absente du référentiel « {otype.code} » (donnez un nom pour la créer)",
                               code="unknown_reference")
            if "business_object:create" not in p.permissions:
                raise ValidationFailed("Créer une fiche de référentiel demande le droit business_object:create", code="object_create_denied")
            obj, _ = _upsert_ref(db, p, otype, RefItem(reference=str(r["reference"]), name=str(r["name"]),
                                                      attributes=r.get("attributes") if isinstance(r.get("attributes"), dict) else {}))
        resolved.append((obj.id, str(r.get("role") or "related")[:40]))
    tag_list = [t.strip() for t in (tags or "").split(",") if t.strip()] + ([f"ext:{external_id.strip()}"] if external_id else [])
    outcome = document_service.upload_document(db, tenant_id=p.tenant_id, user_id=p.user.id, stream=file.file, filename=file.filename or "document",
                                               folder_id=_folder(db, p, folder), document_type_id=dtype.id if dtype else None, title=title, tags=tag_list)
    doc = outcome.document
    if meta:
        document_service.set_metadata(db, p.tenant_id, doc.id, p.user.id, {k: v for k, v in meta.items()}, [], can_validate=False)
    for oid, role in resolved:
        object_service.link(db, p.tenant_id, doc.id, oid, role, p.user.id)
    p.audit(db, "document.uploaded", resource_type="document", resource_id=doc.id,
            details={"file": doc.original_file_name, "via": "ingest_api", "type": dtype.code if dtype else None, "references": len(resolved),
                     "duplicate_of": str(outcome.duplicate_of.id) if outcome.duplicate_of else None})
    from app.services.event_rules import dispatch
    from app.services.webhook_service import document_payload, emit
    from app.workers.celery_app import enqueue_processing

    emit(db, p.tenant_id, "document.uploaded", document_payload(doc))
    dispatch(db, p.tenant_id, "document.created", doc)
    db.commit()
    enqueue_processing(p.tenant_id, doc.id)
    return {"id": str(doc.id), "title": doc.title, "type": dtype.code if dtype else None, "status": doc.status.value, "sha256": doc.sha256,
            "folder_id": str(doc.folder_id) if doc.folder_id else None, "duplicate_of": str(outcome.duplicate_of.id) if outcome.duplicate_of else None,
            "references": [{"id": str(o), "role": r} for o, r in resolved], "metadata": meta, "link": f"/documents/{doc.id}"}


# --------------------------------------------------------------------------- check-out / check-in / versions
def _doc(db: Session, p: Principal, ref: str):  # noqa: ANN202
    """A document by its id, or by your external_id (tag ext:<id>)."""
    from app.models import Document, DocumentTag
    from app.repositories.base import get_owned

    try:
        return get_owned(db, Document, p.tenant_id, uuid.UUID(ref), label="Document")
    except ValueError:
        pass
    doc_id = db.scalar(select(DocumentTag.document_id).join(Document, Document.id == DocumentTag.document_id).where(
        DocumentTag.tenant_id == p.tenant_id, DocumentTag.tag == f"ext:{ref.strip()}".lower()[:80], Document.deleted_at.is_(None)))
    if doc_id is None:
        raise NotFound(f"Aucun document avec l'identifiant « {ref} »", code="document_not_found")
    return get_owned(db, Document, p.tenant_id, doc_id, label="Document")


def _state(db: Session, doc) -> dict[str, Any]:  # noqa: ANN001
    from app.services import checkout_service

    names = document_service.user_names(db, [doc.checked_out_by])
    hours = checkout_service.alert_hours(db, doc.tenant_id)
    return {"id": str(doc.id), "title": doc.title, "status": doc.status.value, "version": doc.current_version, "sha256": doc.sha256,
            "checked_out": doc.checked_out_by is not None,
            "checked_out_by": names.get(doc.checked_out_by) if doc.checked_out_by else None,
            "checked_out_at": doc.checked_out_at.isoformat() if doc.checked_out_at else None,
            "checkout_overdue": checkout_service.is_overdue(doc, hours), "alert_hours": hours}


@router.get("/documents/{ref}")
def document_state(ref: str, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """State of a document (version, check-out) and its version history."""
    from app.models import DocumentVersion

    doc = _doc(db, p, ref)
    rows = db.scalars(select(DocumentVersion).where(DocumentVersion.tenant_id == p.tenant_id, DocumentVersion.document_id == doc.id)
                      .order_by(DocumentVersion.version_number.desc())).all()
    names = document_service.user_names(db, [v.author_id for v in rows])
    return {**_state(db, doc), "versions": [
        {"version": v.version_number, "file_name": v.file_name, "size": v.file_size, "sha256": v.sha256, "comment": v.comment,
         "author": names.get(v.author_id) if v.author_id else None, "created_at": v.created_at.isoformat()} for v in rows]}


@router.post("/documents/{ref}/checkout")
def checkout(ref: str, p: Principal = Depends(require("document:update")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Extract (lock) the document: nobody else can change it until it is checked in."""
    doc = document_service.checkout(db, p.tenant_id, _doc(db, p, ref).id, p.user.id)
    p.audit(db, "document.checked_out", resource_type="document", resource_id=doc.id, details={"via": "ingest_api"})
    return _state(db, doc)


@router.post("/documents/{ref}/checkin")
def checkin(ref: str, file: UploadFile | None = File(default=None, description="Modified file: becomes the new version"),
            comment: str | None = Form(default=None, max_length=1000),
            p: Principal = Depends(require("document:update")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Check the document back in, optionally with the modified file (new version)."""
    from app.api.v1.routers.documents import checkin_document

    doc = checkin_document(db, p, _doc(db, p, ref).id, file=file, comment=comment)
    return _state(db, doc)


@router.post("/documents/{ref}/versions", status_code=201)
def new_version(ref: str, file: UploadFile = File(...), comment: str | None = Form(default=None, max_length=1000),
                p: Principal = Depends(require("document:update")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Add a version without checking out (refused if someone else holds the check-out)."""
    from app.workers.celery_app import enqueue_processing

    doc = document_service.add_version(db, tenant_id=p.tenant_id, user_id=p.user.id, document_id=_doc(db, p, ref).id,
                                       stream=file.file, filename=file.filename or "document", comment=comment, change_reason=None)
    p.audit(db, "document.version_added", resource_type="document", resource_id=doc.id, details={"version": doc.current_version, "via": "ingest_api"})
    db.commit()
    enqueue_processing(p.tenant_id, doc.id)
    db.refresh(doc)
    return _state(db, doc)
