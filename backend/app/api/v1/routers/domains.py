"""Authorised e-mail domains: the tenant admin claims and verifies them; the Pilot adds, approves and removes them."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.database.session import get_db, set_session_tenant
from app.models import Tenant
from app.security.context import Principal, require, require_platform
from app.services import domain_service

router = APIRouter(tags=["Domains"])
MANAGE = "tenant_settings:administer"


class DomainIn(BaseModel):
    domain: str = Field(min_length=3, max_length=253)


# ------------------------------------------------------------------ tenant administrator
@router.get("/tenant/domains")
def my_domains(p: Principal = Depends(require("user:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return domain_service.list_domains(db, p.tenant_id)


@router.post("/tenant/domains", status_code=201)
def claim(body: DomainIn, p: Principal = Depends(require(MANAGE)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    row = domain_service.add(db, p.tenant_id, body.domain, actor_id=p.user.id, by_platform=False)
    p.audit(db, "tenant.domain_added", resource_type="tenant_domain", resource_id=row.id, details={"domain": row.domain})
    return next(d for d in domain_service.list_domains(db, p.tenant_id) if d["id"] == row.id)


@router.post("/tenant/domains/{domain_id}/verify")
def verify(domain_id: uuid.UUID, p: Principal = Depends(require(MANAGE)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    row = domain_service.verify(db, p.tenant_id, domain_id)
    p.audit(db, "tenant.domain_verified", resource_type="tenant_domain", resource_id=row.id,
            details={"domain": row.domain, "by": "dns"})
    return next(d for d in domain_service.list_domains(db, p.tenant_id) if d["id"] == row.id)


@router.delete("/tenant/domains/{domain_id}")
def remove(domain_id: uuid.UUID, p: Principal = Depends(require(MANAGE)), db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    name = domain_service.remove(db, p.tenant_id, domain_id)
    p.audit(db, "tenant.domain_removed", resource_type="tenant_domain", resource_id=domain_id, details={"domain": name})
    return {"removed": name}


@router.get("/tenant/domains/{domain_id}/people")
def people(domain_id: uuid.UUID, p: Principal = Depends(require("user:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return domain_service.domain_people(db, p.tenant_id, domain_id)


@router.post("/tenant/domains/{domain_id}/people/{user_id}/attach", status_code=201)
def attach(domain_id: uuid.UUID, user_id: uuid.UUID, p: Principal = Depends(require("user:create")),
           db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    m = domain_service.attach(db, p.tenant_id, domain_id, user_id)
    p.audit(db, "tenant.domain_user_attached", resource_type="user", resource_id=user_id)
    return {"status": m.status.value}


# ------------------------------------------------------------------ Pilot
def _tenant(db: Session, tenant_id: uuid.UUID) -> Tenant:
    set_session_tenant(db, None, bypass_rls=True)
    t = db.get(Tenant, tenant_id)
    if t is None:
        raise NotFound("Tenant not found")
    return t


@router.get("/platform/tenants/{tenant_id}/domains")
def pilot_domains(tenant_id: uuid.UUID, _: Principal = Depends(require_platform("platform:read")),
                  db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return domain_service.list_domains(db, _tenant(db, tenant_id).id)


@router.post("/platform/tenants/{tenant_id}/domains", status_code=201)
def pilot_add(tenant_id: uuid.UUID, body: DomainIn, p: Principal = Depends(require_platform("platform:administer")),
              db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    t = _tenant(db, tenant_id)
    row = domain_service.add(db, t.id, body.domain, actor_id=p.user.id, by_platform=True)
    p.audit(db, "platform.tenant_domain_added", tenant_id=None, resource_type="tenant_domain", resource_id=row.id,
            details={"tenant": t.slug, "domain": row.domain})
    return next(d for d in domain_service.list_domains(db, t.id) if d["id"] == row.id)


@router.post("/platform/tenants/{tenant_id}/domains/{domain_id}/approve")
def pilot_approve(tenant_id: uuid.UUID, domain_id: uuid.UUID,
                  p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    t = _tenant(db, tenant_id)
    row = domain_service.approve(db, t.id, domain_id)
    p.audit(db, "platform.tenant_domain_approved", tenant_id=None, resource_type="tenant_domain", resource_id=row.id,
            details={"tenant": t.slug, "domain": row.domain})
    return next(d for d in domain_service.list_domains(db, t.id) if d["id"] == row.id)


@router.delete("/platform/tenants/{tenant_id}/domains/{domain_id}")
def pilot_remove(tenant_id: uuid.UUID, domain_id: uuid.UUID,
                 p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    t = _tenant(db, tenant_id)
    name = domain_service.remove(db, t.id, domain_id)
    p.audit(db, "platform.tenant_domain_removed", tenant_id=None, resource_type="tenant_domain", resource_id=domain_id,
            details={"tenant": t.slug, "domain": name})
    return {"removed": name}


@router.get("/platform/tenants/{tenant_id}/domains/{domain_id}/people")
def pilot_people(tenant_id: uuid.UUID, domain_id: uuid.UUID, _: Principal = Depends(require_platform("platform:read")),
                 db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return domain_service.domain_people(db, _tenant(db, tenant_id).id, domain_id)
