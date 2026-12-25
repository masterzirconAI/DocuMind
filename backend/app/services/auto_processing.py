"""Auto-processing (« traitement automatique ») — an option the tenant administrator turns on.

When it is on, incoming documents (manual upload, e-mail, scanner / connectors — as chosen by the administrator)
stop after reception and wait « en attente de traitement » instead of running the AI steps straight away.
A member then either:

* processes them by hand (opens one, picks the type, fills the metadata) — the document is released;
* selects documents and asks for automatic processing — they are classified into the right document type,
  OCR'd and their metadata extracted;
* turns on his personal « autotraitement »: his own incoming documents are processed as soon as they arrive.

An optional delay processes any document still waiting after N hours.

The marker lives in the `processing_jobs` row of the `intake` step (no schema change):
`result = {"held": true, "since": …}` while waiting, `{"released": true, "by": …, "mode": …, "at": …}` after.
When the option is off (the default) the pipeline behaves exactly as before.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, ProcessingJob, TenantSetting
from app.models.ged import DocumentStatus, StepStatus

CONFIG_KEY = "auto_processing"
USER_KEY = "auto_processing.user."  # + user id → {"enabled": bool}
SOURCES = ("upload", "email", "connector")
DEFAULTS: dict[str, Any] = {
    "enabled": False,           # the admin option itself
    "hold_incoming": True,      # incoming documents wait for a member (otherwise: everything is processed at once)
    "ocr_at_intake": True,      # OCR at reception (searchable while waiting) or only when processed
    "sources": list(SOURCES),   # which arrivals are held
    "delay_hours": None,        # process automatically after N hours of waiting (None = never)
    "allow_user_toggle": True,  # members may turn on their personal autotraitement
    "default_user_on": False,   # autotraitement for members who never chose
}
EMAIL_KINDS = {"imap", "outlook"}


def config(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    row = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == CONFIG_KEY))
    cfg = dict(DEFAULTS)
    if isinstance(row, dict):
        cfg.update({k: v for k, v in row.items() if k in DEFAULTS})
    return cfg


def _upsert(db: Session, tenant_id: uuid.UUID, key: str, value: dict) -> None:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == key))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=key, value=value))
    else:
        row.value = value


def save_config(db: Session, tenant_id: uuid.UUID, patch: dict[str, Any]) -> dict[str, Any]:
    cfg = config(db, tenant_id)
    for k, v in patch.items():
        if k in DEFAULTS and v is not None or k == "delay_hours":
            cfg[k] = v
    cfg["sources"] = [s for s in cfg.get("sources") or [] if s in SOURCES]
    if cfg.get("delay_hours") is not None:
        cfg["delay_hours"] = max(1, min(int(cfg["delay_hours"]), 24 * 30))
    _upsert(db, tenant_id, CONFIG_KEY, cfg)
    return cfg


def user_enabled(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID | None, cfg: dict | None = None) -> bool:
    cfg = cfg or config(db, tenant_id)
    if not cfg["enabled"]:
        return False
    if user_id is None or not cfg["allow_user_toggle"]:
        return bool(cfg["default_user_on"])
    v = db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == f"{USER_KEY}{user_id}"))
    return bool(v.get("enabled")) if isinstance(v, dict) else bool(cfg["default_user_on"])


def set_user_enabled(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, enabled: bool) -> None:
    _upsert(db, tenant_id, f"{USER_KEY}{user_id}", {"enabled": enabled, "at": datetime.now(UTC).isoformat()})


def source_of(doc: Document) -> str:
    for t in doc.tags:
        if t.tag.startswith("source:"):
            return "email" if t.tag.split(":", 1)[1] in EMAIL_KINDS else "connector"
    return "upload"


def _intake_job(db: Session, doc: Document) -> ProcessingJob | None:
    return db.scalar(select(ProcessingJob).where(ProcessingJob.document_id == doc.id, ProcessingJob.step == "intake",
                                                 ProcessingJob.version_number == doc.current_version))


def released(db: Session, doc: Document) -> bool:
    job = _intake_job(db, doc)
    return bool(job and (job.result or {}).get("released"))


def should_hold(db: Session, doc: Document) -> bool:
    """True when this document must wait for a member before the AI steps."""
    if doc.current_version != 1 or doc.parent_document_id is not None:
        return False  # new versions of known documents and split children carry on
    cfg = config(db, doc.tenant_id)
    if not cfg["enabled"] or not cfg["hold_incoming"]:
        return False
    if source_of(doc) not in cfg["sources"]:
        return False
    if released(db, doc):
        return False
    return not user_enabled(db, doc.tenant_id, doc.owner_id, cfg)


def mark_held(db: Session, doc: Document) -> None:
    job = _intake_job(db, doc)
    if job is not None and not (job.result or {}).get("held"):
        job.result = {"held": True, "since": datetime.now(UTC).isoformat(), "source": source_of(doc)}
    doc.status = DocumentStatus.uploaded


def held_query(tenant_id: uuid.UUID):
    """Documents currently waiting « en attente de traitement »."""
    held = select(ProcessingJob.document_id).where(
        ProcessingJob.tenant_id == tenant_id, ProcessingJob.step == "intake", ProcessingJob.status == StepStatus.pending,
        ProcessingJob.result["held"].as_boolean().is_(True))
    return select(Document).where(Document.tenant_id == tenant_id, Document.deleted_at.is_(None),
                                  Document.id.in_(held), Document.status == DocumentStatus.uploaded)


def release(db: Session, doc: Document, *, by: uuid.UUID | None, mode: str) -> bool:
    """Let a held document continue its pipeline. The caller enqueues processing after commit."""
    job = _intake_job(db, doc)
    if job is None or (job.result or {}).get("released"):
        return False
    since = (job.result or {}).get("since")
    job.result = {"released": True, "mode": mode, "by": str(by) if by else None,
                  "at": datetime.now(UTC).isoformat(), "held_since": since}
    job.status = StepStatus.pending  # the pipeline re-runs the step, sees the release and completes it
    doc.status = DocumentStatus.processing
    return True


def sweep() -> dict[str, int]:
    """Hourly: process documents that waited longer than the tenant's delay."""
    from app.database.session import session_scope
    from app.workers.celery_app import enqueue_processing

    done = 0
    with session_scope(bypass_rls=True) as db:
        tenants = [t for t, v in db.execute(select(TenantSetting.tenant_id, TenantSetting.value).where(TenantSetting.key == CONFIG_KEY))
                   if isinstance(v, dict) and v.get("enabled") and v.get("delay_hours")]
    for tid in tenants:
        queued: list[uuid.UUID] = []
        with session_scope(tenant_id=tid) as db:
            cfg = config(db, tid)
            limit = datetime.now(UTC) - timedelta(hours=int(cfg["delay_hours"]))
            for doc in db.scalars(held_query(tid)):
                job = _intake_job(db, doc)
                since = (job.result or {}).get("since") if job else None
                if since and datetime.fromisoformat(since) <= limit and release(db, doc, by=None, mode="delay"):
                    queued.append(doc.id)
        for did in queued:
            enqueue_processing(tid, did)
        done += len(queued)
    return {"released": done}
