"""Manage organisational services inside the active tenant."""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.database.session import get_db
from app.models import MembershipStatus, TenantService, TenantServiceMember, UserTenant
from app.repositories.base import get_owned
from app.security.context import Principal, require

router = APIRouter(prefix="/services", tags=["Tenant services"])


class ServiceCreate(BaseModel):
    code: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z][A-Za-z0-9_]*$")
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)


class ServiceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class ServiceMembersReplace(BaseModel):
    user_ids: list[uuid.UUID] = Field(max_length=2000)


_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,59}$")


def _out(db: Session, service: TenantService) -> dict:
    member_ids = db.scalars(
        select(TenantServiceMember.user_id)
        .where(TenantServiceMember.tenant_id == service.tenant_id,
               TenantServiceMember.service_id == service.id)
        .order_by(TenantServiceMember.created_at)
    ).all()
    return {
        "id": str(service.id),
        "code": service.code,
        "name": service.name,
        "description": service.description,
        "is_active": service.is_active,
        "member_ids": [str(uid) for uid in member_ids],
        "created_at": service.created_at.isoformat(),
        "updated_at": service.updated_at.isoformat(),
    }


@router.get("")
def list_services(
    p: Principal = Depends(require("service:read")),
    db: Session = Depends(get_db),
) -> list[dict]:
    services = db.scalars(
        select(TenantService)
        .where(TenantService.tenant_id == p.tenant_id)
        .order_by(TenantService.name)
    ).all()
    return [_out(db, item) for item in services]


@router.post("", status_code=201)
def create_service(
    body: ServiceCreate,
    p: Principal = Depends(require("service:create")),
    db: Session = Depends(get_db),
) -> dict:
    code = body.code.strip().upper()
    name = body.name.strip()
    description = body.description
    if not _CODE.fullmatch(code) or not name or len(name) > 160:
        raise ValidationFailed("Provide a valid service code and name", code="invalid_service")
    if description is not None and (not isinstance(description, str) or len(description) > 1000):
        raise ValidationFailed("Description must be at most 1000 characters", code="invalid_service")
    if db.scalar(select(TenantService.id).where(
        TenantService.tenant_id == p.tenant_id, TenantService.code == code
    )):
        raise Conflict("A service with this code already exists", code="service_exists")
    service = TenantService(
        tenant_id=p.tenant_id, code=code, name=name, description=description
    )
    db.add(service)
    db.flush()
    p.audit(db, "service.created", resource_type="tenant_service", resource_id=service.id,
            details={"code": code})
    db.commit()
    return _out(db, service)


@router.put("/{service_id}")
def update_service(
    service_id: uuid.UUID,
    body: ServiceUpdate,
    p: Principal = Depends(require("service:update")),
    db: Session = Depends(get_db),
) -> dict:
    service = get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    values = body.model_dump(exclude_unset=True)
    name = values.get("name", service.name)
    description = values.get("description", service.description)
    is_active = values.get("is_active", service.is_active)
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 160:
        raise ValidationFailed("Provide a valid service name", code="invalid_service")
    if description is not None and (not isinstance(description, str) or len(description) > 1000):
        raise ValidationFailed("Description must be at most 1000 characters", code="invalid_service")
    if not isinstance(is_active, bool):
        raise ValidationFailed("is_active must be a boolean", code="invalid_service")
    service.name, service.description, service.is_active = name.strip(), description, is_active
    p.audit(db, "service.updated", resource_type="tenant_service", resource_id=service.id)
    db.commit()
    return _out(db, service)


@router.put("/{service_id}/members")
def replace_service_members(
    service_id: uuid.UUID,
    body: ServiceMembersReplace,
    p: Principal = Depends(require("service:manage_members")),
    db: Session = Depends(get_db),
) -> dict:
    service = get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    user_ids = set(body.user_ids)
    active_members = set(db.scalars(
        select(UserTenant.user_id).where(
            UserTenant.tenant_id == p.tenant_id,
            UserTenant.status == MembershipStatus.active,
            UserTenant.user_id.in_(user_ids),
        )
    ).all()) if user_ids else set()
    if active_members != user_ids:
        raise ValidationFailed("Every service member must be an active tenant member", code="invalid_member")
    current = {
        row.user_id: row for row in db.scalars(
            select(TenantServiceMember).where(
                TenantServiceMember.tenant_id == p.tenant_id,
                TenantServiceMember.service_id == service.id,
            )
        )
    }
    for uid, row in current.items():
        if uid not in user_ids:
            db.delete(row)
    for uid in user_ids - set(current):
        db.add(TenantServiceMember(
            tenant_id=p.tenant_id, service_id=service.id, user_id=uid
        ))
    p.audit(db, "service.members_replaced", resource_type="tenant_service", resource_id=service.id,
            details={"member_count": len(user_ids)})
    db.commit()
    return _out(db, service)


@router.delete("/{service_id}")
def delete_service(
    service_id: uuid.UUID,
    p: Principal = Depends(require("service:delete")),
    db: Session = Depends(get_db),
) -> dict:
    service = get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    # Service removal is explicit; tenant documents and other tenant data are never deleted.
    service.is_active = False
    p.audit(db, "service.deactivated", resource_type="tenant_service", resource_id=service.id)
    db.commit()
    return {"message": "Service deactivated"}
