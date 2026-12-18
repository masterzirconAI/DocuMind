"""Outgoing webhooks: signed JSON events, delivered asynchronously with retries.

Signature (Stripe-like): header ``X-DocuMind-Signature: t=<unix>,v1=<hex HMAC-SHA256(secret, "<t>.<body>")>``.
Receivers must recompute it and reject old timestamps (replay protection).

Deliveries are queued only after the transaction that produced the event commits, so a receiver
never hears about a document that was rolled back.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.core.logging import get_logger
from app.database.session import session_scope
from app.models import Document, WebhookDelivery, WebhookEndpoint
from app.security.secrets import decrypt, encrypt

log = get_logger(__name__)
transport: httpx.BaseTransport | None = None  # tests inject an httpx.MockTransport here

EVENTS = {
    "document.uploaded": "Document déposé",
    "document.published": "Document publié",
    "document.rejected": "Document rejeté",
    "document.split": "Lot PDF découpé",
    "workflow.approved": "Circuit approuvé",
    "workflow.rejected": "Circuit refusé",
    "share.created": "Partage externe créé",
}
RETRY_DELAYS = [30, 120, 600, 3600, 6 * 3600]  # seconds after attempts 1..5
TIMEOUT = 10.0


# ------------------------------------------------------------------ endpoints
def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def validate_url(url: str) -> str:
    parsed = urlparse(url.strip())
    s = get_settings()
    dev = s.environment in ("dev", "test")
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValidationFailed("The webhook URL must be an absolute http(s) URL", code="invalid_webhook_url")
    if parsed.scheme != "https" and not dev:
        raise ValidationFailed("Webhook URLs must use HTTPS", code="invalid_webhook_url")
    if not dev:
        _forbid_private(parsed.hostname)
    return url.strip()


def _forbid_private(host: str) -> None:
    """SSRF guard: refuse loopback, private, link-local and reserved targets."""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ValidationFailed(f"Cannot resolve {host}", code="invalid_webhook_url") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValidationFailed("Webhook URLs cannot target private or local networks", code="invalid_webhook_url")


def sign(secret: str, body: bytes, ts: int | None = None) -> str:
    ts = ts or int(time.time())
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


# ------------------------------------------------------------------ emit
def document_payload(doc: Document) -> dict[str, Any]:
    return {"id": str(doc.id), "title": doc.title, "status": doc.status.value, "file_name": doc.original_file_name,
            "mime_type": doc.mime_type, "folder_id": str(doc.folder_id) if doc.folder_id else None,
            "document_type": doc.document_type.code if doc.document_type else None,
            "parent_document_id": str(doc.parent_document_id) if doc.parent_document_id else None}


def emit(db: Session, tenant_id: uuid.UUID, event_name: str, data: dict[str, Any]) -> int:
    """Record one delivery per subscribed endpoint; they are queued after commit."""
    from app.services.license_service import module_enabled

    if not module_enabled(db, tenant_id, "webhooks"):
        return 0
    endpoints = db.scalars(select(WebhookEndpoint).where(WebhookEndpoint.tenant_id == tenant_id,
                                                         WebhookEndpoint.is_active.is_(True))).all()
    count = 0
    for ep in endpoints:
        if event_name not in ep.events and "*" not in ep.events:
            continue
        delivery_id = uuid.uuid4()
        payload = {"id": str(delivery_id), "event": event_name, "created_at": datetime.now(UTC).isoformat(),
                   "tenant_id": str(tenant_id), "data": data}
        db.add(WebhookDelivery(id=delivery_id, tenant_id=tenant_id, endpoint_id=ep.id, event=event_name,
                               payload=payload, status="pending", attempts=0))
        db.info.setdefault("pending_webhooks", []).append((str(tenant_id), str(delivery_id)))
        count += 1
    if count:
        db.flush()
    return count


@event.listens_for(Session, "after_commit")
def _queue_after_commit(session: Session) -> None:
    pending = session.info.pop("pending_webhooks", None)
    if not pending:
        return
    from app.workers.celery_app import enqueue_webhook

    for tenant_id, delivery_id in pending:
        enqueue_webhook(tenant_id, delivery_id)


@event.listens_for(Session, "after_soft_rollback")
def _drop_on_rollback(session: Session, previous_transaction: Any) -> None:
    session.info.pop("pending_webhooks", None)


# ------------------------------------------------------------------ deliver
def deliver(tenant_id: uuid.UUID, delivery_id: uuid.UUID) -> str:
    """One attempt. Returns the new status; schedules nothing itself (the Celery task retries)."""
    with session_scope(tenant_id=tenant_id) as db:
        d = db.get(WebhookDelivery, delivery_id)
        if d is None or d.status == "delivered":
            return "skipped"
        ep = db.get(WebhookEndpoint, d.endpoint_id)
        if ep is None or not ep.is_active:
            d.status, d.error = "failed", "Endpoint disabled or deleted"
            return d.status
        body = json.dumps(d.payload, separators=(",", ":"), ensure_ascii=False).encode()
        headers = {"content-type": "application/json", "user-agent": "DocuMind-Webhooks/1.0",
                   "x-documind-event": d.event, "x-documind-delivery": str(d.id),
                   "x-documind-signature": sign(decrypt(ep.secret_encrypted), body)}
        d.attempts += 1
        now = datetime.now(UTC)
        try:
            with httpx.Client(timeout=TIMEOUT, transport=transport, follow_redirects=False) as client:
                resp = client.post(ep.url, content=body, headers=headers)
            d.response_status = resp.status_code
            d.response_body = resp.text[:1000]
            ok = 200 <= resp.status_code < 300
            d.error = None if ok else f"HTTP {resp.status_code}"
        except httpx.HTTPError as exc:
            ok = False
            d.error = f"{type(exc).__name__}: {exc}"[:1000]
        if ok:
            d.status, d.delivered_at, d.next_attempt_at = "delivered", now, None
        elif d.attempts > len(RETRY_DELAYS):
            d.status, d.next_attempt_at = "failed", None
        else:
            d.status, d.next_attempt_at = "pending", now + timedelta(seconds=RETRY_DELAYS[d.attempts - 1])
        ep.last_status = "ok" if ok else "error"
        ep.last_delivery_at = now
        return d.status


def endpoint_out(ep: WebhookEndpoint, *, secret: str | None = None) -> dict[str, Any]:
    return {"id": str(ep.id), "url": ep.url, "description": ep.description, "events": ep.events,
            "is_active": ep.is_active, "last_status": ep.last_status, "last_delivery_at": ep.last_delivery_at,
            "created_at": ep.created_at, "secret": secret}


def encrypt_secret(secret: str) -> str:
    return encrypt(secret)
