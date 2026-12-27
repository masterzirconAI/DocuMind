"""Tenant administration: members and roles."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, ValidationFailed
from app.database.session import get_db
from app.models import Permission, Role
from app.schemas.common import Message
from app.schemas.identity import MemberCreate, MemberOut, MemberUpdate, RoleBrief, RoleOut, RoleUpsert, UserOut
from app.security.context import Principal, require
from app.services import user_service

router = APIRouter(tags=["Users & roles"])


def _assert_can_grant(db: Session, p: Principal, role_codes: list[str]) -> None:
    """Anti-escalation: without user:administer you may only grant roles whose
    permissions are a subset of your own."""
    if p.can("user:administer"):
        return
    roles = db.scalars(select(Role).where(Role.tenant_id == p.tenant_id, Role.code.in_(role_codes))).all()
    for role in roles:
        extra = {rp.permission_code for rp in role.permissions} - p.permissions
        if extra:
            raise Forbidden(f"You cannot grant the role '{role.code}'", code="privilege_escalation",
                            details={"exceeding_permissions": sorted(extra)})


def _member_out(m, roles, **extra) -> MemberOut:  # type: ignore[no-untyped-def]
    return MemberOut(user=UserOut.model_validate(m.user), status=m.status, department=m.department,
                     job_title=m.job_title, roles=[RoleBrief.model_validate(r) for r in roles], joined_at=m.created_at,
                     **extra)


@router.get("/users", response_model=list[MemberOut])
def list_users(p: Principal = Depends(require("user:read")), db: Session = Depends(get_db, scope="function")) -> list[MemberOut]:
    from datetime import UTC, datetime

    from app.services import user_admin_service

    counts = user_admin_service.active_session_counts(db, p.tenant_id)
    lic = user_admin_service.licences_by_user(db, p.tenant_id)
    phones = user_admin_service.phone_counts(db, p.tenant_id)
    now = datetime.now(UTC)
    return [_member_out(m, roles, mobile_devices=phones.get(m.user_id, 0),
                        active_sessions=counts.get(m.user_id, 0), licences=sorted(lic.get(m.user_id, [])),
                        locked_until=m.user.locked_until if m.user.locked_until and m.user.locked_until > now else None)
            for m, roles in user_service.list_members(db, p.tenant_id)]


@router.post("/users", response_model=MemberOut, status_code=201)
def create_user(body: MemberCreate, p: Principal = Depends(require("user:create")),
                db: Session = Depends(get_db, scope="function")) -> MemberOut:
    _assert_can_grant(db, p, body.role_codes)
    m = user_service.add_member(db, p.tenant_id, email=body.email, full_name=body.full_name, password=body.password,
                                department=body.department, job_title=body.job_title, role_codes=body.role_codes)
    invitation: dict = {}
    if not m.user.password_hash:  # no password chosen yet → invitation link (e-mailed, or returned to the admin)
        from app.services import token_service

        invitation = token_service.send_invitation(db, m.user, p.tenant_id, p.user.full_name)
    p.audit(db, "user.added", resource_type="user", resource_id=m.user_id,
            details={"email": m.user.email, "roles": body.role_codes, "invitation": invitation.get("invitation_status")})
    roles = dict((mm.user_id, r) for mm, r in user_service.list_members(db, p.tenant_id))
    return _member_out(m, roles.get(m.user_id, []), **invitation)


@router.post("/users/{user_id}/invite")
def resend_invitation(user_id: uuid.UUID, p: Principal = Depends(require("user:create")), db: Session = Depends(get_db, scope="function")) -> dict:
    from app.services import token_service

    m = user_service.get_member(db, p.tenant_id, user_id)
    if m.user.password_hash:
        raise ValidationFailed("This user already has a password — use a password reset instead", code="already_active")
    out = token_service.send_invitation(db, m.user, p.tenant_id, p.user.full_name)
    p.audit(db, "user.invitation_sent", resource_type="user", resource_id=user_id, details={"status": out["invitation_status"]})
    db.commit()
    return out


@router.patch("/users/{user_id}", response_model=MemberOut)
def update_user(user_id: uuid.UUID, body: MemberUpdate, p: Principal = Depends(require("user:update")),
                db: Session = Depends(get_db, scope="function")) -> MemberOut:
    if body.role_codes is not None:
        _assert_can_grant(db, p, body.role_codes)
    if body.email is not None and not p.can("user:administer"):
        raise Forbidden("Changing a sign-in e-mail requires the user administration permission", code="forbidden")
    m = user_service.update_member(db, p.tenant_id, user_id, p.user.id, full_name=None, status=body.status,
                                   department=body.department, job_title=body.job_title, role_codes=body.role_codes)
    changes = user_service.change_identity(db, m.user, email=body.email, full_name=body.full_name, locale=body.locale,
                                           tenant_id=p.tenant_id, actor_id=p.user.id)
    details = body.model_dump(exclude_none=True, exclude={"email", "full_name", "locale"}, mode="json") | changes
    p.audit(db, "user.updated", resource_type="user", resource_id=user_id, details=details)
    if "email" in changes:
        p.audit(db, "user.email_changed", resource_type="user", resource_id=user_id, details=changes["email"])
    roles = dict((mm.user_id, r) for mm, r in user_service.list_members(db, p.tenant_id))
    return _member_out(m, roles.get(user_id, []))


class SetPassword(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@router.post("/users/{user_id}/password", response_model=Message)
def set_password(user_id: uuid.UUID, body: SetPassword, p: Principal = Depends(require("user:administer")),
                 db: Session = Depends(get_db, scope="function")) -> Message:
    user_service.set_member_password(db, p.tenant_id, user_id, body.password)
    p.audit(db, "user.password_set_by_admin", resource_type="user", resource_id=user_id)
    return Message(message="Password updated")


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: uuid.UUID, p: Principal = Depends(require("user:administer")),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    """Generate a temporary password (shown once), force a change at next login and close every session."""
    from app.services import access_service

    m = user_service.get_member(db, p.tenant_id, user_id)
    if user_service.belongs_elsewhere(user_id, p.tenant_id):
        raise ValidationFailed("This account belongs to several organisations: ask the platform support to reset it",
                               code="multi_tenant_account")
    password = access_service.reset_password(db, m.user)
    p.audit(db, "user.password_reset_by_admin", resource_type="user", resource_id=user_id)
    return {"temporary_password": password}


@router.delete("/users/{user_id}", response_model=Message)
def remove_user(user_id: uuid.UUID, p: Principal = Depends(require("user:delete")),
                db: Session = Depends(get_db, scope="function")) -> Message:
    user_service.remove_member(db, p.tenant_id, user_id, p.user.id)
    p.audit(db, "user.removed", resource_type="user", resource_id=user_id)
    return Message(message="User removed from the organisation")


# ------------------------------------------------------------------ roles
def _assert_subset(p: Principal, permissions: list[str]) -> None:
    extra = set(permissions) - p.permissions
    if extra:
        raise Forbidden("A role cannot hold permissions you do not have", code="privilege_escalation",
                        details={"exceeding_permissions": sorted(extra)})


def _role_out(role: Role) -> RoleOut:
    return RoleOut(id=role.id, code=role.code, name=role.name, description=role.description,
                   is_system=role.is_system, permissions=sorted(p.permission_code for p in role.permissions),
                   document_type_scope=role.document_type_scope)


@router.get("/roles", response_model=list[RoleOut])
def list_roles(p: Principal = Depends(require("role:read")), db: Session = Depends(get_db, scope="function")) -> list[RoleOut]:
    return [_role_out(r) for r in db.scalars(select(Role).where(Role.tenant_id == p.tenant_id).order_by(Role.name))]


@router.get("/permissions")
def list_permissions(p: Principal = Depends(require("role:read")), db: Session = Depends(get_db, scope="function")) -> list[dict]:
    return [{"code": x.code, "resource": x.resource, "action": x.action}
            for x in db.scalars(select(Permission).order_by(Permission.resource, Permission.action))]


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(body: RoleUpsert, p: Principal = Depends(require("role:create")),
                db: Session = Depends(get_db, scope="function")) -> RoleOut:
    _assert_subset(p, body.permissions)
    role = user_service.upsert_role(db, p.tenant_id, role_id=None, code=body.code, name=body.name,
                                    description=body.description, permissions=body.permissions)
    _apply_scope(db, p, role, body.document_type_scope)
    p.audit(db, "role.created", resource_type="role", resource_id=role.id, details={"permissions": body.permissions})
    return _role_out(role)


@router.put("/roles/{role_id}", response_model=RoleOut)
def update_role(role_id: uuid.UUID, body: RoleUpsert, p: Principal = Depends(require("role:update")),
                db: Session = Depends(get_db, scope="function")) -> RoleOut:
    _assert_subset(p, body.permissions)
    role = user_service.upsert_role(db, p.tenant_id, role_id=role_id, code=body.code, name=body.name,
                                    description=body.description, permissions=body.permissions)
    _apply_scope(db, p, role, body.document_type_scope)
    p.audit(db, "role.permissions_changed", resource_type="role", resource_id=role.id,
            details={"permissions": body.permissions})
    return _role_out(role)


def _apply_scope(db: Session, p: Principal, role: Role, scope: list[str] | None) -> None:
    """Access matrix: which document types the role's members may see (validated against the tenant's types)."""
    from app.models import DocumentType
    from app.security.doc_access import UNCLASSIFIED

    if scope is None:
        role.document_type_scope = None
        return
    ids = [s for s in scope if s != UNCLASSIFIED]
    try:
        parsed = {uuid.UUID(i) for i in ids}
    except ValueError as exc:
        raise ValidationFailed("Invalid document type id in the access matrix", code="invalid_scope") from exc
    known = set(db.scalars(select(DocumentType.id).where(DocumentType.tenant_id == p.tenant_id,
                                                         DocumentType.id.in_(parsed))))
    if known != parsed:
        raise ValidationFailed("Unknown document type in the access matrix", code="invalid_scope")
    role.document_type_scope = sorted(str(i) for i in parsed) + ([UNCLASSIFIED] if UNCLASSIFIED in scope else [])
    db.flush()


@router.delete("/roles/{role_id}", response_model=Message)
def delete_role(role_id: uuid.UUID, p: Principal = Depends(require("role:delete")),
                db: Session = Depends(get_db, scope="function")) -> Message:
    user_service.delete_role(db, p.tenant_id, role_id)
    p.audit(db, "role.deleted", resource_type="role", resource_id=role_id)
    return Message(message="Role deleted")



# ------------------------------------------------------------------ sessions, unlock, per-user licences
class LicencesIn(BaseModel):
    modules: list[str] = Field(default_factory=list, max_length=50)


@router.get("/users/{user_id}/sessions")
def user_sessions(user_id: uuid.UUID, p: Principal = Depends(require("user:update")), db: Session = Depends(get_db, scope="function")) -> list[dict]:
    from app.services import user_admin_service

    return user_admin_service.sessions(db, p.tenant_id, user_id)


@router.delete("/users/{user_id}/sessions")
def close_all_sessions(user_id: uuid.UUID, p: Principal = Depends(require("user:update")), db: Session = Depends(get_db, scope="function")) -> dict:
    from app.services import user_admin_service

    n = user_admin_service.revoke(db, p.tenant_id, user_id, None)
    p.audit(db, "user.sessions_revoked", resource_type="user", resource_id=user_id, details={"count": n})
    return {"revoked": n}


@router.delete("/users/{user_id}/sessions/{session_id}")
def close_session(user_id: uuid.UUID, session_id: uuid.UUID, p: Principal = Depends(require("user:update")),
                  db: Session = Depends(get_db, scope="function")) -> dict:
    from app.services import user_admin_service

    n = user_admin_service.revoke(db, p.tenant_id, user_id, session_id)
    p.audit(db, "user.session_revoked", resource_type="user", resource_id=user_id, details={"session_id": str(session_id)})
    return {"revoked": n}


@router.post("/users/{user_id}/unlock")
def unlock_user(user_id: uuid.UUID, p: Principal = Depends(require("user:update")), db: Session = Depends(get_db, scope="function")) -> dict:
    from app.services import user_admin_service

    user = user_admin_service.unlock(db, p.tenant_id, user_id)
    p.audit(db, "user.unlocked", resource_type="user", resource_id=user_id, details={"email": user.email})
    return {"unlocked": True}


@router.delete("/users/{user_id}/devices")
def reset_phones(user_id: uuid.UUID, p: Principal = Depends(require("user:administer")), db: Session = Depends(get_db, scope="function")) -> dict:
    from app.services import user_admin_service

    user, n = user_admin_service.reset_phones(db, p.tenant_id, user_id)
    p.audit(db, "user.devices_reset", resource_type="user", resource_id=user_id, details={"email": user.email, "count": n})
    return {"removed": n}


@router.get("/licences/seats")
def licence_seats(p: Principal = Depends(require("user:read")), db: Session = Depends(get_db, scope="function")) -> list[dict]:
    from app.services import user_admin_service

    return user_admin_service.seats(db, p.tenant_id)


@router.put("/users/{user_id}/licences")
def put_user_licences(user_id: uuid.UUID, body: LicencesIn, p: Principal = Depends(require("user:update")),
                      db: Session = Depends(get_db, scope="function")) -> dict:
    from app.services import user_admin_service

    mods = user_admin_service.set_licences(db, p.tenant_id, user_id, body.modules, p.user.id)
    p.audit(db, "user.licences_changed", resource_type="user", resource_id=user_id, details={"modules": mods})
    return {"licences": mods}


# ------------------------------------------------------------------ Excel import (background, live progress)
def _grantable(db: Session, p: Principal) -> tuple[list, set[str]]:
    from sqlalchemy import select

    from app.models import Role

    roles = list(db.scalars(select(Role).where(Role.tenant_id == p.tenant_id).order_by(Role.name)))
    ok = {r.code for r in roles if not ({rp.permission_code for rp in r.permissions} - p.permissions)}
    return roles, ok


@router.get("/users/import/template")
def import_template(p: Principal = Depends(require("user:create")), db: Session = Depends(get_db, scope="function")) -> Response:
    from app.services import user_import_service

    roles, ok = _grantable(db, p)
    data = user_import_service.template_xlsx([r for r in roles if r.code in ok])
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="modele-import-utilisateurs.xlsx"'})


@router.post("/users/import", status_code=202)
async def import_users(background: BackgroundTasks, file: UploadFile = File(...), send_invitations: bool = Form(True),
                       p: Principal = Depends(require("user:create")), db: Session = Depends(get_db, scope="function")) -> dict:
    from app.models import UserImportJob
    from app.services import user_import_service

    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        from app.core.errors import ValidationFailed

        raise ValidationFailed("The file must be 5 MB or less", code="file_too_large")
    roles, ok = _grantable(db, p)
    rows = user_import_service.parse(file.filename or "import.xlsx", data, roles, ok)
    user_import_service.plan(db, p.tenant_id, rows, {r.code: r.name for r in roles}, p.user.id)
    job = UserImportJob(tenant_id=p.tenant_id, file_name=(file.filename or "import.xlsx")[:255], status="pending_review",
                        send_invitations=send_invitations, total=len(rows), rows=rows, results=[], created_by=p.user.id)
    db.add(job)
    db.flush()
    p.audit(db, "user.import_analysed", resource_type="user_import", resource_id=job.id,
            details={"file": job.file_name, "rows": len(rows)})
    return user_import_service.view(job, with_rows=True)


def _job(db: Session, p: Principal, job_id: uuid.UUID):  # type: ignore[no-untyped-def]
    from app.core.errors import NotFound
    from app.models import UserImportJob

    job = db.get(UserImportJob, job_id)
    if job is None or job.tenant_id != p.tenant_id:
        raise NotFound("Import not found")
    return job


@router.post("/users/import/jobs/{job_id}/confirm", status_code=202)
def confirm_import(job_id: uuid.UUID, background: BackgroundTasks, p: Principal = Depends(require("user:create")),
                   db: Session = Depends(get_db, scope="function")) -> dict:
    """The administrator reviewed the planned actions: run them in the background."""
    from app.core.errors import Conflict
    from app.services import user_import_service

    job = _job(db, p, job_id)
    if job.status != "pending_review":
        raise Conflict("This import is no longer waiting for confirmation", code="import_not_pending")
    job.status = "queued"
    p.audit(db, "user.import_started", resource_type="user_import", resource_id=job.id,
            details={"file": job.file_name, "rows": job.total})
    db.commit()  # the background task reads the job from its own session
    background.add_task(user_import_service.run, job.id, p.tenant_id, p.user.full_name)
    return user_import_service.view(job)


@router.post("/users/import/jobs/{job_id}/cancel")
def cancel_import(job_id: uuid.UUID, p: Principal = Depends(require("user:create")), db: Session = Depends(get_db, scope="function")) -> dict:
    from app.core.errors import Conflict
    from app.services import user_import_service

    job = _job(db, p, job_id)
    if job.status != "pending_review":
        raise Conflict("Only an import waiting for confirmation can be cancelled", code="import_not_pending")
    job.status = "cancelled"
    p.audit(db, "user.import_cancelled", resource_type="user_import", resource_id=job.id)
    return user_import_service.view(job, with_rows=True)


@router.get("/users/import/jobs")
def import_jobs(p: Principal = Depends(require("user:create")), db: Session = Depends(get_db, scope="function")) -> list[dict]:
    from sqlalchemy import select

    from app.models import UserImportJob
    from app.services import user_import_service

    jobs = db.scalars(select(UserImportJob).where(UserImportJob.tenant_id == p.tenant_id)
                      .order_by(UserImportJob.created_at.desc()).limit(10)).all()
    return [user_import_service.view(j, with_results=False) for j in jobs]


@router.get("/users/import/jobs/{job_id}")
def import_job(job_id: uuid.UUID, p: Principal = Depends(require("user:create")), db: Session = Depends(get_db, scope="function")) -> dict:
    from app.services import user_import_service

    job = _job(db, p, job_id)
    return user_import_service.view(job, with_rows=job.status in ("pending_review", "cancelled"))
