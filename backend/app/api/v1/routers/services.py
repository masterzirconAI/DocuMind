"""Manage organisational services inside the active tenant."""

from __future__ import annotations

import re
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.database.session import get_db
from app.models import (
    BusinessObject,
    DocumentType,
    MembershipStatus,
    ObjectType,
    ServiceResourceShare,
    TenantService,
    TenantServiceMember,
    UserTenant,
)
from app.repositories.base import get_owned
from app.security.context import Principal, require

router = APIRouter(prefix="/services", tags=["Tenant services"])


class ServiceCreate(BaseModel):
    code: str = Field(min_length=2, max_length=60, pattern=r"^[A-Za-z][A-Za-z0-9_]*$")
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


@router.get("/mine")
def my_services(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> list[dict]:
    """Active services the current user is assigned to — feeds the service selector of every member."""
    rows = db.scalars(
        select(TenantService)
        .join(TenantServiceMember, (TenantServiceMember.service_id == TenantService.id)
              & (TenantServiceMember.tenant_id == TenantService.tenant_id))
        .where(TenantService.tenant_id == p.tenant_id, TenantService.is_active.is_(True),
               TenantServiceMember.user_id == p.user.id)
        .order_by(TenantService.name)
    ).all()
    return [{"id": str(s.id), "code": s.code, "name": s.name, "description": s.description} for s in rows]


@router.get("")
def list_services(
    p: Principal = Depends(require("service:read")),
    db: Session = Depends(get_db, scope="function"),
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
    db: Session = Depends(get_db, scope="function"),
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
    db: Session = Depends(get_db, scope="function"),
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
    db: Session = Depends(get_db, scope="function"),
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
    db: Session = Depends(get_db, scope="function"),
) -> dict:
    service = get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    # Service removal is explicit; tenant documents and other tenant data are never deleted.
    service.is_active = False
    p.audit(db, "service.deactivated", resource_type="tenant_service", resource_id=service.id)
    db.commit()
    return {"message": "Service deactivated"}



class ServiceResourceShareIn(BaseModel):
    resource_kind: str = Field(pattern=r"^(document_type|object_type|business_object)$")
    resource_id: uuid.UUID


@router.post("/{service_id}/shares", status_code=201)
def share_reference_resource(service_id: uuid.UUID, body: ServiceResourceShareIn,
                             p: Principal = Depends(require("service:update")),
                             db: Session = Depends(get_db, scope="function")) -> dict:
    target = get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    model = {"document_type": DocumentType, "object_type": ObjectType,
             "business_object": BusinessObject}[body.resource_kind]
    source = db.scalar(select(model).where(model.tenant_id == p.tenant_id, model.id == body.resource_id))
    if source is None or source.service_id is None:
        raise ValidationFailed("Only an existing service-owned reference can be shared", code="invalid_share")
    if source.service_id == target.id:
        raise ValidationFailed("A resource is already visible in its owning service", code="invalid_share")
    existing = db.scalar(select(ServiceResourceShare).where(
        ServiceResourceShare.tenant_id == p.tenant_id, ServiceResourceShare.service_id == target.id,
        ServiceResourceShare.resource_kind == body.resource_kind,
        ServiceResourceShare.resource_id == body.resource_id,
    ))
    if existing is None:
        existing = ServiceResourceShare(tenant_id=p.tenant_id, service_id=target.id,
                                        resource_kind=body.resource_kind, resource_id=body.resource_id,
                                        created_by=p.user.id)
        db.add(existing)
        db.flush()
    p.audit(db, "service.resource_shared", resource_type=body.resource_kind, resource_id=body.resource_id,
            details={"target_service_id": str(target.id)})
    return {"id": str(existing.id), "service_id": str(target.id), "resource_kind": body.resource_kind,
            "resource_id": str(body.resource_id)}


@router.delete("/{service_id}/shares/{share_id}")
def revoke_reference_share(service_id: uuid.UUID, share_id: uuid.UUID,
                           p: Principal = Depends(require("service:update")),
                           db: Session = Depends(get_db, scope="function")) -> dict:
    get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    row = db.scalar(select(ServiceResourceShare).where(
        ServiceResourceShare.tenant_id == p.tenant_id, ServiceResourceShare.service_id == service_id,
        ServiceResourceShare.id == share_id,
    ))
    if row is None:
        from app.core.errors import NotFound
        raise NotFound("Service share not found")
    db.delete(row)
    p.audit(db, "service.resource_share_revoked", resource_type=row.resource_kind, resource_id=row.resource_id,
            details={"target_service_id": str(service_id)})
    return {"revoked": True}



@router.get("/{service_id}/socles/catalog")
def list_socle_catalog(service_id: uuid.UUID, p: Principal = Depends(require("service:read")),
                       db: Session = Depends(get_db, scope="function")) -> list[dict]:
    get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    from app.services.socle_installer import CATALOG, load_manifest

    result = []
    for path in sorted(CATALOG.glob("*/v1.json")):
        manifest, digest = load_manifest(path.parent.name)
        result.append({"code": manifest["id"], "name": manifest["name"], "version": manifest["version"],
                       "description": manifest.get("description"), "manifest_hash": digest,
                       "dependencies": manifest.get("dependencies", [])})
    return result


@router.get("/{service_id}/socles")
def list_socle_installations(service_id: uuid.UUID, p: Principal = Depends(require("service:read")),
                             db: Session = Depends(get_db, scope="function")) -> list[dict]:
    from app.models import SocleInstallation

    get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    rows = db.scalars(select(SocleInstallation).where(SocleInstallation.tenant_id == p.tenant_id,
                                                      SocleInstallation.service_id == service_id)
                      .order_by(SocleInstallation.created_at))
    return [{"id": str(r.id), "socle_code": r.socle_code, "catalog_version": r.catalog_version,
             "status": r.status.value if hasattr(r.status, "value") else r.status,
             "completed_at": r.completed_at.isoformat() if r.completed_at else None,
             "last_error": r.last_error} for r in rows]


@router.post("/{service_id}/socles/{socle_code}/preview")
def preview_socle_installation(service_id: uuid.UUID, socle_code: str,
                               p: Principal = Depends(require("service:update")),
                               db: Session = Depends(get_db, scope="function")) -> dict:
    get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    from app.services.socle_installer import preview

    return preview(db, p.tenant_id, service_id, socle_code)


@router.post("/{service_id}/socles/{socle_code}/install")
def install_socle(service_id: uuid.UUID, socle_code: str,
                  p: Principal = Depends(require("service:update")),
                  db: Session = Depends(get_db, scope="function")) -> dict:
    get_owned(db, TenantService, p.tenant_id, service_id, label="Service")
    from app.services.socle_installer import install

    result = install(db, p.tenant_id, service_id, socle_code)
    p.audit(db, "socle.installation_applied", resource_type="socle", resource_id=None,
            details={"service_id": str(service_id), "socle_code": socle_code,
                     "installation_id": result.get("installation_id"), "status": result.get("status")})
    db.commit()
    return result
