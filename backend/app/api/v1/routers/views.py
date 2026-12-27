"""Document views: shared filters configured by tenant admins + personal filters per user."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import DocumentView, ViewScope
from app.schemas.common import Message
from app.schemas.views import DefaultViewIn, DocumentFilters, DocumentViewIn, DocumentViewOut, ViewsResponse
from app.security.context import Principal, require
from app.services import view_service

router = APIRouter(prefix="/document-views", tags=["Document views"])
ADMIN = "document_view:administer"


def _out(v: DocumentView, p: Principal) -> DocumentViewOut:
    mine = v.scope == ViewScope.personal and v.owner_id == p.user.id
    return DocumentViewOut(
        id=v.id, name=v.name, description=v.description, icon=v.icon, scope=v.scope,
        filters=DocumentFilters.model_validate(v.filters), is_default=v.is_default, position=v.position,
        is_mine=mine, can_edit=mine or (v.scope == ViewScope.tenant and p.can(ADMIN)),
        audience=v.audience, shared_with_me=v.scope == ViewScope.personal and not mine,
    )


def _set_audience(db: Session, p: Principal, view: DocumentView, audience: list | None) -> None:
    """Members can share their own views with colleagues (users, roles, security groups) of the same tenant."""
    from app.services.workflow_service import _check_assignee

    if view.scope == ViewScope.personal and view.owner_id != p.user.id:
        return
    view.audience = [_check_assignee(db, p.tenant_id, a, "Audience") for a in audience] if audience else None
    db.flush()


@router.get("", response_model=ViewsResponse)
def list_views(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> ViewsResponse:
    views = view_service.visible_views(db, p.tenant_id, p.user.id)
    default_id, source = view_service.resolve_default(db, p.tenant_id, p.user.id, views)
    return ViewsResponse(views=[_out(v, p) for v in views], default_view_id=default_id, default_source=source)


class AssistIn(BaseModel):
    request: str = Field(min_length=1, max_length=2000)


@router.post("/assist")
def assist_filter(body: AssistIn, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Describe a filter in plain French: the AI proposes criteria, the platform checks them with your rights and counts
    the documents. Save it afterwards as a personal view (POST /views)."""
    from app.services.prompt_builders import filter_from_prompt

    out = filter_from_prompt(db, p, body.request)
    p.audit(db, "document_view.assisted", details={"request": body.request[:300], "total": out["total"]})
    return out


@router.post("", response_model=DocumentViewOut, status_code=201)
def create_view(body: DocumentViewIn, p: Principal = Depends(require("document:read")),
                db: Session = Depends(get_db, scope="function")) -> DocumentViewOut:
    view = view_service.create_view(db, p.tenant_id, p.user.id, p.can(ADMIN),
                                    **body.model_dump(exclude={"filters", "audience"}), filters=body.filters)
    _set_audience(db, p, view, body.audience)
    p.audit(db, "document_view.created", resource_type="document_view", resource_id=view.id,
            details={"scope": view.scope.value, "name": view.name, "default": view.is_default})
    return _out(view, p)


@router.put("/{view_id}", response_model=DocumentViewOut)
def update_view(view_id: uuid.UUID, body: DocumentViewIn, p: Principal = Depends(require("document:read")),
                db: Session = Depends(get_db, scope="function")) -> DocumentViewOut:
    view = view_service.update_view(db, p.tenant_id, p.user.id, p.can(ADMIN), view_id,
                                    **body.model_dump(exclude={"filters", "audience"}), filters=body.filters)
    _set_audience(db, p, view, body.audience)
    p.audit(db, "document_view.updated", resource_type="document_view", resource_id=view.id,
            details={"scope": view.scope.value, "default": view.is_default})
    return _out(view, p)


@router.delete("/{view_id}", response_model=Message)
def delete_view(view_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                db: Session = Depends(get_db, scope="function")) -> Message:
    view_service.delete_view(db, p.tenant_id, p.user.id, p.can(ADMIN), view_id)
    p.audit(db, "document_view.deleted", resource_type="document_view", resource_id=view_id)
    return Message(message="View deleted")


@router.put("/me/default", response_model=Message)
def set_my_default(body: DefaultViewIn, p: Principal = Depends(require("document:read")),
                   db: Session = Depends(get_db, scope="function")) -> Message:
    view_service.set_user_default(db, p.tenant_id, p.user.id, body.view_id)
    return Message(message="Default view saved")


@router.delete("/me/default", response_model=Message)
def reset_my_default(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> Message:
    view_service.set_user_default(db, p.tenant_id, p.user.id, None, reset=True)
    return Message(message="Back to the organisation default")
