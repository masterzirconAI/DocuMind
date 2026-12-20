"""Traceable writes to object storage.

PostgreSQL and the object store are separate systems: an operation row is committed (in its own short transaction)
before the write and updated after it, so a failed or interrupted upload stays visible even when the business
transaction rolls back. Keys are unique per version, so a retry rewrites the same never-published key instead of
creating duplicates; a version row is only created once the object exists and its checksum is verified."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import BinaryIO

from app.core.errors import DomainError
from app.storage.base import StorageBackend

log = logging.getLogger(__name__)


class StorageUnavailable(DomainError):
    status_code = 502
    code = "storage_unavailable"


def _record(tenant_id: uuid.UUID, **values: object) -> uuid.UUID | None:
    from app.database.session import session_scope
    from app.models import StorageOperation

    try:
        with session_scope(tenant_id=tenant_id) as db:
            op = StorageOperation(tenant_id=tenant_id, **values)
            db.add(op)
            db.flush()
            return op.id
    except Exception:  # noqa: BLE001 - tracing must never block a business operation
        log.warning("storage_operation_trace_failed")
        return None


def _finish(tenant_id: uuid.UUID, op_id: uuid.UUID | None, status: str, error: str | None = None) -> None:
    if op_id is None:
        return
    from app.database.session import session_scope
    from app.models import StorageOperation

    try:
        with session_scope(tenant_id=tenant_id) as db:
            op = db.get(StorageOperation, op_id)
            if op is not None:
                op.status, op.error, op.finished_at = status, (error or None) and error[:500], datetime.now(UTC)
    except Exception:  # noqa: BLE001
        log.warning("storage_operation_trace_failed")


def tracked_put(storage: StorageBackend, *, tenant_id: uuid.UUID, key: str, data: BinaryIO, content_type: str,
                sha256: str | None, size: int | None, document_id: uuid.UUID | None, version: int | None,
                operation: str = "upload") -> None:
    op_id = _record(tenant_id, operation=operation, provider=storage.name, document_id=document_id,
                    version_number=version, storage_key=key, sha256=sha256, size=size, status="pending")
    try:
        storage.upload_document(key, data, content_type=content_type, sha256=sha256)
    except Exception as exc:
        _finish(tenant_id, op_id, "failed", type(exc).__name__ + ": " + str(exc)[:300])
        log.error("storage_upload_failed", extra={"provider": storage.name, "operation": operation})
        raise StorageUnavailable("Le stockage des documents n'a pas pu enregistrer le fichier. Réessayez dans un "
                                 "instant ; aucune version n'a été créée.") from exc
    _finish(tenant_id, op_id, "available")
