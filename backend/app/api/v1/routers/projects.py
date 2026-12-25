"""Project management API (module ``projects``)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.database.session import get_db
from app.models import (
    Project,
    ProjectDailyNote,
    ProjectMember,
    ProjectMilestone,
    ProjectRisk,
    ProjectSprint,
    ProjectTask,
    ProjectTaskDependency,
    ResourceAssignment,
    User,
)
from app.security.context import Principal, require
from app.services import project_service as ps
from app.services.license_service import require_module

router = APIRouter(prefix="/projects", tags=["projects"], dependencies=[Depends(require_module("projects"))])

Methodology = Literal["v_cycle", "scrum", "kanban", "hybrid"]
Status = Literal["planned", "active", "on_hold", "completed", "cancelled"]
Kind = Literal["epic", "story", "task", "bug", "deliverable"]
TaskStatus = Literal["backlog", "todo", "in_progress", "review", "blocked", "done"]


class ProjectIn(BaseModel):
    code: str = Field(min_length=2, max_length=12, pattern=r"^[A-Za-z][A-Za-z0-9]*$")
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    methodology: Methodology = "scrum"
    status: Status = "planned"
    start_date: date | None = None
    end_date: date | None = None
    budget_amount: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    hourly_rate: Decimal | None = Field(default=None, ge=0)
    sprint_length_days: int = Field(default=14, ge=1, le=60)
    folder_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _dates(self) -> ProjectIn:
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be after start_date")
        return self


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    methodology: Methodology | None = None
    status: Status | None = None
    start_date: date | None = None
    end_date: date | None = None
    budget_amount: Decimal | None = Field(default=None, ge=0)
    spent_amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    hourly_rate: Decimal | None = Field(default=None, ge=0)
    sprint_length_days: int | None = Field(default=None, ge=1, le=60)
    folder_id: uuid.UUID | None = None


class MemberIn(BaseModel):
    role: Literal["manager", "member", "viewer"] = "member"
    weekly_capacity_hours: Decimal | None = Field(default=None, ge=0, le=80)
    skills: list[str] | None = Field(default=None, max_length=30)


class TaskIn(BaseModel):
    kind: Kind = "task"
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=20_000)
    acceptance_criteria: str | None = Field(default=None, max_length=10_000)
    status: TaskStatus = "backlog"
    priority: int = Field(default=3, ge=1, le=4)
    assignee_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None
    sprint_id: uuid.UUID | None = None
    milestone_id: uuid.UUID | None = None
    story_points: int | None = Field(default=None, ge=0, le=100)
    estimate_hours: Decimal | None = Field(default=None, ge=0, le=10_000)
    spent_hours: Decimal = Field(default=Decimal(0), ge=0, le=10_000)
    start_date: date | None = None
    due_date: date | None = None
    tags: list[str] = Field(default_factory=list, max_length=20)


class TaskUpdate(BaseModel):
    kind: Kind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=20_000)
    acceptance_criteria: str | None = Field(default=None, max_length=10_000)
    status: TaskStatus | None = None
    priority: int | None = Field(default=None, ge=1, le=4)
    assignee_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None
    sprint_id: uuid.UUID | None = None
    milestone_id: uuid.UUID | None = None
    story_points: int | None = Field(default=None, ge=0, le=100)
    estimate_hours: Decimal | None = Field(default=None, ge=0, le=10_000)
    spent_hours: Decimal | None = Field(default=None, ge=0, le=10_000)
    start_date: date | None = None
    due_date: date | None = None
    tags: list[str] | None = Field(default=None, max_length=20)
    position: int | None = None


class ReorderIn(BaseModel):
    status: TaskStatus
    ids: list[uuid.UUID] = Field(max_length=500)


class DependencyIn(BaseModel):
    depends_on_id: uuid.UUID


class MilestoneIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    due_date: date
    reached: bool = False


class SprintIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    goal: str | None = Field(default=None, max_length=5000)
    start_date: date
    end_date: date


class SprintClose(BaseModel):
    move_open_to: uuid.UUID | None = None
    review_notes: str | None = Field(default=None, max_length=20_000)
    retrospective: dict[str, list[str]] | None = None


class RiskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10_000)
    probability: int = Field(default=3, ge=1, le=5)
    impact: int = Field(default=3, ge=1, le=5)
    status: Literal["open", "mitigating", "closed", "occurred"] = "open"
    mitigation: str | None = Field(default=None, max_length=10_000)
    owner_id: uuid.UUID | None = None
    due_date: date | None = None


class AssignmentIn(BaseModel):
    user_id: uuid.UUID
    start_date: date
    end_date: date
    allocation_percent: int = Field(default=100, ge=1, le=100)
    role: str | None = Field(default=None, max_length=120)


class DailyIn(BaseModel):
    day: date | None = None
    yesterday: str | None = Field(default=None, max_length=5000)
    today: str | None = Field(default=None, max_length=5000)
    blockers: str | None = Field(default=None, max_length=5000)


def _names(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _project_out(db: Session, p: Project, role: str | None = None) -> dict[str, Any]:
    members = list(db.scalars(select(ProjectMember).where(ProjectMember.project_id == p.id)))
    names = _names(db, {m.user_id for m in members} | {p.owner_id})
    return {"id": str(p.id), "code": p.code, "name": p.name, "description": p.description, "methodology": p.methodology,
            "status": p.status, "start_date": p.start_date, "end_date": p.end_date,
            "budget_amount": float(p.budget_amount) if p.budget_amount is not None else None,
            "spent_amount": float(p.spent_amount or 0), "currency": p.currency,
            "hourly_rate": float(p.hourly_rate) if p.hourly_rate is not None else None,
            "sprint_length_days": p.sprint_length_days, "folder_id": str(p.folder_id) if p.folder_id else None,
            "owner_id": str(p.owner_id), "owner_name": names.get(p.owner_id), "my_role": role,
            "members": [{"user_id": str(m.user_id), "name": names.get(m.user_id), "role": m.role,
                         "weekly_capacity_hours": float(m.weekly_capacity_hours), "skills": m.skills} for m in members]}


# ------------------------------------------------------------------ projects
@router.get("")
def list_projects(p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return ps.portfolio(db, p)


@router.post("", status_code=201)
def create_project(body: ProjectIn, p: Principal = Depends(require("project:create")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    proj = ps.create_project(db, p, body.model_dump())
    p.audit(db, "project.created", resource_type="project", resource_id=proj.id, details={"code": proj.code})
    db.commit()
    return _project_out(db, proj, "manager")


@router.get("/my-tasks")
def my_tasks(p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    tasks = ps.search_tasks(db, p, assignee_me=True, limit=200)
    codes = {pid: code for pid, code in db.execute(select(Project.id, Project.code).where(Project.id.in_({t.project_id for t in tasks})))} if tasks else {}
    return [{**ps.task_out(t, codes[t.project_id]), "project_id": str(t.project_id)} for t in tasks if t.status != "done"]


@router.get("/directory")
def directory(p: Principal = Depends(require("project:update")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, str]]:
    """Active members of the organisation (name + e-mail) to staff a project, without user-administration rights."""
    from app.models import MembershipStatus, UserTenant

    rows = db.scalars(select(User).join(UserTenant, UserTenant.user_id == User.id).where(
        UserTenant.tenant_id == p.tenant_id, UserTenant.status == MembershipStatus.active, User.is_active.is_(True))
        .order_by(User.full_name).limit(2000))
    return [{"id": str(u.id), "full_name": u.full_name, "email": u.email} for u in rows]


@router.get("/capacity")
def org_capacity(weeks: int = 6, p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    weeks = max(1, min(weeks, 26))
    if "project:administer" in p.permissions:
        return ps.capacity(db, p.tenant_id, None, weeks)
    ids = list(db.scalars(select(ProjectMember.user_id).where(ProjectMember.project_id.in_(
        ps.visible_projects(db, p).with_only_columns(Project.id))).distinct()))
    return ps.capacity(db, p.tenant_id, ids, weeks)


@router.get("/{project_id}")
def get_project(project_id: uuid.UUID, p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    acc = ps.access(db, p, project_id)
    return _project_out(db, acc.project, acc.role)


@router.put("/{project_id}")
def update_project(project_id: uuid.UUID, body: ProjectUpdate, p: Principal = Depends(require("project:update")),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    acc = ps.access(db, p, project_id, "manager")
    ps.update_project(db, acc, body.model_dump(exclude_unset=True))
    p.audit(db, "project.updated", resource_type="project", resource_id=project_id, details=body.model_dump(exclude_unset=True, mode="json"))
    db.commit()
    return _project_out(db, acc.project, acc.role)


@router.delete("/{project_id}")
def delete_project(project_id: uuid.UUID, p: Principal = Depends(require("project:delete")), db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    from datetime import UTC, datetime

    acc = ps.access(db, p, project_id, "manager")
    acc.project.deleted_at = datetime.now(UTC)
    p.audit(db, "project.deleted", resource_type="project", resource_id=project_id)
    db.commit()
    return {"status": "deleted"}


@router.put("/{project_id}/members/{user_id}")
def put_member(project_id: uuid.UUID, user_id: uuid.UUID, body: MemberIn, p: Principal = Depends(require("project:update")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    acc = ps.access(db, p, project_id, "manager")
    ps.set_member(db, acc, user_id, body.role, body.weekly_capacity_hours, body.skills)
    db.commit()
    return _project_out(db, acc.project, acc.role)


@router.delete("/{project_id}/members/{user_id}")
def delete_member(project_id: uuid.UUID, user_id: uuid.UUID, p: Principal = Depends(require("project:update")),
                  db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    acc = ps.access(db, p, project_id, "manager")
    ps.remove_member(db, acc, user_id)
    db.commit()
    return _project_out(db, acc.project, acc.role)


# ------------------------------------------------------------------ work items
@router.get("/{project_id}/tasks")
def list_tasks(project_id: uuid.UUID, kind: str | None = None, sprint_id: uuid.UUID | None = None, status: str | None = None,
               p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    acc = ps.access(db, p, project_id)
    stmt = select(ProjectTask).where(ProjectTask.project_id == project_id)
    if kind:
        stmt = stmt.where(ProjectTask.kind == kind)
    if sprint_id:
        stmt = stmt.where(ProjectTask.sprint_id == sprint_id)
    if status:
        stmt = stmt.where(ProjectTask.status == status)
    tasks = list(db.scalars(stmt.order_by(ProjectTask.position, ProjectTask.number)))
    deps: dict[uuid.UUID, list[str]] = {}
    for tid, dep in db.execute(select(ProjectTaskDependency.task_id, ProjectTaskDependency.depends_on_id).where(
            ProjectTaskDependency.task_id.in_([t.id for t in tasks]))):
        deps.setdefault(tid, []).append(str(dep))
    names = _names(db, {t.assignee_id for t in tasks if t.assignee_id})
    return [{**ps.task_out(t, acc.project.code, names), "depends_on": deps.get(t.id, [])} for t in tasks]


@router.post("/{project_id}/tasks", status_code=201)
def create_task(project_id: uuid.UUID, body: TaskIn, p: Principal = Depends(require("project:update")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    acc = ps.access(db, p, project_id, "member")
    t = ps.create_task(db, acc, p.user.id, body.model_dump())
    db.commit()
    return ps.task_out(t, acc.project.code, _names(db, {t.assignee_id}))


@router.put("/{project_id}/tasks/{task_id}")
def update_task(project_id: uuid.UUID, task_id: uuid.UUID, body: TaskUpdate, p: Principal = Depends(require("project:update")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    acc = ps.access(db, p, project_id, "member")
    t = ps.update_task(db, acc, task_id, body.model_dump(exclude_unset=True))
    db.commit()
    return ps.task_out(t, acc.project.code, _names(db, {t.assignee_id}))


@router.delete("/{project_id}/tasks/{task_id}")
def delete_task(project_id: uuid.UUID, task_id: uuid.UUID, p: Principal = Depends(require("project:update")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    acc = ps.access(db, p, project_id, "member")
    t = ps.get_task(db, acc, task_id)
    db.delete(t)
    p.audit(db, "project.task_deleted", resource_type="project", resource_id=project_id, details={"task": f"{acc.project.code}-{t.number}"})
    db.commit()
    return {"status": "deleted"}


@router.post("/{project_id}/tasks/reorder")
def reorder(project_id: uuid.UUID, body: ReorderIn, p: Principal = Depends(require("project:update")),
            db: Session = Depends(get_db, scope="function")) -> dict[str, int]:
    """Kanban drop: the column's new order (and status for the moved card)."""
    acc = ps.access(db, p, project_id, "member")
    for pos, tid in enumerate(body.ids):
        t = ps.get_task(db, acc, tid)
        if t.status != body.status:
            ps.update_task(db, acc, tid, {"status": body.status})
        t.position = pos
    db.commit()
    return {"moved": len(body.ids)}


