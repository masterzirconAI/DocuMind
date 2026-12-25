"""Tenant administrator: where the organisation's new documents are stored (platform, R2, S3, Azure Blob, Azure Files)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.security.context import Principal, require
from app.services import storage_profile_service as svc

router = APIRouter(prefix="/tenant/storage", tags=["Storage"])
ADMIN = "tenant_settings:administer"


class ProfileIn(BaseModel):
    name: str = Field(default="", max_length=120)
    provider: Literal["r2", "s3", "azure_blob", "azure_files"]
    settings: dict[str, str] = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict)


class ProfilePatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    settings: dict[str, str] = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict)


class ChoiceIn(BaseModel):
    profile_id: uuid.UUID | None = None  # None = platform storage


@router.get("")
def overview(p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return svc.overview(db, p.tenant_id)


@router.post("/profiles", status_code=201)
def create(body: ProfileIn, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    row = svc.create(db, p.tenant_id, name=body.name, provider=body.provider, settings=body.settings,
                     secrets=body.secrets, actor_id=p.user.id)
    p.audit(db, "storage.profile_created", resource_type="storage_profile", resource_id=row.id,
            details={"provider": row.provider, "name": row.name})
    return svc.view(db, row)


@router.patch("/profiles/{profile_id}")
def update(profile_id: uuid.UUID, body: ProfilePatch, p: Principal = Depends(require(ADMIN)),
           db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    row = svc.update(db, p.tenant_id, profile_id, name=body.name, settings=body.settings, secrets=body.secrets)
    p.audit(db, "storage.profile_updated", resource_type="storage_profile", resource_id=row.id,
            details={"secrets_changed": bool(body.secrets)})
    return svc.view(db, row)


@router.post("/profiles/{profile_id}/test")
def test(profile_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = svc.test(db, p.tenant_id, profile_id)
    p.audit(db, "storage.profile_tested", resource_type="storage_profile", resource_id=profile_id,
            outcome="success" if out.get("status") == "CONNECTED" else "failure", details={"status": out.get("status")})
    return out


@router.post("/choice")
def choose(body: ChoiceIn, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    out = svc.choose(db, p.tenant_id, body.profile_id)
    p.audit(db, "storage.choice_changed", resource_type="storage_profile", resource_id=body.profile_id,
            details={"target": str(body.profile_id) if body.profile_id else "platform"})
    return out


@router.delete("/profiles/{profile_id}")
def delete(profile_id: uuid.UUID, p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    name = svc.delete(db, p.tenant_id, profile_id)
    p.audit(db, "storage.profile_deleted", resource_type="storage_profile", resource_id=profile_id, details={"name": name})
    return {"deleted": name}
