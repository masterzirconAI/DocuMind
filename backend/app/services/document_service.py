"""Document lifecycle: upload, versions, metadata, check-in/out, trash, relations, search."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, NotFound, QuotaExceeded, ValidationFailed
from app.models import (
    Document,
    DocumentMetadataValue,
    DocumentRelation,
    DocumentStatus,
    DocumentTag,
    DocumentType,
    DocumentVersion,
    Folder,
    MetadataDataType,
    StepStatus,
    User,
)
from app.repositories.base import get_owned, paginate
from app.services import metadata_service, tenant_service
from app.services.storage_ops import tracked_put
from app.storage.providers import get_storage, key_for, storage_for_new_document
from app.utils.files import inspect_upload

SORTABLE = {
    "created_at": Document.created_at,
    "updated_at": Document.updated_at,
    "title": func.lower(Document.title),
    "file_size": Document.file_size,
    "status": Document.status,
}


@dataclass
class UploadOutcome:
    document: Document
    duplicate_of: Document | None


def _check_storage_quota(db: Session, tenant_id: uuid.UUID, incoming: int) -> None:
    limit = tenant_service.get_quota(db, tenant_id, "storage_bytes")
    if limit is None:
        return
    usage = tenant_service.tenant_usage(db, tenant_id)
    used = usage["storage_bytes"]
    if used + incoming > limit:
        raise QuotaExceeded("Storage quota exceeded for this organisation",
                            details={"used": used, "limit": limit, "incoming": incoming})
    max_docs = tenant_service.get_quota(db, tenant_id, "documents")  # set for demos
    if max_docs is not None and usage["documents"] >= max_docs:
        raise QuotaExceeded(f"Limite de la démo atteinte : {max_docs} documents au plus",
                            details={"documents": usage["documents"], "limit": max_docs})


def _normalise_tags(tags: list[str]) -> list[str]:
    out = []
    for t in tags:
        tag = t.strip().lower()[:80]
        if tag and tag not in out:
            out.append(tag)
    return out


def upload_document(
    db: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID, stream: BinaryIO, filename: str,
    folder_id: uuid.UUID | None, document_type_id: uuid.UUID | None, title: str | None, tags: list[str],
) -> UploadOutcome:
    if folder_id:
        get_owned(db, Folder, tenant_id, folder_id, label="Folder")
    if document_type_id:
        get_owned(db, DocumentType, tenant_id, document_type_id, label="Document type")
    inspected = inspect_upload(stream, filename)
    try:
        _check_storage_quota(db, tenant_id, inspected.size)
        service_id = db.info.get("service_id")
        duplicate_scope = Document.service_id.is_(None) if service_id is None else or_(
            Document.service_id.is_(None), Document.service_id == service_id
        )
        duplicate = db.scalar(
            select(Document).where(Document.tenant_id == tenant_id, Document.sha256 == inspected.sha256,
                                   Document.deleted_at.is_(None), duplicate_scope)
            .order_by(Document.created_at).limit(1)
        )
        if duplicate is not None:
            from app.services.ai_service import get_setting

            if get_setting(db, tenant_id, "documents.duplicate_policy", "warn") == "reject":
                raise Conflict("This file is already in the GED (same SHA-256 checksum)", code="duplicate_document",
                               details={"existing_id": str(duplicate.id), "title": duplicate.title,
                                        "sha256": inspected.sha256})
        doc_id = uuid.uuid4()
        storage = storage_for_new_document(tenant_id)
        key = key_for(storage, tenant_id=tenant_id, service_id=service_id, document_id=doc_id, version=1,
                      sha256=inspected.sha256, extension=inspected.extension)
        with open(inspected.path, "rb") as fh:
            tracked_put(storage, tenant_id=tenant_id, key=key, data=fh, content_type=inspected.mime_type,
                        sha256=inspected.sha256, size=inspected.size, document_id=doc_id, version=1)
    finally:
        Path(inspected.path).unlink(missing_ok=True)

    doc = Document(
        id=doc_id, tenant_id=tenant_id, folder_id=folder_id, document_type_id=document_type_id,
        title=(title or Path(inspected.safe_name).stem)[:500], file_name=inspected.safe_name,
        original_file_name=inspected.safe_name, mime_type=inspected.mime_type, extension=inspected.extension,
        file_size=inspected.size, sha256=inspected.sha256, storage_provider=storage.name, storage_path=key,
        current_version=1, owner_id=user_id, status=DocumentStatus.uploaded,
        service_id=db.info.get("service_id"),
        duplicate_of_id=duplicate.id if duplicate else None,
        classification_status=StepStatus.completed if document_type_id else StepStatus.pending,
    )
    for tag in _normalise_tags(tags):
        doc.tags.append(DocumentTag(tenant_id=tenant_id, tag=tag))
    db.add(doc)
    db.add(DocumentVersion(
        tenant_id=tenant_id, document_id=doc_id, version_number=1, author_id=user_id, comment="Initial upload",
        file_name=inspected.safe_name, mime_type=inspected.mime_type, file_size=inspected.size,
        sha256=inspected.sha256, storage_path=key,
    ))
    db.flush()
    if document_type_id:
        _apply_defaults(db, doc)
        from app.services.retention_service import compute

        db.refresh(doc, ["document_type"])
        compute(db, doc)
        db.flush()
    return UploadOutcome(document=doc, duplicate_of=duplicate)


def add_version(
    db: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID, document_id: uuid.UUID, stream: BinaryIO,
    filename: str, comment: str | None, change_reason: str | None,
) -> Document:
    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    if doc.checked_out_by and doc.checked_out_by != user_id:
        raise Conflict("Document is checked out by another user", code="checked_out")
    inspected = inspect_upload(stream, filename)
    try:
        _check_storage_quota(db, tenant_id, inspected.size)
        # Serialise concurrent uploads on the same document: the next number is computed under a row lock.
        db.execute(select(Document.id).where(Document.id == doc.id).with_for_update())
        db.refresh(doc, ["current_version"])
        last = db.scalar(select(func.max(DocumentVersion.version_number)).where(DocumentVersion.document_id == doc.id))
        version = max(doc.current_version, last or 0) + 1
        storage = get_storage(doc.storage_provider)
        key = key_for(storage, tenant_id=tenant_id, service_id=doc.service_id, document_id=doc.id, version=version,
                      sha256=inspected.sha256, extension=inspected.extension)
        with open(inspected.path, "rb") as fh:
            tracked_put(storage, tenant_id=tenant_id, key=key, data=fh, content_type=inspected.mime_type,
                        sha256=inspected.sha256, size=inspected.size, document_id=doc.id, version=version)
    finally:
        Path(inspected.path).unlink(missing_ok=True)
    db.add(DocumentVersion(
        tenant_id=tenant_id, document_id=doc.id, version_number=version, author_id=user_id, comment=comment,
        change_reason=change_reason, file_name=inspected.safe_name, mime_type=inspected.mime_type,
        file_size=inspected.size, sha256=inspected.sha256, storage_path=key,
    ))
    doc.current_version = version
    doc.file_name = inspected.safe_name
    doc.mime_type = inspected.mime_type
    doc.extension = inspected.extension
    doc.file_size = inspected.size
    doc.sha256 = inspected.sha256
    doc.storage_path = key
    doc.status = DocumentStatus.uploaded
    doc.ocr_status = doc.scan_status = doc.ai_status = StepStatus.pending
    doc.content_text = None
    doc.page_count = None
    db.flush()
    return doc


def _apply_defaults(db: Session, doc: Document) -> None:
    if doc.document_type is None and doc.document_type_id:
        db.refresh(doc, ["document_type"])
    if doc.document_type is None:
        return
    existing = {v.definition_id for v in db.scalars(
        select(DocumentMetadataValue).where(DocumentMetadataValue.document_id == doc.id))}
    for field in doc.document_type.fields:
        if field.default_value is not None and field.id not in existing:
            db.add(DocumentMetadataValue(tenant_id=doc.tenant_id, document_id=doc.id, definition_id=field.id,
                                         value=field.default_value, source="default"))
    db.flush()


# ---------------------------------------------------------------- queries
def build_search(
    tenant_id: uuid.UUID, *, q: str | None, folder_id: uuid.UUID | None, recursive_folder_ids: set[uuid.UUID] | None,
    document_type_id: uuid.UUID | None, status: DocumentStatus | None, tag: str | None, owner_id: uuid.UUID | None,
    created_from: datetime | None, created_to: datetime | None, trashed: bool, sort: str, order: str,
    metadata_filters: dict[str, str] | None = None, object_id: uuid.UUID | None = None,
    access: Any = None, binder: str | None = None, attention: bool = False, on_hold: bool = False,
    service_id: uuid.UUID | None = None, checked_out: bool = False, checked_out_before: datetime | None = None,
    checked_out_by: uuid.UUID | None = None,
) -> Select:
    stmt = select(Document).where(Document.tenant_id == tenant_id)
    if service_id is None:
        stmt = stmt.where(Document.service_id.is_(None))
    else:
        stmt = stmt.where(or_(Document.service_id.is_(None), Document.service_id == service_id))
    if access is not None:
        stmt = stmt.where(access)  # access matrix by document type
    if object_id:
        from app.models import DocumentObjectLink

        stmt = stmt.where(Document.id.in_(select(DocumentObjectLink.document_id).where(
            DocumentObjectLink.tenant_id == tenant_id, DocumentObjectLink.object_id == object_id)))
    stmt = stmt.where(Document.deleted_at.is_not(None) if trashed else Document.deleted_at.is_(None))
    if recursive_folder_ids is not None:
        stmt = stmt.where(Document.folder_id.in_(recursive_folder_ids))
    elif folder_id:
        stmt = stmt.where(Document.folder_id == folder_id)
    if document_type_id:
        stmt = stmt.where(Document.document_type_id == document_type_id)
    if binder:
        stmt = stmt.where(Document.binder == binder)
    if attention:  # rejected (also inside a workflow) or put on hold — always with a reason
        stmt = stmt.where(or_(Document.status_reason_kind.is_not(None), Document.status == DocumentStatus.rejected,
                              Document.on_hold.is_(True)))
    if on_hold:  # « en attente » with a reason (status filter)
        stmt = stmt.where(Document.on_hold.is_(True))
    if checked_out or checked_out_before or checked_out_by:  # built-in technical filter: extracted (check-out)
        stmt = stmt.where(Document.checked_out_by.is_not(None))
        if checked_out_before:
            stmt = stmt.where(Document.checked_out_at <= checked_out_before)
        if checked_out_by:
            stmt = stmt.where(Document.checked_out_by == checked_out_by)
    if status:
        stmt = stmt.where(Document.status == status)
    if owner_id:
        stmt = stmt.where(Document.owner_id == owner_id)
    if created_from:
        stmt = stmt.where(Document.created_at >= created_from)
    if created_to:
        stmt = stmt.where(Document.created_at <= created_to)
    if tag:
        stmt = stmt.where(Document.id.in_(select(DocumentTag.document_id).where(
            DocumentTag.tenant_id == tenant_id, DocumentTag.tag == tag.lower())))
    for tech_name, expected in (metadata_filters or {}).items():
        from app.models import MetadataDefinition

        sub = (select(DocumentMetadataValue.document_id)
               .join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
               .where(DocumentMetadataValue.tenant_id == tenant_id, MetadataDefinition.technical_name == tech_name,
                      MetadataDefinition.searchable.is_(True),
                      func.lower(DocumentMetadataValue.value.astext).contains(expected.lower())))
        stmt = stmt.where(Document.id.in_(sub))

    rank = None
    guid = _as_guid(q)
    if guid is not None:  # the document's GUID (or one of its versions') typed in the search box
        from app.models import DocumentVersion

        stmt = stmt.where(or_(Document.id == guid, Document.id.in_(select(DocumentVersion.document_id).where(
            DocumentVersion.tenant_id == tenant_id, DocumentVersion.id == guid))))
        q = None
    if q and q.strip():
        tsq = func.websearch_to_tsquery("simple", q.strip())
        prefix = func.to_tsquery("simple", _prefix_query(q))
        stmt = stmt.where(or_(Document.search_vector.op("@@")(tsq), Document.search_vector.op("@@")(prefix),
                              Document.original_file_name.ilike(f"%{_escape_like(q.strip())}%", escape="\\")))
        rank = func.ts_rank_cd(Document.search_vector, tsq)
    if rank is not None and sort == "relevance":
        return stmt.order_by(rank.desc(), Document.created_at.desc())
    column = SORTABLE.get(sort, Document.created_at)
    return stmt.order_by(column.asc() if order == "asc" else column.desc(), Document.id)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _as_guid(q: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(q.strip().strip("{}")) if q and len(q.strip().strip("{}")) in (32, 36) else None
    except ValueError:
        return None


def _prefix_query(q: str) -> str:
    import re

    words = re.findall(r"\w+", q.lower())[:8]
    return " & ".join(f"{w}:*" for w in words) or "''"


def search_documents(db: Session, tenant_id: uuid.UUID, page: int, page_size: int, **filters: Any) -> tuple[list[Document], int]:
    filters.setdefault("service_id", db.info.get("service_id"))
    folder_id = filters.get("folder_id")
    if folder_id and filters.pop("recursive", False):
        from app.services.folder_service import _descendant_ids

        filters["recursive_folder_ids"] = _descendant_ids(db, tenant_id, folder_id)
    else:
        filters.pop("recursive", None)
        filters["recursive_folder_ids"] = None
    from app.security.doc_access import condition

    return paginate(db, build_search(tenant_id, access=condition(db), **filters), page, page_size)


def metadata_view(db: Session, doc: Document) -> list[dict[str, Any]]:
    values = {v.definition_id: v for v in db.scalars(
        select(DocumentMetadataValue).where(DocumentMetadataValue.document_id == doc.id,
                                            DocumentMetadataValue.tenant_id == doc.tenant_id))}
    out = []
    fields = doc.document_type.fields if doc.document_type else []
    ref_ids = [str(v.value) for v in values.values()
               if v.definition and v.definition.data_type == MetadataDataType.reference and v.value]
    labels = {}
    if ref_ids:
        from app.services.object_service import reference_labels

        labels = reference_labels(db, doc.tenant_id, ref_ids)
        labels.update(document_lookup_labels(db, doc.tenant_id, [i for i in ref_ids if i not in labels]))
    for f in fields:
        if not f.visible:
            continue
        v = values.get(f.id)
        out.append({
            "definition_id": f.id, "technical_name": f.technical_name, "display_name": f.display_name,
            "data_type": f.data_type, "value": v.value if v else None, "source": v.source if v else "none",
            "confidence": v.confidence if v else None, "source_page": v.source_page if v else None,
            "source_text": v.source_text if v else None,
            "validation_status": v.validation_status if v else StepStatus.pending,
            "validated_at": v.validated_at if v else None, "sensitive": f.sensitive, "required": f.required,
            "display_value": labels.get(str(v.value)) if v and v.value is not None else None,
            "reference_type": (f.validation_rules or {}).get("object_type_code"),
            "reference_document_type": (f.validation_rules or {}).get("document_type_code"),
        })
    return out


# --------------------------------------------------------------- mutations
def update_document(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, *, title: str | None,
                    folder_id: uuid.UUID | None, move_to_root: bool, document_type_id: uuid.UUID | None,
                    clear_document_type: bool, tags: list[str] | None) -> Document:
    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    if title is not None and title.strip() != doc.title:
        doc.title = title.strip()
        doc.title_auto = False  # renamed by a person: the naming rule no longer overwrites it
    if move_to_root:
        doc.folder_id = None
    elif folder_id is not None:
        get_owned(db, Folder, tenant_id, folder_id, label="Folder")
        doc.folder_id = folder_id
    if clear_document_type:
        doc.document_type_id = None
        doc.classification_status = StepStatus.pending
    elif document_type_id is not None and document_type_id != doc.document_type_id:
        get_owned(db, DocumentType, tenant_id, document_type_id, label="Document type")
        doc.document_type_id = document_type_id
        doc.classification_status = StepStatus.completed
        doc.classification_confidence = None
        db.flush()
        db.refresh(doc, ["document_type"])
        _apply_defaults(db, doc)
    if tags is not None:
        wanted = _normalise_tags(tags)
        doc.tags[:] = [t for t in doc.tags if t.tag in wanted]
        have = {t.tag for t in doc.tags}
        for tag in wanted:
            if tag not in have:
                doc.tags.append(DocumentTag(tenant_id=tenant_id, tag=tag))
    db.flush()
    from app.services.retention_service import compute

    db.refresh(doc, ["document_type"])
    compute(db, doc)
    db.flush()
    return doc


def document_lookup_labels(db: Session, tenant_id: uuid.UUID, ids: list[str]) -> dict[str, str]:
    """Label of documents referenced by a lookup field: '<type> — <display field or title>' (access matrix applies)."""
    from app.security.doc_access import condition

    valid = []
    for i in ids:
        try:
            valid.append(uuid.UUID(str(i)))
        except ValueError:
            continue
    if not valid:
        return {}
    out = {}
    for d in db.scalars(select(Document).where(Document.tenant_id == tenant_id, Document.id.in_(valid), condition(db))):
        out[str(d.id)] = f"{d.document_type.name if d.document_type else 'Document'} — {d.title}"
    return out


def _check_reference(db: Session, tenant_id: uuid.UUID, defn: Any, value: Any) -> Any:
    """A reference field holds the id of a business object of the configured type."""
    from app.models import BusinessObject

    rules = defn.validation_rules or {}
    if rules.get("document_type_code"):
        # lookup towards documents of another type (e.g. an invoice → its purchase order)
        try:
            target_id = uuid.UUID(str(value))
        except ValueError as exc:
            raise ValidationFailed(f"{defn.display_name}: select an existing document") from exc
        target = get_owned(db, Document, tenant_id, target_id, label="Referenced document")
        if target.document_type is None or target.document_type.code != rules["document_type_code"]:
            raise ValidationFailed(f"{defn.display_name}: the document must be of type '{rules['document_type_code']}'")
        return None
    code = rules.get("object_type_code")
    if not code:
        return None  # free-text reference (legacy behaviour)
    try:
        obj_id = uuid.UUID(str(value))
    except ValueError as exc:
        raise ValidationFailed(f"{defn.display_name}: select an existing object") from exc
    obj = db.scalar(select(BusinessObject).where(BusinessObject.id == obj_id, BusinessObject.tenant_id == tenant_id))
    if obj is None or obj.object_type.code != code:
        raise ValidationFailed(f"{defn.display_name}: unknown object")
    return obj


def set_metadata(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, user_id: uuid.UUID,
                 values: dict[str, Any], validate_fields: list[str], can_validate: bool) -> Document:
    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    if doc.document_type is None:
        raise ValidationFailed("Assign a document type before editing metadata", code="no_document_type")
    fields = {f.technical_name: f for f in doc.document_type.fields}
    unknown = set(values) - set(fields) | set(validate_fields) - set(fields)
    if unknown:
        raise ValidationFailed("Unknown metadata fields", details={"fields": sorted(unknown)})
    if validate_fields and not can_validate:
        raise Forbidden("Missing permission metadata:validate", code="permission_denied")
    existing = {v.definition_id: v for v in db.scalars(
        select(DocumentMetadataValue).where(DocumentMetadataValue.document_id == doc.id))}
    now = datetime.now(UTC)
    errors = []
    autofill: list[uuid.UUID] = []
    for name, raw in values.items():
        defn = fields[name]
        try:
            value = metadata_service.coerce_value(defn, raw)
            if defn.data_type == MetadataDataType.reference and value is not None:
                obj = _check_reference(db, tenant_id, defn, value)
                if obj is not None:
                    from app.services import object_service

                    object_service.link(db, tenant_id, doc.id, obj.id, defn.technical_name, user_id)
                    if (defn.validation_rules or {}).get("autofill"):
                        autofill.append(obj.id)
        except ValidationFailed as exc:
            errors.append({"field": name, "message": exc.message})
            continue
        row = existing.get(defn.id)
        if row is None:
            row = DocumentMetadataValue(tenant_id=tenant_id, document_id=doc.id, definition_id=defn.id)
            db.add(row)
            existing[defn.id] = row
        if row.value != value:
            row.value = value
            row.source = "manual"
            row.confidence = None
            row.validation_status = StepStatus.pending
            row.validated_by = None
            row.validated_at = None
    if errors:
        raise ValidationFailed("Some metadata values are invalid", details=errors)
    if autofill:
        from app.services import object_service

        db.flush()
        for obj_id in autofill:  # fill the other empty fields from the referenced object
            object_service.apply_to_document(db, tenant_id, doc.id, obj_id, user_id, overwrite=False,
                                             only_fields=set(fields) - set(values))
        existing = {v.definition_id: v for v in db.scalars(
            select(DocumentMetadataValue).where(DocumentMetadataValue.document_id == doc.id))}
    for name in validate_fields:
        defn = fields[name]
        row = existing.get(defn.id)
        if row is None:
            row = DocumentMetadataValue(tenant_id=tenant_id, document_id=doc.id, definition_id=defn.id, value=None)
            db.add(row)
            existing[defn.id] = row
        if defn.required and row.value in (None, "", []):
            raise ValidationFailed(f"{defn.display_name}: a required value cannot be validated empty")
        row.validation_status = StepStatus.completed
        row.validated_by = user_id
        row.validated_at = now
    db.flush()
    from app.services import naming_service

    naming_service.apply(db, doc)
    from app.services.retention_service import compute

    compute(db, doc)  # the retention may start from a date metadata
    _refresh_validation_state(db, doc, existing)
    return doc


def _refresh_validation_state(db: Session, doc: Document, rows: dict[uuid.UUID, DocumentMetadataValue]) -> None:
    """A document is published once every required / sensitive field is validated."""
    if doc.document_type is None or doc.status in (DocumentStatus.processing, DocumentStatus.uploaded,
                                                   DocumentStatus.rejected, DocumentStatus.archived):
        return
    # Fields a human must confirm: required ones and those flagged for human validation
    # (financial / legal data). Optional untouched fields never block publication.
    must = [f for f in doc.document_type.fields if f.required or f.requires_human_validation]
    if not must and doc.document_type.requires_validation:
        must = [f for f in doc.document_type.fields if (r := rows.get(f.id)) is not None and r.value is not None]
    done = all((r := rows.get(f.id)) is not None and r.validation_status == StepStatus.completed for f in must)
    if done:
        was_published = doc.status == DocumentStatus.published
        doc.validation_status = StepStatus.completed
        doc.status = DocumentStatus.published
        if not was_published:  # human validation just published it → webhooks + automatic workflows
            from app.services.webhook_service import document_payload, emit
            from app.services.workflow_service import auto_start

            db.flush()
            emit(db, doc.tenant_id, "document.published", document_payload(doc))
            from app.services.event_rules import dispatch

            dispatch(db, doc.tenant_id, "document.published", doc)
            auto_start(db, doc)
    else:
        doc.validation_status = StepStatus.pending
        doc.status = DocumentStatus.pending_validation
    db.flush()


FOLLOW_UP_DEFAULT = {"enabled": True, "rejected_days": 3, "on_hold_days": 2, "repeat_days": 3, "max_reminders": 5,
                     "notify": ["owner", "reason_author"], "escalate_to_admins": True}


def follow_up_rule(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    from app.services.ai_service import get_setting

    rule = dict(FOLLOW_UP_DEFAULT)
    rule.update(get_setting(db, tenant_id, "documents.follow_up", {}) or {})
    return rule


def set_reason(db: Session, doc: Document, kind: str, reason: str | None, user_id: uuid.UUID | None,
               follow_up_days: int | None = None) -> None:
    """Every rejection or hold carries a reason and a follow-up date (reminder rule of the organisation)."""
    text = (reason or "").strip()
    if len(text) < 3:
        raise ValidationFailed("A reason is required to reject or put a document on hold", code="reason_required")
    rule = follow_up_rule(db, doc.tenant_id)
    doc.status_reason, doc.status_reason_kind = text[:4000], kind
    doc.status_reason_by, doc.status_reason_at = user_id, datetime.now(UTC)
    doc.on_hold = kind == "on_hold"
    days = follow_up_days if follow_up_days is not None else rule.get(f"{'rejected' if kind == 'rejected' else 'on_hold'}_days")
    doc.follow_up_at = datetime.now(UTC) + timedelta(days=float(days)) if rule.get("enabled") and days else None
    doc.follow_up_count = 0


def clear_reason(doc: Document) -> None:
    doc.on_hold = False
    doc.status_reason = doc.status_reason_kind = None
    doc.status_reason_by = doc.status_reason_at = doc.follow_up_at = None
    doc.follow_up_count = 0


def reject_document(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, *, reason: str | None = None,
                    user_id: uuid.UUID | None = None) -> Document:
    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    set_reason(db, doc, "rejected", reason, user_id)
    doc.status = DocumentStatus.rejected
    doc.validation_status = StepStatus.failed
    db.flush()
    from app.services.webhook_service import document_payload, emit

    emit(db, tenant_id, "document.rejected", {**document_payload(doc), "reason": doc.status_reason})
    return doc


def hold_document(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, *, reason: str, user_id: uuid.UUID,
                  follow_up_days: int | None = None) -> Document:
    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    set_reason(db, doc, "on_hold", reason, user_id, follow_up_days)
    db.flush()
    return doc


def release_document(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    """Ends a hold, or reopens a rejected document (back to validation)."""
    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    if doc.status == DocumentStatus.rejected:
        doc.status = DocumentStatus.pending_validation
        doc.validation_status = StepStatus.pending
    clear_reason(doc)
    db.flush()
    return doc


def follow_up_sweep(now: datetime | None = None) -> dict[str, int]:
    """Reminders for rejected / on-hold documents and overdue information requests (platform job, every hour)."""
    from app.database.session import session_scope
    from app.models import DocumentRequest, Role, UserRole
    from app.services.notification_service import notify

    now = now or datetime.now(UTC)
    reminded = escalated = requests = 0
    with session_scope(bypass_rls=True) as db:
        docs = db.scalars(select(Document).where(Document.follow_up_at.is_not(None), Document.follow_up_at <= now,
                                                 Document.deleted_at.is_(None))).all()
        for doc in docs:
            if not doc.status_reason_kind and doc.status != DocumentStatus.rejected and not doc.on_hold:
                doc.follow_up_at = None
                continue
            rule = follow_up_rule(db, doc.tenant_id)
            who = set(rule.get("notify") or [])
            users = ([doc.owner_id] if "owner" in who else []) + ([doc.status_reason_by] if "reason_author" in who else [])
            label = "refusé" if doc.status_reason_kind == "rejected" else "en attente"
            doc.follow_up_count += 1
            last = doc.follow_up_count >= int(rule.get("max_reminders") or 5)
            if last and rule.get("escalate_to_admins"):
                users += list(db.scalars(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
                                         .where(UserRole.tenant_id == doc.tenant_id, Role.code == "tenant_admin")))
                escalated += 1
            notify(db, doc.tenant_id, [u for u in users if u], kind="document_follow_up",
                   title=f"Relance n°{doc.follow_up_count} : « {doc.title} » est toujours {label}",
                   body=f"Motif : {doc.status_reason}" if doc.status_reason else None, link=f"/documents/{doc.id}")
            reminded += 1
            repeat = float(rule.get("repeat_days") or 0)
            doc.follow_up_at = None if last or not repeat else now + timedelta(days=repeat)
        reqs = db.scalars(select(DocumentRequest).where(DocumentRequest.status == "open", DocumentRequest.due_at.is_not(None),
                                                        DocumentRequest.due_at <= now, DocumentRequest.reminded_at.is_(None))).all()
        for r in reqs:
            notify(db, r.tenant_id, [r.to_user_id], kind="document_request",
                   title="Relance : une demande d'information attend votre réponse", body=r.message[:300],
                   link=f"/documents/{r.document_id}?tab=requests")
            r.reminded_at = now
            requests += 1
    return {"reminded": reminded, "escalated": escalated, "requests": requests}


def checkout(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, user_id: uuid.UUID) -> Document:
    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    if doc.checked_out_by and doc.checked_out_by != user_id:
        raise Conflict("Document already checked out by another user", code="checked_out")
    doc.checked_out_by = user_id
    doc.checked_out_at = datetime.now(UTC)
    db.flush()
    return doc


def checkin(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, user_id: uuid.UUID, *, force: bool) -> Document:
    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    if doc.checked_out_by is None:
        return doc
    if doc.checked_out_by != user_id and not force:
        raise Forbidden("Only the user who checked out the document (or an administrator) can release it")
    doc.checked_out_by = None
    doc.checked_out_at = None
    db.flush()
    return doc


def trash(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, user_id: uuid.UUID) -> Document:
    from app.services.retention_service import assert_not_held

    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    assert_not_held(doc, "delete")
    if doc.checked_out_by and doc.checked_out_by != user_id:
        raise Conflict("Document is checked out by another user", code="checked_out")
    doc.deleted_at = datetime.now(UTC)
    db.flush()
    return doc


def restore(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    doc = get_owned(db, Document, tenant_id, document_id, include_deleted=True, label="Document")
    if doc.deleted_at is None:
        return doc
    if doc.folder_id:
        folder = db.get(Folder, doc.folder_id)
        if folder is None or folder.deleted_at is not None:
            doc.folder_id = None  # original folder is gone → restore at root
    doc.deleted_at = None
    db.flush()
    return doc


def purge(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID) -> list[str]:
    """Permanently delete a trashed document. Returns storage keys to delete after commit."""
    from app.services.retention_service import assert_not_held

    doc = get_owned(db, Document, tenant_id, document_id, include_deleted=True, label="Document")
    assert_not_held(doc, "destroy")
    if doc.deleted_at is None:
        raise ValidationFailed("Only documents in the trash can be purged", code="not_in_trash")
    keys = list(db.scalars(select(DocumentVersion.storage_path).where(DocumentVersion.document_id == doc.id)))
    db.delete(doc)
    db.flush()
    return keys


def copy_document(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, user_id: uuid.UUID,
                  folder_id: uuid.UUID | None) -> Document:
    src = get_owned(db, Document, tenant_id, document_id, label="Document")
    if folder_id:
        get_owned(db, Folder, tenant_id, folder_id, label="Folder")
    storage = get_storage(src.storage_provider)
    new_id = uuid.uuid4()
    key = key_for(storage, tenant_id=tenant_id, service_id=src.service_id, document_id=new_id, version=1,
                  sha256=src.sha256, extension=src.extension)
    with storage.open(src.storage_path) as fh:
        tracked_put(storage, tenant_id=tenant_id, key=key, data=fh, content_type=src.mime_type, sha256=src.sha256,
                    size=src.file_size, document_id=new_id, version=1, operation="copy")
    copy = Document(
        id=new_id, tenant_id=tenant_id, folder_id=folder_id if folder_id else src.folder_id,
        document_type_id=src.document_type_id, title=f"{src.title} (copie)", file_name=src.file_name,
        original_file_name=src.original_file_name, mime_type=src.mime_type, extension=src.extension,
        file_size=src.file_size, sha256=src.sha256, page_count=src.page_count, storage_provider=storage.name,
        storage_path=key, current_version=1, owner_id=user_id, status=src.status, language=src.language,
        content_text=src.content_text, duplicate_of_id=src.id, scan_status=src.scan_status,
        ocr_status=src.ocr_status, ai_status=src.ai_status, classification_status=src.classification_status,
        validation_status=src.validation_status, classification_confidence=src.classification_confidence,
    )
    for t in src.tags:
        copy.tags.append(DocumentTag(tenant_id=tenant_id, tag=t.tag))
    db.add(copy)
    db.add(DocumentVersion(tenant_id=tenant_id, document_id=new_id, version_number=1, author_id=user_id,
                           comment=f"Copied from {src.id}", file_name=src.file_name, mime_type=src.mime_type,
                           file_size=src.file_size, sha256=src.sha256, storage_path=key))
    for v in db.scalars(select(DocumentMetadataValue).where(DocumentMetadataValue.document_id == src.id)):
        db.add(DocumentMetadataValue(tenant_id=tenant_id, document_id=new_id, definition_id=v.definition_id,
                                     value=v.value, source=v.source, confidence=v.confidence,
                                     source_page=v.source_page, source_text=v.source_text,
                                     validation_status=v.validation_status))
    db.add(DocumentRelation(tenant_id=tenant_id, source_document_id=src.id, target_document_id=new_id,
                            relation_type="copied_to", created_by=user_id))
    db.flush()
    return copy


def get_version(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, number: int) -> DocumentVersion:
    get_owned(db, Document, tenant_id, document_id, include_deleted=True, label="Document")
    version = db.scalar(select(DocumentVersion).where(DocumentVersion.document_id == document_id,
                                                      DocumentVersion.tenant_id == tenant_id,
                                                      DocumentVersion.version_number == number))
    if version is None:
        raise NotFound("Version not found")
    if version.status != "available":
        raise NotFound("This version is not available", code="version_unavailable")
    return version


def restore_version(db: Session, *, tenant_id: uuid.UUID, user_id: uuid.UUID, document_id: uuid.UUID,
                    number: int) -> Document:
    """Bring an older version back as a *new* version (history is never rewritten): the stored object is read
    and re-uploaded through the normal version pipeline (checks, checksum, lock, traceability)."""
    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    old = get_version(db, tenant_id, doc.id, number)
    if number == doc.current_version:
        raise ValidationFailed("This version is already the current one", code="already_current")
    with get_storage(doc.storage_provider).open(old.storage_path) as fh:
        return add_version(db, tenant_id=tenant_id, user_id=user_id, document_id=doc.id, stream=fh,
                           filename=old.file_name, comment=f"Restauration de la version {number}",
                           change_reason="restore")


def add_relation(db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID, target_id: uuid.UUID,
                 relation_type: str, user_id: uuid.UUID) -> DocumentRelation:
    if source_id == target_id:
        raise ValidationFailed("A document cannot be related to itself")
    get_owned(db, Document, tenant_id, source_id, label="Document")
    get_owned(db, Document, tenant_id, target_id, label="Target document")
    exists = db.scalar(select(DocumentRelation).where(and_(
        DocumentRelation.source_document_id == source_id, DocumentRelation.target_document_id == target_id,
        DocumentRelation.relation_type == relation_type)))
    if exists:
        return exists
    rel = DocumentRelation(tenant_id=tenant_id, source_document_id=source_id, target_document_id=target_id,
                           relation_type=relation_type, created_by=user_id)
    db.add(rel)
    db.flush()
    return rel


def list_relations(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID) -> list[tuple[DocumentRelation, str, Document]]:
    get_owned(db, Document, tenant_id, document_id, label="Document")
    rels = db.scalars(select(DocumentRelation).where(
        DocumentRelation.tenant_id == tenant_id,
        or_(DocumentRelation.source_document_id == document_id, DocumentRelation.target_document_id == document_id),
    )).all()
    out = []
    for r in rels:
        outgoing = r.source_document_id == document_id
        other = db.get(Document, r.target_document_id if outgoing else r.source_document_id)
        if other is not None and other.deleted_at is None:
            out.append((r, "outgoing" if outgoing else "incoming", other))
    return out


def user_names(db: Session, ids: list[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = [i for i in ids if i]
    if not wanted:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(wanted))).all())


TRASH_MIN_DAYS = 60  # a deleted document stays restorable for two months at least


def trash_retention_days(db: Session, tenant_id: uuid.UUID) -> int:
    """Days a deleted document stays in the trash and can be restored: the organisation's setting, never less than
    two months; 0 = kept until an administrator empties it."""
    from app.services.ai_service import get_setting

    try:
        days = int(get_setting(db, tenant_id, "documents.retention_days_trash", TRASH_MIN_DAYS) or 0)
    except (TypeError, ValueError):
        days = TRASH_MIN_DAYS
    return 0 if days <= 0 else max(days, TRASH_MIN_DAYS)


def purge_expired_trash(now: datetime | None = None) -> dict[str, int]:
    """Daily job: permanently delete documents that stayed in the trash longer than the organisation's retention
    (setting ``documents.retention_days_trash``, 60 days by default and at least, 0 = never). Files are removed after the commit."""
    from app.database.session import session_scope
    from app.models import Tenant
    from app.services import audit_service

    now = now or datetime.now(UTC)
    purged = files = 0
    to_delete: list[tuple[str, str]] = []
    with session_scope(bypass_rls=True) as db:
        for tenant in db.scalars(select(Tenant)):
            days = trash_retention_days(db, tenant.id)
            if days <= 0:
                continue
            limit = now - timedelta(days=days)
            docs = db.scalars(select(Document).where(Document.tenant_id == tenant.id, Document.deleted_at.is_not(None),
                                                     Document.deleted_at < limit, Document.legal_hold.is_(False)).limit(500)).all()
            for doc in docs:
                provider = doc.storage_provider
                from app.security.service_scope import bind

                bind(db, doc.service_id)  # purge() resolves the document within its own service
                keys = purge(db, tenant.id, doc.id)
                to_delete += [(provider, k) for k in keys]
                audit_service.record(db, action="document.purged_automatically", tenant_id=tenant.id,
                                     resource_type="document", resource_id=doc.id,
                                     details={"retention_days": days, "objects": len(keys)})
                purged += 1
    from app.storage.providers import get_storage

    for provider, key in to_delete:
        try:
            get_storage(provider).delete(key)
            files += 1
        except Exception:  # noqa: BLE001 — orphan objects are harmless and reconciled later
            from app.core.logging import get_logger

            get_logger(__name__).warning("trash_purge_object_delete_failed", extra={"key": key})
    return {"documents": purged, "files": files}
