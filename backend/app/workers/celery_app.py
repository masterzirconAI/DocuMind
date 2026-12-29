"""Celery application: priority queues, retries with backoff, dead-letter handling."""

from __future__ import annotations

import uuid

from celery import Celery
from kombu import Queue

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

settings = get_settings()
log = get_logger(__name__)

celery_app = Celery("documind", broker=settings.broker_url, backend=settings.result_backend)
celery_app.conf.update(
    task_always_eager=settings.celery_eager,
    task_eager_propagates=False,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=60 * 30,
    task_soft_time_limit=60 * 25,
    task_default_queue="documents",
    task_queues=(Queue("documents"), Queue("documents_priority"), Queue("dead_letter")),
    task_routes={"documind.process_document": {"queue": "documents"}},
    broker_transport_options={"visibility_timeout": 60 * 60},
    result_expires=60 * 60 * 24,
    beat_schedule={
        "workflow-sweep": {"task": "documind.workflow_sweep", "schedule": 600.0},
        "connectors-poll": {"task": "documind.poll_connectors", "schedule": 60.0},
        "licences-refresh": {"task": "documind.refresh_licences", "schedule": 3600.0},
        "documents-follow-up": {"task": "documind.follow_up_sweep", "schedule": 3600.0},
        "trash-purge": {"task": "documind.purge_expired_trash", "schedule": 86400.0},
        "retention-sweep": {"task": "documind.retention_sweep", "schedule": 86400.0},
        "signature-sweep": {"task": "documind.signature_sweep", "schedule": 3600.0},
        "storage-reconcile": {"task": "documind.storage_reconcile", "schedule": 86400.0},
        "risk-sweep": {"task": "documind.risk_sweep", "schedule": 86400.0},
        "auto-processing-sweep": {"task": "documind.auto_processing_sweep", "schedule": 3600.0},
        # ticks every 5 min; the scan itself runs every `scan_interval_minutes` (30) and key checks every 24 h
        "openrouter-refresh": {"task": "documind.openrouter_refresh", "schedule": 60.0},  # runs the scan when due
        "victor-delegations": {"task": "documind.victor_delegations_sweep", "schedule": 600.0},
        "due-dates": {"task": "documind.due_dates_sweep", "schedule": 3600.0},
        "support-idle": {"task": "documind.support_idle_sweep", "schedule": 3600.0},
        "checkout-alerts": {"task": "documind.checkout_alerts_sweep", "schedule": 3600.0},
    },
)


@celery_app.on_after_configure.connect
def _setup(**_: object) -> None:
    configure_logging()


@celery_app.task(name="documind.process_document", bind=True, max_retries=3, acks_late=True)
def process_document(self, tenant_id: str, document_id: str, force: bool = False,  # type: ignore[no-untyped-def]
                     only_steps: list[str] | None = None) -> dict:
    from app.workers.pipeline import run_pipeline

    try:
        return run_pipeline(uuid.UUID(tenant_id), uuid.UUID(document_id), force=force, only_steps=only_steps)
    except Exception as exc:  # infrastructure failure (DB down, storage unreachable…)
        if self.request.retries >= self.max_retries:
            dead_letter.apply_async(args=[tenant_id, document_id, repr(exc)], queue="dead_letter")
            raise
        raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 2)) from exc


@celery_app.task(name="documind.index_document", bind=True, max_retries=3, acks_late=True)
def index_document_task(self, tenant_id: str, document_id: str) -> dict:  # type: ignore[no-untyped-def]
    """Rebuild chunks / embeddings of one document without touching its workflow status."""
    from app.database.session import session_scope
    from app.models import Document
    from app.services.knowledge_service import index_document

    try:
        with session_scope(tenant_id=uuid.UUID(tenant_id)) as db:
            doc = db.get(Document, uuid.UUID(document_id))
            if doc is None or doc.deleted_at is not None:
                return {"skipped": "missing"}
            db.info["service_id"] = doc.service_id
            return index_document(db, doc, key=f"reindex:{document_id}:v{doc.current_version}:{uuid.uuid4()}")
    except Exception as exc:
        raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 2)) from exc


