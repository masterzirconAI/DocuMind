"""Check-out follow-up: counts for the built-in filters, alerts for the participants, alert delay (admin)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.security import doc_access
from app.security.context import Principal, require
from app.services import checkout_service

router = APIRouter(prefix="/checkouts", tags=["Check-out"])


@router.get("")
def summary(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict:
    """Extracted documents: total, past the alert delay, mine; plus the overdue ones I take part in (alerts)."""
    return checkout_service.summary(db, p.tenant_id, p.user.id, doc_access.condition(db))


class SettingsIn(BaseModel):
    alert_hours: int = Field(ge=1, le=720)


@router.get("/settings")
def get_settings(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict:
    return {"alert_hours": checkout_service.alert_hours(db, p.tenant_id)}


@router.put("/settings")
def put_settings(body: SettingsIn, p: Principal = Depends(require("tenant_settings:administer")),
                 db: Session = Depends(get_db, scope="function")) -> dict:
    hours = checkout_service.set_alert_hours(db, p.tenant_id, body.alert_hours)
    p.audit(db, "checkout.settings_updated", resource_type="tenant", details={"alert_hours": hours})
    return {"alert_hours": hours}
