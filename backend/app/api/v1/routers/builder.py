"""Smart Structure Builder and Smart Workflow Builder.

The same endpoints exist twice: ``/builder/...`` for an organisation's administrator (its own tenant) and
``/platform/tenants/{tenant_id}/builder/...`` for the Pilot (any organisation). Drafts never touch the live configuration;
only ``publish`` does, after the reviewer has seen the errors, the changes and the security recommendations.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.database.session import get_db, set_session_tenant
from app.models import Tenant
from app.security.context import Principal, require, require_platform
from app.services import builder_security
from app.services import structure_builder as sb
from app.services import workflow_builder as wb

router = APIRouter(tags=["Smart Builder"])
ADMIN = require("tenant_settings:administer")
PILOT = require_platform("platform:administer")
MAX_UPLOAD = 8 * 1024 * 1024


@dataclass
class Ctx:
    tenant_id: uuid.UUID
    service_id: uuid.UUID | None
    user_id: uuid.UUID
    by: str
    principal: Principal

    def audit(self, db: Session, action: str, **details: Any) -> None:
        self.principal.audit(db, action, tenant_id=self.tenant_id, resource_type="builder", details=details)


def _tenant_ctx(p: Principal) -> Ctx:
    return Ctx(p.tenant_id, p.service_id, p.user.id, p.user.full_name or p.user.email, p)


def _pilot_ctx(db: Session, p: Principal, tenant_id: uuid.UUID) -> Ctx:
    set_session_tenant(db, None, bypass_rls=True)
    if db.get(Tenant, tenant_id) is None:
        raise NotFound("Tenant not found")
    set_session_tenant(db, tenant_id)
    db.info["service_id"] = None
    return Ctx(tenant_id, None, p.user.id, f"Pilote · {p.user.full_name or p.user.email}", p)


class StartIn(BaseModel):
    origin: Literal["current", "empty", "previous"] = "current"


class PromptIn(BaseModel):
    request: str = Field(min_length=1, max_length=4000)
    index: int | None = None  # workflow builder: modify this workflow of the draft


class PublishIn(BaseModel):
    expected_updated_at: str | None = None
    confirm: bool = False
    indexes: list[int] | None = None


class WfStartIn(BaseModel):
    workflow_id: uuid.UUID | None = None


async def _read(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise ValidationFailed("Fichier trop volumineux (8 Mo au plus)", code="too_large")
    return data


# ================================================================================================ handlers
def s_get(db: Session, c: Ctx) -> dict[str, Any]:
    d = sb.get_draft(db, c.tenant_id)
    prev = sb._setting(db, c.tenant_id, sb.PREVIOUS_KEY)
    return {"draft": d, "review": sb.review(db, c.tenant_id, d) if d else None, "ai": sb.ai_available(db, c.tenant_id),
            "kinds": [{"value": k, "label": sb.KIND_LABELS[k]} for k in sb.KINDS],
            "previous": {"at": prev.get("at"), "by": prev.get("by")} if isinstance(prev, dict) else None}


def s_start(db: Session, c: Ctx, body: StartIn) -> dict[str, Any]:
    sb.start(db, c.tenant_id, body.origin, by=c.by)
    c.audit(db, "builder.structure_draft_started", origin=body.origin)
    return s_get(db, c)


def s_put(db: Session, c: Ctx, body: dict[str, Any]) -> dict[str, Any]:
    if sb.get_draft(db, c.tenant_id) is None and not body:
        raise ValidationFailed("Aucun brouillon")
    sb.save_draft(db, c.tenant_id, body, by=c.by, action="Modification à la main")
    return s_get(db, c)


def s_prompt(db: Session, c: Ctx, body: PromptIn) -> dict[str, Any]:
    sb.from_prompt(db, c.tenant_id, c.user_id, body.request, by=c.by)
    c.audit(db, "builder.structure_prompt", request=body.request[:300])
    return s_get(db, c)


def s_import(db: Session, c: Ctx, data: bytes, filename: str, use_ai: bool, instructions: str) -> dict[str, Any]:
    res = sb.from_file(db, c.tenant_id, c.user_id, data, filename, by=c.by, use_ai=use_ai, instructions=instructions)
    c.audit(db, "builder.structure_import", file=filename[:120], ai=res["used_ai"], sheets=len(res["sheets"]))
    return {**s_get(db, c), "import": {k: res[k] for k in ("sheets", "used_ai", "notes")}}


def s_security_ai(db: Session, c: Ctx) -> list[dict[str, Any]]:
    d = sb.get_draft(db, c.tenant_id)
    if d is None:
        raise ValidationFailed("Aucun brouillon")
    return builder_security.ai_recommendations(db, c.tenant_id, c.user_id, "structure",
                                               {k: d[k] for k in ("mode", "document_types", "object_types", "folders")})


def s_publish(db: Session, c: Ctx, body: PublishIn) -> dict[str, Any]:
    if not body.confirm:
        raise ValidationFailed("Confirmez que vous avez vérifié les changements", code="confirm_required")
    res = sb.publish(db, c.tenant_id, service_id=c.service_id, user_id=c.user_id, by=c.by, expected_updated_at=body.expected_updated_at)
    c.audit(db, "builder.structure_published", stats=res["stats"], changes=[f"{x['action']}:{x['entity']}:{x['code']}" for x in res["changes"]][:80])
    return res


def s_discard(db: Session, c: Ctx) -> dict[str, Any]:
    sb.discard(db, c.tenant_id)
    c.audit(db, "builder.structure_draft_discarded")
    return s_get(db, c)


def w_get(db: Session, c: Ctx) -> dict[str, Any]:
    d = wb.get_draft(db, c.tenant_id)
    return {"draft": d, "review": wb.review(db, c.tenant_id, d) if d else None, "ai": sb.ai_available(db, c.tenant_id)}


def w_start(db: Session, c: Ctx, body: WfStartIn) -> dict[str, Any]:
    wb.start(db, c.tenant_id, by=c.by, workflow_id=str(body.workflow_id) if body.workflow_id else None)
    return w_get(db, c)


def w_put(db: Session, c: Ctx, body: dict[str, Any]) -> dict[str, Any]:
    wb.save_draft(db, c.tenant_id, body, by=c.by, action="Modification à la main")
    return w_get(db, c)


def w_prompt(db: Session, c: Ctx, body: PromptIn) -> dict[str, Any]:
    wb.from_prompt(db, c.tenant_id, c.user_id, body.request, by=c.by, index=body.index)
    c.audit(db, "builder.workflow_prompt", request=body.request[:300])
    return w_get(db, c)


def w_import(db: Session, c: Ctx, data: bytes, filename: str, instructions: str) -> dict[str, Any]:
    res = wb.from_file(db, c.tenant_id, c.user_id, data, filename, by=c.by, instructions=instructions)
    c.audit(db, "builder.workflow_import", file=filename[:120], ai=res["used_ai"], workflows=res["added"])
    return {**w_get(db, c), "import": {k: res[k] for k in ("used_ai", "notes", "added")}}


def w_security_ai(db: Session, c: Ctx) -> list[dict[str, Any]]:
    d = wb.get_draft(db, c.tenant_id)
    if d is None:
        raise ValidationFailed("Aucun brouillon")
    return builder_security.ai_recommendations(db, c.tenant_id, c.user_id, "workflow", {"workflows": d["workflows"]})


def w_publish(db: Session, c: Ctx, body: PublishIn) -> dict[str, Any]:
    if not body.confirm:
        raise ValidationFailed("Confirmez que vous avez vérifié les changements", code="confirm_required")
    res = wb.publish(db, c.tenant_id, service_id=c.service_id, user_id=c.user_id, by=c.by,
                     expected_updated_at=body.expected_updated_at, indexes=body.indexes)
    c.audit(db, "builder.workflows_published", workflows=res["published"])
    return res


def w_discard(db: Session, c: Ctx) -> dict[str, Any]:
    wb.discard(db, c.tenant_id)
    return w_get(db, c)


# ================================================================================================ tenant routes
@router.get("/builder/structure")
def t_s_get(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_get(db, _tenant_ctx(p))


@router.post("/builder/structure/start")
def t_s_start(body: StartIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_start(db, _tenant_ctx(p), body)


@router.put("/builder/structure")
def t_s_put(body: dict[str, Any], p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_put(db, _tenant_ctx(p), body)


@router.post("/builder/structure/prompt")
def t_s_prompt(body: PromptIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_prompt(db, _tenant_ctx(p), body)


@router.post("/builder/structure/import")
async def t_s_import(file: UploadFile = File(...), use_ai: bool = Form(True), instructions: str = Form(""),
                     p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_import(db, _tenant_ctx(p), await _read(file), file.filename or "import.xlsx", use_ai, instructions)


@router.post("/builder/structure/security-ai")
def t_s_sec(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return s_security_ai(db, _tenant_ctx(p))


@router.post("/builder/structure/publish")
def t_s_publish(body: PublishIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_publish(db, _tenant_ctx(p), body)


@router.delete("/builder/structure")
def t_s_discard(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_discard(db, _tenant_ctx(p))


@router.get("/builder/workflows")
def t_w_get(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_get(db, _tenant_ctx(p))


@router.post("/builder/workflows/start")
def t_w_start(body: WfStartIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_start(db, _tenant_ctx(p), body)


@router.put("/builder/workflows")
def t_w_put(body: dict[str, Any], p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_put(db, _tenant_ctx(p), body)


@router.post("/builder/workflows/prompt")
def t_w_prompt(body: PromptIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_prompt(db, _tenant_ctx(p), body)


@router.post("/builder/workflows/import")
async def t_w_import(file: UploadFile = File(...), instructions: str = Form(""), p: Principal = Depends(ADMIN),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_import(db, _tenant_ctx(p), await _read(file), file.filename or "workflow.xlsx", instructions)


@router.post("/builder/workflows/security-ai")
def t_w_sec(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return w_security_ai(db, _tenant_ctx(p))


@router.post("/builder/workflows/publish")
def t_w_publish(body: PublishIn, p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_publish(db, _tenant_ctx(p), body)


@router.delete("/builder/workflows")
def t_w_discard(p: Principal = Depends(ADMIN), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_discard(db, _tenant_ctx(p))


# ================================================================================================ Pilot routes
P = "/platform/tenants/{tenant_id}/builder"


@router.get(P + "/structure")
def p_s_get(tenant_id: uuid.UUID, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_get(db, _pilot_ctx(db, p, tenant_id))


@router.post(P + "/structure/start")
def p_s_start(tenant_id: uuid.UUID, body: StartIn, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_start(db, _pilot_ctx(db, p, tenant_id), body)


@router.put(P + "/structure")
def p_s_put(tenant_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_put(db, _pilot_ctx(db, p, tenant_id), body)


@router.post(P + "/structure/prompt")
def p_s_prompt(tenant_id: uuid.UUID, body: PromptIn, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_prompt(db, _pilot_ctx(db, p, tenant_id), body)


@router.post(P + "/structure/import")
async def p_s_import(tenant_id: uuid.UUID, file: UploadFile = File(...), use_ai: bool = Form(True), instructions: str = Form(""),
                     p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    data = await _read(file)
    return s_import(db, _pilot_ctx(db, p, tenant_id), data, file.filename or "import.xlsx", use_ai, instructions)


@router.post(P + "/structure/security-ai")
def p_s_sec(tenant_id: uuid.UUID, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return s_security_ai(db, _pilot_ctx(db, p, tenant_id))


@router.post(P + "/structure/publish")
def p_s_publish(tenant_id: uuid.UUID, body: PublishIn, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_publish(db, _pilot_ctx(db, p, tenant_id), body)


@router.delete(P + "/structure")
def p_s_discard(tenant_id: uuid.UUID, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return s_discard(db, _pilot_ctx(db, p, tenant_id))


@router.get(P + "/workflows")
def p_w_get(tenant_id: uuid.UUID, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_get(db, _pilot_ctx(db, p, tenant_id))


@router.post(P + "/workflows/start")
def p_w_start(tenant_id: uuid.UUID, body: WfStartIn, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_start(db, _pilot_ctx(db, p, tenant_id), body)


@router.put(P + "/workflows")
def p_w_put(tenant_id: uuid.UUID, body: dict[str, Any], p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_put(db, _pilot_ctx(db, p, tenant_id), body)


@router.post(P + "/workflows/prompt")
def p_w_prompt(tenant_id: uuid.UUID, body: PromptIn, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_prompt(db, _pilot_ctx(db, p, tenant_id), body)


@router.post(P + "/workflows/import")
async def p_w_import(tenant_id: uuid.UUID, file: UploadFile = File(...), instructions: str = Form(""), p: Principal = Depends(PILOT),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    data = await _read(file)
    return w_import(db, _pilot_ctx(db, p, tenant_id), data, file.filename or "workflow.xlsx", instructions)


@router.post(P + "/workflows/security-ai")
def p_w_sec(tenant_id: uuid.UUID, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return w_security_ai(db, _pilot_ctx(db, p, tenant_id))


@router.post(P + "/workflows/publish")
def p_w_publish(tenant_id: uuid.UUID, body: PublishIn, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_publish(db, _pilot_ctx(db, p, tenant_id), body)


@router.delete(P + "/workflows")
def p_w_discard(tenant_id: uuid.UUID, p: Principal = Depends(PILOT), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return w_discard(db, _pilot_ctx(db, p, tenant_id))
