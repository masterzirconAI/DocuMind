"""Phase 6 administration: public API keys, webhooks and ingestion connectors (``connector:*`` permissions)."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.database.session import get_db
from app.models import ApiKey, Connector, ConnectorItem, WebhookDelivery, WebhookEndpoint
from app.repositories.base import get_owned
from app.schemas.common import Message
from app.security.context import API_KEY_PREFIX, Principal, require
from app.services import connector_service, webhook_service
from app.services.license_service import check_module, require_module

router = APIRouter(prefix="/integrations", tags=["Integrations"])
ADMIN = "connector:administer"


# ------------------------------------------------------------------ API keys
class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[str] = Field(min_length=1, max_length=100)
    expires_in_days: int | None = Field(default=365, ge=1, le=3650)


def _key_out(k: ApiKey, raw: str | None = None) -> dict[str, Any]:
    status = "revoked" if k.revoked_at else "expired" if k.expires_at and k.expires_at <= datetime.now(UTC) else "active"
    return {"id": str(k.id), "name": k.name, "prefix": k.prefix, "scopes": k.scopes, "status": status,
            "expires_at": k.expires_at, "last_used_at": k.last_used_at, "created_at": k.created_at, "key": raw}


@router.get("/api-keys")
def list_keys(p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    rows = db.scalars(select(ApiKey).where(ApiKey.tenant_id == p.tenant_id).order_by(ApiKey.created_at.desc()))
    return [_key_out(k) for k in rows]


@router.post("/api-keys", status_code=201, dependencies=[Depends(require_module("api"))])
def create_key(body: ApiKeyIn, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    if p.api_key_id is not None:
        raise ValidationFailed("An API key cannot create other API keys", code="api_key_forbidden")
    extra = set(body.scopes) - p.permissions
    if extra:  # anti-escalation: a key never exceeds its creator's rights
        raise ValidationFailed("You cannot grant permissions you do not hold", details={"scopes": sorted(extra)},
                               code="scope_escalation")
    raw = API_KEY_PREFIX + secrets.token_urlsafe(32)
    key = ApiKey(tenant_id=p.tenant_id, name=body.name.strip(), prefix=raw[:12], scopes=sorted(set(body.scopes)),
                 key_hash=hashlib.sha256(raw.encode()).hexdigest(), created_by=p.user.id,
                 expires_at=datetime.now(UTC) + timedelta(days=body.expires_in_days) if body.expires_in_days else None)
    db.add(key)
    db.flush()
    p.audit(db, "api_key.created", resource_type="api_key", resource_id=key.id,
            details={"name": key.name, "scopes": key.scopes})
    db.commit()
    return _key_out(key, raw)


@router.post("/api-keys/{key_id}/revoke")
def revoke_key(key_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    key = get_owned(db, ApiKey, p.tenant_id, key_id, label="API key")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        p.audit(db, "api_key.revoked", resource_type="api_key", resource_id=key.id)
    db.commit()
    return _key_out(key)


# ------------------------------------------------------------------ webhooks
class WebhookIn(BaseModel):
    url: str = Field(min_length=8, max_length=1000)
    description: str | None = Field(default=None, max_length=300)
    events: list[str] = Field(min_length=1, max_length=50)
    is_active: bool = True


def _check_events(events: list[str]) -> list[str]:
    bad = [e for e in events if e != "*" and e not in webhook_service.EVENTS]
    if bad:
        raise ValidationFailed("Unknown events", details={"events": bad}, code="invalid_events")
    return sorted(set(events))


@router.get("/webhooks/events")
def webhook_events(p: Principal = Depends(require(ADMIN))) -> dict[str, str]:
    return webhook_service.EVENTS


@router.get("/webhooks")
def list_webhooks(p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    rows = db.scalars(select(WebhookEndpoint).where(WebhookEndpoint.tenant_id == p.tenant_id)
                      .order_by(WebhookEndpoint.created_at))
    return [webhook_service.endpoint_out(e) for e in rows]


@router.post("/webhooks", status_code=201, dependencies=[Depends(require_module("webhooks"))])
def create_webhook(body: WebhookIn, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    secret = webhook_service.new_secret()
    ep = WebhookEndpoint(tenant_id=p.tenant_id, url=webhook_service.validate_url(body.url), description=body.description,
                         events=_check_events(body.events), is_active=body.is_active, created_by=p.user.id,
                         secret_encrypted=webhook_service.encrypt_secret(secret))
    db.add(ep)
    db.flush()
    p.audit(db, "webhook.created", resource_type="webhook", resource_id=ep.id, details={"url": ep.url, "events": ep.events})
    db.commit()
    return webhook_service.endpoint_out(ep, secret=secret)


@router.put("/webhooks/{webhook_id}")
def update_webhook(webhook_id: uuid.UUID, body: WebhookIn, p: Principal = Depends(require(ADMIN)),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    ep = get_owned(db, WebhookEndpoint, p.tenant_id, webhook_id, label="Webhook")
    ep.url, ep.description = webhook_service.validate_url(body.url), body.description
    ep.events, ep.is_active = _check_events(body.events), body.is_active
    p.audit(db, "webhook.updated", resource_type="webhook", resource_id=ep.id, details={"url": ep.url})
    db.commit()
    return webhook_service.endpoint_out(ep)


@router.delete("/webhooks/{webhook_id}", response_model=Message)
def delete_webhook(webhook_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> Message:
    ep = get_owned(db, WebhookEndpoint, p.tenant_id, webhook_id, label="Webhook")
    db.delete(ep)
    p.audit(db, "webhook.deleted", resource_type="webhook", resource_id=webhook_id)
    db.commit()
    return Message(message="Webhook deleted")


@router.post("/webhooks/{webhook_id}/test")
def test_webhook(webhook_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    ep = get_owned(db, WebhookEndpoint, p.tenant_id, webhook_id, label="Webhook")
    d = WebhookDelivery(tenant_id=p.tenant_id, endpoint_id=ep.id, event="ping", status="pending", attempts=0,
                        payload={"event": "ping", "created_at": datetime.now(UTC).isoformat(),
                                 "tenant_id": str(p.tenant_id), "data": {"message": "Test Doctasens AI"}})
    db.add(d)
    db.commit()
    status = webhook_service.deliver(p.tenant_id, d.id)
    db.expire_all()
    d = db.get(WebhookDelivery, d.id)
    return {"status": status, "response_status": d.response_status if d else None, "error": d.error if d else None}


@router.get("/webhooks/{webhook_id}/deliveries")
def deliveries(webhook_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function"),
               limit: int = Query(50, ge=1, le=200)) -> list[dict[str, Any]]:
    ep = get_owned(db, WebhookEndpoint, p.tenant_id, webhook_id, label="Webhook")
    rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.endpoint_id == ep.id)
                      .order_by(WebhookDelivery.created_at.desc()).limit(limit))
    return [{"id": str(d.id), "event": d.event, "status": d.status, "attempts": d.attempts,
             "response_status": d.response_status, "error": d.error, "next_attempt_at": d.next_attempt_at,
             "delivered_at": d.delivered_at, "created_at": d.created_at} for d in rows]


@router.post("/webhooks/deliveries/{delivery_id}/redeliver")
def redeliver(delivery_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    d = get_owned(db, WebhookDelivery, p.tenant_id, delivery_id, label="Delivery")
    d.status, d.next_attempt_at = "pending", None
    db.commit()
    return {"status": webhook_service.deliver(p.tenant_id, d.id)}


# ------------------------------------------------------------------ connectors
class ConnectorIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(max_length=30)  # validated against connector_service.KINDS
    config: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict, description="Write-only. Omit a key to keep the stored value.")
    target_folder_id: uuid.UUID | None = None
    document_type_id: uuid.UUID | None = None
    tags: list[str] = Field(default_factory=list, max_length=10)
    poll_minutes: int = Field(default=15, ge=5, le=1440)
    is_active: bool = True


@router.get("/connectors/kinds")
def connector_kinds(p: Principal = Depends(require("connector:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Import sources, with whether the Pilot enabled each one for this organisation."""
    from app.services.license_service import module_enabled

    return {k: {**v, "enabled": module_enabled(db, p.tenant_id, f"connector.{k}")} for k, v in connector_service.KINDS.items()}