def enqueue_indexing(tenant_id: uuid.UUID, document_id: uuid.UUID) -> None:
    index_document_task.apply_async(args=[str(tenant_id), str(document_id)], queue="documents")


@celery_app.task(name="documind.send_email", bind=True, max_retries=5)
def send_email_task(self, to: str, subject: str, text: str, tenant_id: str | None = None) -> None:  # type: ignore[no-untyped-def]
    from app.services.notification_service import send_email

    try:
        send_email(to, subject, text, tenant_id=tenant_id)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=30 * (self.request.retries + 1)) from exc


def enqueue_email(to: str, subject: str, text: str, tenant_id: object | None = None) -> None:
    """tenant_id: sign the e-mail with that organisation's name and logo."""
    send_email_task.apply_async(args=[to, subject, text, str(tenant_id) if tenant_id else None], queue="documents")


@celery_app.task(name="documind.send_push", bind=True, max_retries=2)
def send_push_task(self, tokens: list[str], title: str, body: str, data: dict, ttl: int) -> None:  # type: ignore[no-untyped-def]
    from app.services.approval_service import send_push

    try:
        send_push(tokens, title, body, data, ttl)
    except Exception as exc:
        raise self.retry(exc=exc, countdown=5) from exc


def enqueue_push(tokens: list[str], title: str, body: str, data: dict, *, ttl: int) -> None:
    """Alert phones. Dropped when it could no longer be useful, and ahead of document processing."""
    send_push_task.apply_async(args=[tokens, title, body, data, ttl], queue="documents_priority", expires=ttl)


@celery_app.task(name="documind.send_documents_mail", bind=True, max_retries=3)
def send_documents_mail_task(self, tenant_id: str, document_ids: list[str], to: list[str], cc: list[str],  # type: ignore[no-untyped-def]
                             subject: str, text: str, reply_to: str | None = None) -> None:
    """Sends documents as attachments (files are read from storage in the worker, never through the broker)."""
    import uuid as _uuid

    from app.database.session import session_scope
    from app.models import Document
    from app.services.notification_service import send_email
    from app.storage.providers import get_storage

    files = []
    with session_scope(tenant_id=_uuid.UUID(tenant_id)) as db:
        for doc_id in document_ids:
            doc = db.get(Document, _uuid.UUID(doc_id))
            if doc is None or doc.deleted_at is not None:
                continue
            with get_storage(doc.storage_provider).open(doc.storage_path) as fh:
                files.append((doc.original_file_name or doc.file_name, doc.mime_type, fh.read()))
    try:
        for rcpt in to:
            send_email(rcpt, subject, text, cc=cc, attachments=files, reply_to=reply_to, tenant_id=tenant_id)
            cc = []  # copies only once
    except Exception as exc:
        raise self.retry(exc=exc, countdown=60 * (self.request.retries + 1)) from exc


@celery_app.task(name="documind.retention_sweep")
def retention_sweep_task() -> dict:
    from app.services.retention_service import sweep

    return sweep()


@celery_app.task(name="documind.checkout_alerts_sweep")
def checkout_alerts_sweep_task() -> dict:
    from app.services.checkout_service import sweep

    return sweep()


@celery_app.task(name="documind.due_dates_sweep")
def due_dates_sweep_task() -> dict:
    from app.services.due_date_service import sweep

    return sweep()


@celery_app.task(name="documind.victor_delegations_sweep")
def victor_delegations_sweep_task() -> dict:
    from app.services.delegation_service import sweep

    return sweep()


@celery_app.task(name="documind.victor_document_delegations")
def victor_document_delegations_task(tenant_id: str, document_id: str) -> int:
    import uuid as _uuid

    from app.services.delegation_service import on_document_processed

    return on_document_processed(_uuid.UUID(tenant_id), _uuid.UUID(document_id))


@celery_app.task(name="documind.translate_document")
def translate_document_task(tenant_id: str, document_id: str, languages: list[str], user_id: str | None = None) -> dict:
    import uuid as _uuid

    from app.services.translation_service import run_task

    return run_task(_uuid.UUID(tenant_id), _uuid.UUID(document_id), languages, _uuid.UUID(user_id) if user_id else None)