@router.post("/{project_id}/tasks/{task_id}/dependencies", status_code=201)
def add_dependency(project_id: uuid.UUID, task_id: uuid.UUID, body: DependencyIn, p: Principal = Depends(require("project:update")),
                   db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    acc = ps.access(db, p, project_id, "member")
    ps.add_dependency(db, acc, task_id, body.depends_on_id)
    db.commit()
    return {"status": "added"}


@router.delete("/{project_id}/tasks/{task_id}/dependencies/{depends_on_id}")
def remove_dependency(project_id: uuid.UUID, task_id: uuid.UUID, depends_on_id: uuid.UUID,
                      p: Principal = Depends(require("project:update")), db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    acc = ps.access(db, p, project_id, "member")
    ps.get_task(db, acc, task_id)
    db.execute(delete(ProjectTaskDependency).where(ProjectTaskDependency.task_id == task_id,
                                                   ProjectTaskDependency.depends_on_id == depends_on_id))
    db.commit()
    return {"status": "removed"}


# ------------------------------------------------------------------ milestones, sprints, risks, assignments
def _child(db: Session, model: Any, project_id: uuid.UUID, obj_id: uuid.UUID) -> Any:
    obj = db.scalar(select(model).where(model.id == obj_id, model.project_id == project_id))
    if obj is None:
        raise NotFound("Not found")
    return obj


@router.get("/{project_id}/milestones")
def list_milestones(project_id: uuid.UUID, p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    ps.access(db, p, project_id)
    rows = db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == project_id).order_by(ProjectMilestone.due_date))
    return [{"id": str(m.id), "name": m.name, "description": m.description, "due_date": m.due_date,
             "reached_at": m.reached_at, "late": not m.reached_at and m.due_date < ps._today()} for m in rows]


@router.post("/{project_id}/milestones", status_code=201)
@router.put("/{project_id}/milestones/{milestone_id}")
def save_milestone(project_id: uuid.UUID, body: MilestoneIn, milestone_id: uuid.UUID | None = None,
                   p: Principal = Depends(require("project:update")), db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    from datetime import UTC, datetime

    acc = ps.access(db, p, project_id, "manager")
    m = _child(db, ProjectMilestone, project_id, milestone_id) if milestone_id else ProjectMilestone(
        tenant_id=acc.project.tenant_id, project_id=project_id)
    m.name, m.description, m.due_date = body.name, body.description, body.due_date
    m.reached_at = (m.reached_at or datetime.now(UTC)) if body.reached else None
    db.add(m)
    db.commit()
    return {"id": str(m.id)}


@router.delete("/{project_id}/milestones/{milestone_id}")
def delete_milestone(project_id: uuid.UUID, milestone_id: uuid.UUID, p: Principal = Depends(require("project:update")),
                     db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    ps.access(db, p, project_id, "manager")
    db.delete(_child(db, ProjectMilestone, project_id, milestone_id))
    db.commit()
    return {"status": "deleted"}


@router.get("/{project_id}/sprints")
def list_sprints(project_id: uuid.UUID, p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    ps.access(db, p, project_id)
    out = []
    for s in db.scalars(select(ProjectSprint).where(ProjectSprint.project_id == project_id).order_by(ProjectSprint.start_date)):
        pts = db.execute(select(func.coalesce(func.sum(ProjectTask.story_points), 0),
                                func.coalesce(func.sum(ProjectTask.story_points).filter(ProjectTask.status == "done"), 0),
                                func.count()).where(ProjectTask.sprint_id == s.id)).one()
        out.append({"id": str(s.id), "name": s.name, "goal": s.goal, "start_date": s.start_date, "end_date": s.end_date,
                    "status": s.status, "committed_points": s.committed_points, "points": int(pts[0]), "done_points": int(pts[1]),
                    "items": int(pts[2]), "review_notes": s.review_notes, "retrospective": s.retrospective})
    return out


@router.post("/{project_id}/sprints", status_code=201)
def create_sprint(project_id: uuid.UUID, body: SprintIn, p: Principal = Depends(require("project:update")),
                  db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    acc = ps.access(db, p, project_id, "manager")
    if body.end_date < body.start_date:
        raise ValidationFailed("The sprint ends before it starts")
    s = ProjectSprint(tenant_id=acc.project.tenant_id, project_id=project_id, **body.model_dump())
    db.add(s)
    db.commit()
    return {"id": str(s.id)}


@router.post("/{project_id}/sprints/{sprint_id}/start")
def start_sprint(project_id: uuid.UUID, sprint_id: uuid.UUID, p: Principal = Depends(require("project:update")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    acc = ps.access(db, p, project_id, "manager")
    s = ps.start_sprint(db, acc, sprint_id)
    db.commit()
    return {"status": s.status, "committed_points": s.committed_points}


@router.post("/{project_id}/sprints/{sprint_id}/close")
def close_sprint(project_id: uuid.UUID, sprint_id: uuid.UUID, body: SprintClose, p: Principal = Depends(require("project:update")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    acc = ps.access(db, p, project_id, "manager")
    s = ps.close_sprint(db, acc, sprint_id, move_open_to=body.move_open_to, review_notes=body.review_notes,
                        retrospective=body.retrospective)
    db.commit()
    return {"status": s.status}


@router.get("/{project_id}/sprints/{sprint_id}/burndown")
def sprint_burndown(project_id: uuid.UUID, sprint_id: uuid.UUID, p: Principal = Depends(require("project:read")),
                    db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    ps.access(db, p, project_id)
    return ps.burndown(db, _child(db, ProjectSprint, project_id, sprint_id))


@router.get("/{project_id}/risks")
def list_risks(project_id: uuid.UUID, p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    ps.access(db, p, project_id)
    rows = list(db.scalars(select(ProjectRisk).where(ProjectRisk.project_id == project_id).order_by(ProjectRisk.score.desc())))
    names = _names(db, {r.owner_id for r in rows if r.owner_id})
    return [{"id": str(r.id), "title": r.title, "description": r.description, "probability": r.probability, "impact": r.impact,
             "score": r.score, "status": r.status, "mitigation": r.mitigation, "owner_id": str(r.owner_id) if r.owner_id else None,
             "owner_name": names.get(r.owner_id), "due_date": r.due_date} for r in rows]


@router.post("/{project_id}/risks", status_code=201)
@router.put("/{project_id}/risks/{risk_id}")
def save_risk(project_id: uuid.UUID, body: RiskIn, risk_id: uuid.UUID | None = None,
              p: Principal = Depends(require("project:update")), db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    acc = ps.access(db, p, project_id, "member")
    if body.owner_id:
        ps._assignee_ok(db, acc.project, body.owner_id)
    r = _child(db, ProjectRisk, project_id, risk_id) if risk_id else ProjectRisk(tenant_id=acc.project.tenant_id, project_id=project_id)
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    db.add(r)
    db.commit()
    return {"id": str(r.id)}


@router.delete("/{project_id}/risks/{risk_id}")
def delete_risk(project_id: uuid.UUID, risk_id: uuid.UUID, p: Principal = Depends(require("project:update")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    ps.access(db, p, project_id, "manager")
    db.delete(_child(db, ProjectRisk, project_id, risk_id))
    db.commit()
    return {"status": "deleted"}


@router.get("/{project_id}/assignments")
def list_assignments(project_id: uuid.UUID, p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    ps.access(db, p, project_id)
    rows = list(db.scalars(select(ResourceAssignment).where(ResourceAssignment.project_id == project_id).order_by(ResourceAssignment.start_date)))
    names = _names(db, {a.user_id for a in rows})
    return [{"id": str(a.id), "user_id": str(a.user_id), "name": names.get(a.user_id), "start_date": a.start_date,
             "end_date": a.end_date, "allocation_percent": a.allocation_percent, "role": a.role} for a in rows]


@router.post("/{project_id}/assignments", status_code=201)
def create_assignment(project_id: uuid.UUID, body: AssignmentIn, p: Principal = Depends(require("project:update")),
                      db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    acc = ps.access(db, p, project_id, "manager")
    if body.end_date < body.start_date:
        raise ValidationFailed("The assignment ends before it starts")
    ps._assignee_ok(db, acc.project, body.user_id)
    a = ResourceAssignment(tenant_id=acc.project.tenant_id, project_id=project_id, **body.model_dump())
    db.add(a)
    db.commit()
    return {"id": str(a.id)}


@router.delete("/{project_id}/assignments/{assignment_id}")
def delete_assignment(project_id: uuid.UUID, assignment_id: uuid.UUID, p: Principal = Depends(require("project:update")),
                      db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    ps.access(db, p, project_id, "manager")
    db.delete(_child(db, ResourceAssignment, project_id, assignment_id))
    db.commit()
    return {"status": "deleted"}


@router.get("/{project_id}/daily")
def list_daily(project_id: uuid.UUID, day: date | None = None, p: Principal = Depends(require("project:read")),
               db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    ps.access(db, p, project_id)
    day = day or ps._today()
    rows = list(db.scalars(select(ProjectDailyNote).where(ProjectDailyNote.project_id == project_id, ProjectDailyNote.day == day)))
    names = _names(db, {n.user_id for n in rows})
    return [{"user_id": str(n.user_id), "name": names.get(n.user_id), "day": n.day, "yesterday": n.yesterday,
             "today": n.today, "blockers": n.blockers} for n in rows]


@router.post("/{project_id}/daily")
def save_daily(project_id: uuid.UUID, body: DailyIn, p: Principal = Depends(require("project:read")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    acc = ps.access(db, p, project_id, "member")
    ps.save_daily(db, acc, p.user.id, body.day or ps._today(), body.yesterday, body.today, body.blockers)
    db.commit()
    return {"status": "saved"}


@router.get("/{project_id}/analysis")
def project_analysis(project_id: uuid.UUID, p: Principal = Depends(require("project:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    acc = ps.access(db, p, project_id)
    return ps.analysis(db, acc.project)