@router.get("/connectors")
def list_connectors(p: Principal = Depends(require("connector:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    rows = db.scalars(select(Connector).where(Connector.tenant_id == p.tenant_id).order_by(Connector.name))
    return [connector_service.connector_out(c) for c in rows]


def _apply(db: Session, c: Connector, body: ConnectorIn, tenant_id: uuid.UUID) -> None:
    existing = connector_service.unseal(c) if c.secrets_encrypted and c.kind == body.kind else None
    config, secret_values = connector_service.validate(
        db, tenant_id, body.kind, body.config, body.secrets, body.target_folder_id, body.document_type_id, existing)
    c.name, c.kind, c.config = body.name.strip(), body.kind, config
    c.secrets_encrypted = connector_service.seal(secret_values)
    c.target_folder_id, c.document_type_id = body.target_folder_id, body.document_type_id
    c.tags = [t.strip().lower()[:80] for t in body.tags if t.strip()]
    c.poll_minutes, c.is_active = body.poll_minutes, body.is_active


@router.post("/connectors", status_code=201)
def create_connector(body: ConnectorIn, p: Principal = Depends(require("connector:create")),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    check_module(db, p.tenant_id, f"connector.{body.kind}")
    c = Connector(tenant_id=p.tenant_id, created_by=p.user.id, name=body.name, kind=body.kind, config={})
    _apply(db, c, body, p.tenant_id)
    db.add(c)
    db.flush()
    p.audit(db, "connector.created", resource_type="connector", resource_id=c.id, details={"kind": c.kind, "name": c.name})
    db.commit()
    return connector_service.connector_out(c)


@router.put("/connectors/{connector_id}")
def update_connector(connector_id: uuid.UUID, body: ConnectorIn, p: Principal = Depends(require("connector:update")),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    c = get_owned(db, Connector, p.tenant_id, connector_id, label="Connector")
    _apply(db, c, body, p.tenant_id)
    p.audit(db, "connector.updated", resource_type="connector", resource_id=c.id)
    db.commit()
    return connector_service.connector_out(c)


@router.delete("/connectors/{connector_id}", response_model=Message)
def delete_connector(connector_id: uuid.UUID, p: Principal = Depends(require("connector:delete")),
                     db: Session = Depends(get_db, scope="function")) -> Message:
    c = get_owned(db, Connector, p.tenant_id, connector_id, label="Connector")
    db.delete(c)
    p.audit(db, "connector.deleted", resource_type="connector", resource_id=connector_id)
    db.commit()
    return Message(message="Connector deleted")


@router.post("/connectors/{connector_id}/run")
def run_connector(connector_id: uuid.UUID, p: Principal = Depends(require("connector:update")),
                  db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    c = get_owned(db, Connector, p.tenant_id, connector_id, label="Connector")
    check_module(db, p.tenant_id, f"connector.{c.kind}")
    p.audit(db, "connector.run_requested", resource_type="connector", resource_id=c.id)
    db.commit()
    return connector_service.run(p.tenant_id, c.id)


@router.get("/connectors/{connector_id}/items")
def connector_items(connector_id: uuid.UUID, p: Principal = Depends(require("connector:read")),
                    db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    c = get_owned(db, Connector, p.tenant_id, connector_id, label="Connector")
    rows = db.scalars(select(ConnectorItem).where(ConnectorItem.connector_id == c.id)
                      .order_by(ConnectorItem.created_at.desc()).limit(200))
    return [{"external_id": i.external_id, "name": i.name, "status": i.status, "detail": i.detail,
             "document_id": str(i.document_id) if i.document_id else None, "created_at": i.created_at} for i in rows]