@celery_app.task(name="documind.support_idle_sweep")
def support_idle_sweep_task() -> int:
    """Tickets the agent could not close within 24 h go to the human support team."""
    from app.services.support_agent import sweep_idle

    return sweep_idle()


@celery_app.task(name="documind.openrouter_refresh")
def openrouter_refresh_task(force: bool = False) -> dict:
    from app.database.session import session_scope
    from app.services.openrouter_service import refresh

    with session_scope(bypass_rls=True) as db:
        return refresh(db, force=force)


@celery_app.task(name="documind.auto_processing_sweep")
def auto_processing_sweep_task() -> dict:
    from app.services.auto_processing import sweep

    return sweep()


@celery_app.task(name="documind.risk_sweep")
def risk_sweep_task() -> dict:
    from app.services.risk_engine import sweep

    return sweep()


@celery_app.task(name="documind.signature_sweep")
def signature_sweep_task() -> dict:
    """Expire overdue signature requests and send the automatic reminders."""
    from app.database.session import session_scope
    from app.services.signature_service import sweep

    with session_scope(bypass_rls=True) as db:
        return sweep(db)


@celery_app.task(name="documind.purge_expired_trash")
def purge_expired_trash_task() -> dict:
    from app.services.document_service import purge_expired_trash

    return purge_expired_trash()


@celery_app.task(name="documind.follow_up_sweep")
def follow_up_sweep_task() -> dict:
    from app.services.document_service import follow_up_sweep

    return follow_up_sweep()


@celery_app.task(name="documind.workflow_sweep")
def workflow_sweep_task() -> dict:
    """Reminders and escalations of workflow tasks, and automatic assignment of the documents waiting for a person
    (runs every 10 minutes with celery beat)."""
    from app.services.workflow_service import assign_waiting, sweep

    out = sweep()
    out["assigned"] = assign_waiting()
    return out


@celery_app.task(name="documind.deliver_webhook", bind=True, max_retries=5)
def deliver_webhook_task(self, tenant_id: str, delivery_id: str) -> str:  # type: ignore[no-untyped-def]
    from app.services.webhook_service import RETRY_DELAYS, deliver

    status = deliver(uuid.UUID(tenant_id), uuid.UUID(delivery_id))
    if status == "pending" and self.request.retries < len(RETRY_DELAYS):
        raise self.retry(countdown=RETRY_DELAYS[self.request.retries])
    return status


def enqueue_webhook(tenant_id: str, delivery_id: str) -> None:
    deliver_webhook_task.apply_async(args=[tenant_id, delivery_id], queue="documents")


@celery_app.task(name="documind.storage_reconcile")
def storage_reconcile_task() -> dict:
    """Daily read-only comparison of Cloudflare R2 with the database (orphans / missing objects). Never deletes."""
    from app.database.session import session_scope
    from app.services import infrastructure_service

    if infrastructure_service.load_r2_runtime() is None:
        return {"status": "not_configured"}
    with session_scope(bypass_rls=True) as db:
        return infrastructure_service.reconcile(db)


@celery_app.task(name="documind.poll_connectors")
def poll_connectors_task() -> dict:
    """Run every connector whose polling interval has elapsed (celery beat, every minute)."""
    from app.services.connector_service import run_due

    return run_due()


@celery_app.task(name="documind.refresh_licences")
def refresh_licences_task() -> int:
    from app.services.license_service import refresh_all

    return refresh_all()


@celery_app.task(name="documind.dead_letter")
def dead_letter(tenant_id: str, document_id: str, error: str) -> None:
    log.error("pipeline_dead_letter", extra={"tenant_id": tenant_id, "document_id": document_id, "error": error})


def enqueue_processing(tenant_id: uuid.UUID, document_id: uuid.UUID, *, force: bool = False, priority: bool = False,
                       only_steps: list[str] | None = None) -> None:
    process_document.apply_async(
        args=[str(tenant_id), str(document_id), force, only_steps],
        queue="documents_priority" if priority else "documents",
    )
