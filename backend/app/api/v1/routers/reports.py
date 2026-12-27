"""Reporting module: personal reports, organisation reports (admins) and shared reports approved by an admin.

Rules
- Everyone with ``report:read`` sees organisation reports (``scope=tenant``) addressed to them, read-only.
- ``report:create``: build personal reports. ``report:share``: ask to share one; the share becomes visible to its
  audience only once an administrator (``report:administer``) approves it. An admin's own shares are approved at once.
- Editing an approved shared report sends it back to approval. Organisation reports are editable by admins only.
- A report always runs with the viewer's rights (document-type access matrix included).
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.database.session import get_db
from app.models import Report, RolePermission, User, UserRole
from app.schemas.common import Message
from app.security.context import Principal, require
from app.services import report_service
from app.services.license_service import require_module
from app.services.notification_service import notify
from app.services.report_service import ReportDefinition
from app.services.view_service import _principals

router = APIRouter(prefix="/reports", tags=["Reporting"], dependencies=[Depends(require_module("reporting"))])
ADMIN, SHARE, CREATE = "report:administer", "report:share", "report:create"


class ReportIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    scope: Literal["personal", "tenant"] = "personal"
    definition: ReportDefinition
    pinned: bool = False
    position: int = 0
    audience: list[dict[str, Any]] | None = Field(default=None, description="Organisation reports: null = everyone")


class ShareIn(BaseModel):
    audience: list[dict[str, Any]] | None = Field(
        default=None, description="[{kind: user|role|group, id}] or [{kind: tenant}] for the whole organisation; null = stop sharing")


class DecisionIn(BaseModel):
    approve: bool
    comment: str | None = Field(default=None, max_length=1000)


def _audience(db: Session, p: Principal, audience: list[dict[str, Any]] | None) -> list[dict[str, str]] | None:
    from app.services.workflow_service import _check_assignee

    if not audience:
        return None
    if any(a.get("kind") == "tenant" for a in audience):
        return [{"kind": "tenant", "id": "*"}]
    return [_check_assignee(db, p.tenant_id, a, "Audience") for a in audience[:50]]


def _visible(r: Report, p: Principal, me: set[tuple[str, str]]) -> bool:
    if r.owner_id == p.user.id:
        return True
    reach = not r.audience or any(a.get("kind") == "tenant" or (a.get("kind"), str(a.get("id"))) in me for a in r.audience)
    if r.scope == "tenant":
        return reach
    if r.share_status == "approved" and r.audience:
        return reach
    return r.share_status == "pending" and p.can(ADMIN)  # admins see what awaits their decision


def _out(r: Report, p: Principal, names: dict[uuid.UUID, str]) -> dict[str, Any]:
    mine = r.owner_id == p.user.id
    editable = (r.scope == "tenant" and p.can(ADMIN)) or (r.scope == "personal" and mine)
    return {"id": str(r.id), "name": r.name, "description": r.description, "scope": r.scope, "audience": r.audience,
            "definition": r.definition, "pinned": r.pinned, "position": r.position, "owner_name": names.get(r.owner_id),
            "is_mine": mine, "can_edit": editable, "share_status": r.share_status, "share_comment": r.share_comment,
            "share_decided_at": r.share_decided_at, "last_run_at": r.last_run_at, "updated_at": r.updated_at,
            "shared_with_me": not mine and r.scope == "personal" and r.share_status == "approved"}


def _names(db: Session, rows: list[Report]) -> dict[uuid.UUID, str]:
    ids = {r.owner_id for r in rows}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()) if ids else {}


def _get(db: Session, p: Principal, report_id: uuid.UUID) -> Report:
    r = db.scalar(select(Report).where(Report.id == report_id, Report.tenant_id == p.tenant_id))
    if r is None or not _visible(r, p, _principals(db, p.tenant_id, p.user.id)):
        raise NotFound("Report not found")
    return r


def _report_admins(db: Session, tenant_id: uuid.UUID) -> list[uuid.UUID]:
    roles = select(RolePermission.role_id).where(RolePermission.tenant_id == tenant_id, RolePermission.permission_code == ADMIN)
    return list(db.scalars(select(UserRole.user_id).where(UserRole.tenant_id == tenant_id, UserRole.role_id.in_(roles)).distinct()))


@router.get("/catalogue")
def catalogue(p: Principal = Depends(require("report:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return report_service.catalogue(db, p.tenant_id)


@router.get("")
def list_reports(p: Principal = Depends(require("report:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    me = _principals(db, p.tenant_id, p.user.id)
    rows = [r for r in db.scalars(select(Report).where(Report.tenant_id == p.tenant_id)
                                  .order_by(Report.scope.desc(), Report.position, Report.name)) if _visible(r, p, me)]
    names = _names(db, rows)
    return [_out(r, p, names) for r in rows]


class ReportAssistIn(BaseModel):
    request: str = Field(min_length=1, max_length=2000)


@router.post("/assist")
def assist_report(body: ReportAssistIn, p: Principal = Depends(require("report:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    """Describe a report in plain French: the AI proposes the definition, the platform computes it with your rights.
    Save it afterwards (POST /reports) and share it like any report."""
    from app.services.prompt_builders import report_from_prompt

    out = report_from_prompt(db, p, body.request)
    p.audit(db, "report.assisted", details={"request": body.request[:300]})
    return out


@router.post("/preview")
def preview(body: ReportDefinition, p: Principal = Depends(require("report:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return report_service.run(db, p.tenant_id, p.user.id, body)


@router.post("", status_code=201)
def create(body: ReportIn, p: Principal = Depends(require(CREATE)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    if body.scope == "tenant" and not p.can(ADMIN):
        raise Forbidden("Only administrators publish organisation reports")
    body.definition.check()
    r = Report(tenant_id=p.tenant_id, owner_id=p.user.id, name=body.name, description=body.description, scope=body.scope,
               definition=body.definition.model_dump(mode="json"), pinned=body.pinned, position=body.position,
               audience=_audience(db, p, body.audience) if body.scope == "tenant" else None,
               share_status="approved" if body.scope == "tenant" else "none")
    db.add(r)
    db.flush()
    p.audit(db, "report.created", resource_type="report", resource_id=r.id, details={"scope": r.scope})
    db.commit()
    return _out(r, p, {p.user.id: p.user.full_name})


@router.get("/pending")
def pending(p: Principal = Depends(require(ADMIN)), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(Report).where(Report.tenant_id == p.tenant_id, Report.share_status == "pending")
                           .order_by(Report.updated_at)))
    names = _names(db, rows)
    return [_out(r, p, names) for r in rows]


@router.get("/{report_id}")
def get_report(report_id: uuid.UUID, p: Principal = Depends(require("report:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = _get(db, p, report_id)
    return _out(r, p, _names(db, [r]))


@router.put("/{report_id}")
def update(report_id: uuid.UUID, body: ReportIn, p: Principal = Depends(require(CREATE)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = _get(db, p, report_id)
    if r.scope == "tenant":
        if not p.can(ADMIN):
            raise Forbidden("Organisation reports can only be changed by an administrator")
    elif r.owner_id != p.user.id:
        raise Forbidden("Only the author can change this report — duplicate it to make your own version")
    if body.scope != r.scope:
        raise ValidationFailed("The scope of a report cannot change; duplicate it instead")
    body.definition.check()
    r.name, r.description, r.pinned, r.position = body.name, body.description, body.pinned, body.position
    r.definition = body.definition.model_dump(mode="json")
    if r.scope == "tenant":
        r.audience = _audience(db, p, body.audience)
    elif r.share_status in ("approved", "rejected") and r.audience and not p.can(ADMIN):
        r.share_status, r.share_decided_by, r.share_decided_at = "pending", None, None  # changed → re-approval
        notify(db, p.tenant_id, _report_admins(db, p.tenant_id), kind="report_share",
               title=f"Rapport modifié à re-valider : « {r.name} »", body=f"Par {p.user.full_name}", link="/reports?tab=pending")
    p.audit(db, "report.updated", resource_type="report", resource_id=r.id)
    db.commit()
    return _out(r, p, _names(db, [r]))


@router.delete("/{report_id}", response_model=Message)
def delete(report_id: uuid.UUID, p: Principal = Depends(require("report:read")), db: Session = Depends(get_db, scope="function")) -> Message:
    r = _get(db, p, report_id)
    if not ((r.scope == "tenant" and p.can(ADMIN)) or (r.scope == "personal" and (r.owner_id == p.user.id or p.can(ADMIN)))):
        raise Forbidden("You cannot delete this report")
    p.audit(db, "report.deleted", resource_type="report", resource_id=r.id, details={"name": r.name})
    db.delete(r)
    db.commit()
    return Message(message="Report deleted")


@router.post("/{report_id}/duplicate", status_code=201)
def duplicate(report_id: uuid.UUID, p: Principal = Depends(require(CREATE)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    src = _get(db, p, report_id)
    r = Report(tenant_id=p.tenant_id, owner_id=p.user.id, name=f"{src.name} (copie)"[:160], description=src.description,
               scope="personal", definition=dict(src.definition), share_status="none")
    db.add(r)
    db.flush()
    db.commit()
    return _out(r, p, {p.user.id: p.user.full_name})


@router.put("/{report_id}/share")
def share(report_id: uuid.UUID, body: ShareIn, p: Principal = Depends(require(SHARE)), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = _get(db, p, report_id)
    if r.scope != "personal" or r.owner_id != p.user.id:
        raise Forbidden("Only the author can share a personal report")
    r.audience = _audience(db, p, body.audience)
    r.share_comment = None
    if not r.audience:
        r.share_status = "none"
    elif p.can(ADMIN):
        r.share_status, r.share_decided_by, r.share_decided_at = "approved", p.user.id, datetime.now(UTC)
    else:
        r.share_status, r.share_decided_by, r.share_decided_at = "pending", None, None
        notify(db, p.tenant_id, _report_admins(db, p.tenant_id), kind="report_share",
               title=f"Demande de partage du rapport « {r.name} »", body=f"Par {p.user.full_name}", link="/reports?tab=pending")
    p.audit(db, "report.share_requested", resource_type="report", resource_id=r.id,
            details={"audience": r.audience, "status": r.share_status})
    db.commit()
    return _out(r, p, _names(db, [r]))


@router.post("/{report_id}/share-decision")
def share_decision(report_id: uuid.UUID, body: DecisionIn, p: Principal = Depends(require(ADMIN)),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = _get(db, p, report_id)
    if r.share_status != "pending":
        raise ValidationFailed("This report is not awaiting approval")
    r.share_status = "approved" if body.approve else "rejected"
    r.share_decided_by, r.share_decided_at, r.share_comment = p.user.id, datetime.now(UTC), body.comment
    notify(db, p.tenant_id, [r.owner_id], kind="report_share",
           title=f"Partage du rapport « {r.name} » {'approuvé' if body.approve else 'refusé'}", body=body.comment,
           link=f"/reports?id={r.id}")
    p.audit(db, "report.share_decided", resource_type="report", resource_id=r.id, details={"approve": body.approve})
    db.commit()
    return _out(r, p, _names(db, [r]))


@router.get("/{report_id}/run")
def run_report(report_id: uuid.UUID, p: Principal = Depends(require("report:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = _get(db, p, report_id)
    result = report_service.run(db, p.tenant_id, p.user.id, ReportDefinition.model_validate(r.definition))
    if r.owner_id == p.user.id:
        r.last_run_at = datetime.now(UTC)
        db.commit()
    return result


@router.get("/{report_id}/export.csv")
def export_csv(report_id: uuid.UUID, p: Principal = Depends(require("report:read")), db: Session = Depends(get_db, scope="function")) -> StreamingResponse:
    r = _get(db, p, report_id)
    res = report_service.run(db, p.tenant_id, p.user.id, ReportDefinition.model_validate(r.definition))
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Clé", "Valeur", *res["series"]])
    for row in res["rows"]:
        w.writerow([row["label"], row["value"], *[row["series"].get(s, 0) for s in res["series"]]])
    p.audit(db, "report.exported", resource_type="report", resource_id=r.id)
    db.commit()
    safe = "".join(c if c.isalnum() else "_" for c in r.name)[:60] or "rapport"
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{safe}.csv"'})
