"""Project management: membership-based access, work items, sprints, risks, capacity, and the analytics the
AI project manager relies on (delays, velocity, burndown, forecast, overload, dependency chains).

All figures are computed from the data — the AI only writes prose on top of them, never invents numbers.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.models import (
    MembershipStatus,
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
    UserTenant,
)
from app.models.projects import METHODOLOGIES, PROJECT_STATUSES, TASK_KINDS, TASK_STATUSES

OPEN = ("backlog", "todo", "in_progress", "review", "blocked")
ROLE_RANK = {"viewer": 0, "member": 1, "manager": 2}


@dataclass
class Access:
    project: Project
    role: str  # viewer | member | manager (administrators count as manager)

    def need(self, role: str) -> None:
        if ROLE_RANK[self.role] < ROLE_RANK[role]:
            raise Forbidden("Your role in this project does not allow this action", code="project_role")


def _today() -> date:
    return datetime.now(UTC).date()


# ------------------------------------------------------------------ access
def visible_projects(db: Session, principal: Any):  # type: ignore[no-untyped-def]
    stmt = select(Project).where(Project.tenant_id == principal.tenant_id, Project.deleted_at.is_(None))
    if "project:administer" not in principal.permissions:
        stmt = stmt.where(Project.id.in_(select(ProjectMember.project_id).where(
            ProjectMember.tenant_id == principal.tenant_id, ProjectMember.user_id == principal.user.id)))
    return stmt


def access(db: Session, principal: Any, project_id: uuid.UUID, role: str = "viewer") -> Access:
    project = db.scalar(select(Project).where(Project.id == project_id, Project.tenant_id == principal.tenant_id,
                                              Project.deleted_at.is_(None)))
    if project is None:
        raise NotFound("Project not found")
    if "project:administer" in principal.permissions:
        acc = Access(project, "manager")
    else:
        member = db.scalar(select(ProjectMember.role).where(ProjectMember.project_id == project.id,
                                                            ProjectMember.user_id == principal.user.id))
        if member is None:
            raise NotFound("Project not found")  # do not reveal projects one is not part of
        acc = Access(project, member)
    acc.need(role)
    return acc


def _member_user(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User:
    user = db.scalar(select(User).join(UserTenant, UserTenant.user_id == User.id).where(
        User.id == user_id, UserTenant.tenant_id == tenant_id, UserTenant.status == MembershipStatus.active))
    if user is None:
        raise ValidationFailed("Unknown member of the organisation", code="unknown_user")
    return user


def _assignee_ok(db: Session, project: Project, user_id: uuid.UUID | None) -> None:
    if user_id and not db.scalar(select(ProjectMember.id).where(ProjectMember.project_id == project.id,
                                                               ProjectMember.user_id == user_id)):
        raise ValidationFailed("The assignee must be a member of the project", code="assignee_not_member")


# ------------------------------------------------------------------ projects
def create_project(db: Session, principal: Any, data: dict[str, Any]) -> Project:
    if data.get("methodology", "scrum") not in METHODOLOGIES:
        raise ValidationFailed("Unknown methodology")
    code = str(data["code"]).upper()
    if db.scalar(select(Project.id).where(Project.tenant_id == principal.tenant_id, Project.code == code)):
        raise Conflict("A project with this code already exists", code="project_code_taken")
    p = Project(tenant_id=principal.tenant_id, owner_id=principal.user.id, **{**data, "code": code})
    db.add(p)
    db.flush()
    db.add(ProjectMember(tenant_id=principal.tenant_id, project_id=p.id, user_id=principal.user.id, role="manager"))
    db.flush()
    return p


def update_project(db: Session, acc: Access, data: dict[str, Any]) -> Project:
    acc.need("manager")
    if "status" in data and data["status"] not in PROJECT_STATUSES:
        raise ValidationFailed("Unknown status")
    if "methodology" in data and data["methodology"] not in METHODOLOGIES:
        raise ValidationFailed("Unknown methodology")
    for k, v in data.items():
        setattr(acc.project, k, v)
    db.flush()
    return acc.project


def set_member(db: Session, acc: Access, user_id: uuid.UUID, role: str, capacity: Decimal | None,
               skills: list[str] | None) -> ProjectMember:
    acc.need("manager")
    if role not in ROLE_RANK:
        raise ValidationFailed("Unknown role")
    _member_user(db, acc.project.tenant_id, user_id)
    m = db.scalar(select(ProjectMember).where(ProjectMember.project_id == acc.project.id, ProjectMember.user_id == user_id))
    if m is None:
        m = ProjectMember(tenant_id=acc.project.tenant_id, project_id=acc.project.id, user_id=user_id)
        db.add(m)
    elif m.role == "manager" and role != "manager":
        _keep_a_manager(db, acc.project.id, exclude=user_id)
    m.role = role
    if capacity is not None:
        m.weekly_capacity_hours = capacity
    if skills is not None:
        m.skills = [s.strip()[:60] for s in skills if s.strip()][:30]
    db.flush()
    return m


def _keep_a_manager(db: Session, project_id: uuid.UUID, exclude: uuid.UUID) -> None:
    others = db.scalar(select(func.count()).select_from(ProjectMember).where(
        ProjectMember.project_id == project_id, ProjectMember.role == "manager", ProjectMember.user_id != exclude))
    if not others:
        raise Conflict("A project keeps at least one manager", code="last_project_manager")


def remove_member(db: Session, acc: Access, user_id: uuid.UUID) -> None:
    acc.need("manager")
    m = db.scalar(select(ProjectMember).where(ProjectMember.project_id == acc.project.id, ProjectMember.user_id == user_id))
    if m is None:
        raise NotFound("Member not found")
    if m.role == "manager":
        _keep_a_manager(db, acc.project.id, exclude=user_id)
    for t in db.scalars(select(ProjectTask).where(ProjectTask.project_id == acc.project.id, ProjectTask.assignee_id == user_id,
                                                  ProjectTask.status.in_(OPEN))):
        t.assignee_id = None
    db.delete(m)
    db.flush()


# ------------------------------------------------------------------ work items
TASK_FIELDS = {"kind", "parent_id", "title", "description", "acceptance_criteria", "status", "priority", "assignee_id",
               "sprint_id", "milestone_id", "story_points", "estimate_hours", "spent_hours", "start_date", "due_date", "tags",
               "position"}


def _check_refs(db: Session, project: Project, data: dict[str, Any], task: ProjectTask | None = None) -> None:
    if "kind" in data and data["kind"] not in TASK_KINDS:
        raise ValidationFailed("Unknown work item kind")
    if "status" in data and data["status"] not in TASK_STATUSES:
        raise ValidationFailed("Unknown status")
    if "assignee_id" in data:
        _assignee_ok(db, project, data["assignee_id"])
    for field, model in (("sprint_id", ProjectSprint), ("milestone_id", ProjectMilestone), ("parent_id", ProjectTask)):
        ref = data.get(field)
        if ref and db.scalar(select(model.project_id).where(model.id == ref)) != project.id:
            raise ValidationFailed(f"{field} must belong to the same project", code="foreign_reference")
    if task and data.get("parent_id") == task.id:
        raise ValidationFailed("A work item cannot be its own parent")


def create_task(db: Session, acc: Access, user_id: uuid.UUID, data: dict[str, Any]) -> ProjectTask:
    acc.need("member")
    data = {k: v for k, v in data.items() if k in TASK_FIELDS}
    _check_refs(db, acc.project, data)
    # Serialise numbering per project (concurrent creations must not get the same PRJ-n).
    db.execute(select(Project.id).where(Project.id == acc.project.id).with_for_update())
    number = (db.scalar(select(func.max(ProjectTask.number)).where(ProjectTask.project_id == acc.project.id)) or 0) + 1
    if "position" not in data:
        data["position"] = (db.scalar(select(func.max(ProjectTask.position)).where(ProjectTask.project_id == acc.project.id)) or 0) + 1
    t = ProjectTask(tenant_id=acc.project.tenant_id, project_id=acc.project.id, number=number, created_by=user_id, **data)
    if t.status == "done":
        t.completed_at = datetime.now(UTC)
    db.add(t)
    db.flush()
    return t


def get_task(db: Session, acc: Access, task_id: uuid.UUID) -> ProjectTask:
    t = db.scalar(select(ProjectTask).where(ProjectTask.id == task_id, ProjectTask.project_id == acc.project.id))
    if t is None:
        raise NotFound("Work item not found")
    return t


def update_task(db: Session, acc: Access, task_id: uuid.UUID, data: dict[str, Any]) -> ProjectTask:
    acc.need("member")
    t = get_task(db, acc, task_id)
    data = {k: v for k, v in data.items() if k in TASK_FIELDS}
    _check_refs(db, acc.project, data, t)
    if data.get("status") == "done" and t.status != "done":
        blockers = blocking_dependencies(db, t.id)
        if blockers:
            raise Conflict(f"Blocked by unfinished dependencies: {', '.join(blockers)}", code="dependency_open")
        t.completed_at = datetime.now(UTC)
    elif "status" in data and data["status"] != "done":
        t.completed_at = None
    for k, v in data.items():
        setattr(t, k, v)
    db.flush()
    return t


def blocking_dependencies(db: Session, task_id: uuid.UUID) -> list[str]:
    rows = db.execute(select(ProjectTask.number, Project.code).join(
        ProjectTaskDependency, ProjectTaskDependency.depends_on_id == ProjectTask.id).join(
        Project, Project.id == ProjectTask.project_id).where(
        ProjectTaskDependency.task_id == task_id, ProjectTask.status != "done")).all()
    return [f"{code}-{n}" for n, code in rows]


def add_dependency(db: Session, acc: Access, task_id: uuid.UUID, depends_on_id: uuid.UUID) -> None:
    acc.need("member")
    get_task(db, acc, task_id)
    get_task(db, acc, depends_on_id)
    if task_id == depends_on_id:
        raise ValidationFailed("A work item cannot depend on itself")
    # Refuse cycles: depends_on must not (transitively) depend on task.
    graph = _dependency_graph(db, acc.project.id)
    stack, seen = [depends_on_id], set()
    while stack:
        cur = stack.pop()
        if cur == task_id:
            raise Conflict("This dependency would create a cycle", code="dependency_cycle")
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(graph.get(cur, []))
    if not db.scalar(select(ProjectTaskDependency.id).where(ProjectTaskDependency.task_id == task_id,
                                                            ProjectTaskDependency.depends_on_id == depends_on_id)):
        db.add(ProjectTaskDependency(tenant_id=acc.project.tenant_id, task_id=task_id, depends_on_id=depends_on_id))
    db.flush()


def _dependency_graph(db: Session, project_id: uuid.UUID) -> dict[uuid.UUID, list[uuid.UUID]]:
    graph: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for t, d in db.execute(select(ProjectTaskDependency.task_id, ProjectTaskDependency.depends_on_id).join(
            ProjectTask, ProjectTask.id == ProjectTaskDependency.task_id).where(ProjectTask.project_id == project_id)):
        graph[t].append(d)
    return graph


# ------------------------------------------------------------------ sprints
def start_sprint(db: Session, acc: Access, sprint_id: uuid.UUID) -> ProjectSprint:
    acc.need("manager")
    s = db.scalar(select(ProjectSprint).where(ProjectSprint.id == sprint_id, ProjectSprint.project_id == acc.project.id))
    if s is None:
        raise NotFound("Sprint not found")
    if db.scalar(select(ProjectSprint.id).where(ProjectSprint.project_id == acc.project.id, ProjectSprint.status == "active",
                                                ProjectSprint.id != s.id)):
        raise Conflict("Another sprint is already active", code="sprint_active")
    s.status = "active"
    s.committed_points = int(db.scalar(select(func.coalesce(func.sum(ProjectTask.story_points), 0)).where(
        ProjectTask.sprint_id == s.id)) or 0)
    for t in db.scalars(select(ProjectTask).where(ProjectTask.sprint_id == s.id, ProjectTask.status == "backlog")):
        t.status = "todo"
    db.flush()
    return s


def close_sprint(db: Session, acc: Access, sprint_id: uuid.UUID, *, move_open_to: uuid.UUID | None,
                 review_notes: str | None, retrospective: dict[str, Any] | None) -> ProjectSprint:
    acc.need("manager")
    s = db.scalar(select(ProjectSprint).where(ProjectSprint.id == sprint_id, ProjectSprint.project_id == acc.project.id))
    if s is None:
        raise NotFound("Sprint not found")
    if move_open_to:
        target = db.scalar(select(ProjectSprint).where(ProjectSprint.id == move_open_to, ProjectSprint.project_id == acc.project.id))
        if target is None or target.status == "closed":
            raise ValidationFailed("Unfinished items must go to an open sprint of the project")
    for t in db.scalars(select(ProjectTask).where(ProjectTask.sprint_id == s.id, ProjectTask.status != "done")):
        t.sprint_id = move_open_to
        if not move_open_to:
            t.status = "backlog"
    s.status, s.closed_at = "closed", datetime.now(UTC)
    if review_notes is not None:
        s.review_notes = review_notes
    if retrospective is not None:
        s.retrospective = {k: [str(x)[:500] for x in (retrospective.get(k) or [])][:30] for k in ("went_well", "to_improve", "actions")}
    db.flush()
    return s


# ------------------------------------------------------------------ analytics
def velocity(db: Session, project_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = []
    for s in db.scalars(select(ProjectSprint).where(ProjectSprint.project_id == project_id, ProjectSprint.status == "closed")
                        .order_by(ProjectSprint.start_date)):
        done = db.scalar(select(func.coalesce(func.sum(ProjectTask.story_points), 0)).where(
            ProjectTask.sprint_id == s.id, ProjectTask.status == "done")) or 0
        rows.append({"sprint": s.name, "committed": s.committed_points or 0, "completed": int(done)})
    return rows


def burndown(db: Session, sprint: ProjectSprint) -> list[dict[str, Any]]:
    tasks = db.execute(select(ProjectTask.story_points, ProjectTask.completed_at).where(ProjectTask.sprint_id == sprint.id)).all()
    total = sprint.committed_points if sprint.committed_points is not None else sum(p or 0 for p, _ in tasks)
    days = (sprint.end_date - sprint.start_date).days
    out = []
    for i in range(days + 1):
        day = sprint.start_date + timedelta(days=i)
        burned = sum(p or 0 for p, c in tasks if c and c.date() <= day)
        out.append({"day": day.isoformat(), "ideal": round(total - total * i / max(days, 1), 1),
                    "remaining": max(total - burned, 0) if day <= _today() else None})
    return out


def capacity(db: Session, tenant_id: uuid.UUID, user_ids: list[uuid.UUID] | None = None, weeks: int = 6) -> list[dict[str, Any]]:
    """Per person and week: planned allocation (assignments across projects) and open work vs. capacity."""
    start = _today() - timedelta(days=_today().weekday())
    end = start + timedelta(weeks=weeks)
    q = select(ResourceAssignment, Project.code).join(Project, Project.id == ResourceAssignment.project_id).where(
        ResourceAssignment.tenant_id == tenant_id, ResourceAssignment.end_date >= start, ResourceAssignment.start_date < end,
        Project.deleted_at.is_(None))
    if user_ids is not None:
        q = q.where(ResourceAssignment.user_id.in_(user_ids))
    alloc: dict[uuid.UUID, list[tuple[ResourceAssignment, str]]] = defaultdict(list)
    for a, code in db.execute(q):
        alloc[a.user_id].append((a, code))
    cap = {uid: float(c or 35) for uid, c in db.execute(
        select(ProjectMember.user_id, func.max(ProjectMember.weekly_capacity_hours)).where(ProjectMember.tenant_id == tenant_id)
        .group_by(ProjectMember.user_id))}
    work: dict[tuple[uuid.UUID, int], float] = defaultdict(float)
    tq = select(ProjectTask.assignee_id, ProjectTask.due_date, ProjectTask.estimate_hours, ProjectTask.spent_hours).join(
        Project, Project.id == ProjectTask.project_id).where(
        ProjectTask.tenant_id == tenant_id, ProjectTask.assignee_id.is_not(None), ProjectTask.status.in_(OPEN),
        Project.deleted_at.is_(None))
    for uid, due, est, spent in db.execute(tq):
        remaining = max(float(est or 0) - float(spent or 0), 0)
        if not remaining:
            continue
        week = max(0, min(weeks - 1, ((due or start) - start).days // 7)) if due else 0
        work[(uid, week)] += remaining
    users = set(alloc) | {u for u, _ in work} | set(user_ids or [])
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(users)))} if users else {}
    out = []
    for uid in users:
        rows = []
        for w in range(weeks):
            ws, we = start + timedelta(weeks=w), start + timedelta(weeks=w, days=6)
            percent = sum(a.allocation_percent for a, _ in alloc.get(uid, []) if a.start_date <= we and a.end_date >= ws)
            hours = round(work.get((uid, w), 0.0), 1)
            capacity_h = cap.get(uid, 35.0)
            rows.append({"week": ws.isoformat(), "allocation_percent": percent, "planned_hours": hours,
                         "capacity_hours": capacity_h,
                         "overloaded": percent > 100 or hours > capacity_h,
                         "projects": sorted({code for a, code in alloc.get(uid, []) if a.start_date <= we and a.end_date >= ws})})
        out.append({"user_id": str(uid), "name": names.get(uid, "?"), "weeks": rows,
                    "conflicts": [r["week"] for r in rows if r["allocation_percent"] > 100]})
    return sorted(out, key=lambda r: r["name"])


def analysis(db: Session, project: Project) -> dict[str, Any]:
    """Deterministic health check: what the AI project manager comments on."""
    today = _today()
    tasks = list(db.scalars(select(ProjectTask).where(ProjectTask.project_id == project.id)))
    by_id = {t.id: t for t in tasks}
    open_tasks = [t for t in tasks if t.status in OPEN]
    overdue = [t for t in open_tasks if t.due_date and t.due_date < today]
    blocked = [t for t in open_tasks if t.status == "blocked"]
    milestones = list(db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id == project.id).order_by(ProjectMilestone.due_date)))
    late_milestones = [m for m in milestones if not m.reached_at and m.due_date < today]
    risks = list(db.scalars(select(ProjectRisk).where(ProjectRisk.project_id == project.id, ProjectRisk.status.in_(("open", "mitigating")))
                            .order_by(ProjectRisk.score.desc())))
    graph = _dependency_graph(db, project.id)
    waiting = [{"task": f"{project.code}-{t.number}", "title": t.title,
                "waits_for": [f"{project.code}-{by_id[d].number}" for d in graph.get(t.id, []) if d in by_id and by_id[d].status != "done"]}
               for t in open_tasks if any(d in by_id and by_id[d].status != "done" for d in graph.get(t.id, []))]
    vel = velocity(db, project.id)
    avg_velocity = round(sum(v["completed"] for v in vel[-3:]) / len(vel[-3:]), 1) if vel else None
    remaining_points = sum(t.story_points or 0 for t in open_tasks if t.kind != "epic")
    forecast = None
    if avg_velocity:
        sprints_left = -(-remaining_points // max(int(avg_velocity), 1))
        forecast = (today + timedelta(days=sprints_left * project.sprint_length_days)).isoformat()
    spent_hours = float(sum(t.spent_hours or 0 for t in tasks))
    spent = float(project.spent_amount or 0) + (spent_hours * float(project.hourly_rate) if project.hourly_rate else 0)
    budget = float(project.budget_amount) if project.budget_amount else None
    done_ratio = round(100 * sum(1 for t in tasks if t.status == "done" and t.kind != "epic") / max(1, sum(1 for t in tasks if t.kind != "epic")))
    issues = []
    if overdue:
        issues.append(f"{len(overdue)} élément(s) en retard")
    if late_milestones:
        issues.append(f"{len(late_milestones)} jalon(s) dépassé(s)")
    if blocked:
        issues.append(f"{len(blocked)} élément(s) bloqué(s)")
    if risks and risks[0].score >= 15:
        issues.append(f"risque critique : {risks[0].title}")
    if budget and spent > budget:
        issues.append("budget dépassé")
    if forecast and project.end_date and forecast > project.end_date.isoformat():
        issues.append(f"fin prévue le {forecast}, après l'échéance du {project.end_date.isoformat()}")
    health = "red" if (late_milestones or (budget and spent > budget) or len(overdue) > 3 or (risks and risks[0].score >= 20)) \
        else "amber" if issues else "green"
    member_ids = list(db.scalars(select(ProjectMember.user_id).where(ProjectMember.project_id == project.id)))
    overloaded = [{"name": c["name"], "weeks": [w["week"] for w in c["weeks"] if w["overloaded"]]}
                  for c in capacity(db, project.tenant_id, member_ids) if any(w["overloaded"] for w in c["weeks"])]
    if overloaded and health == "green":
        health = "amber"
        issues.append(f"{len(overloaded)} personne(s) en surcharge")
    return {
        "project": {"code": project.code, "name": project.name, "methodology": project.methodology, "status": project.status,
                    "start_date": project.start_date.isoformat() if project.start_date else None,
                    "end_date": project.end_date.isoformat() if project.end_date else None},
        "health": health, "issues": issues, "progress_percent": done_ratio,
        "counts": {"open": len(open_tasks), "done": sum(1 for t in tasks if t.status == "done"), "overdue": len(overdue),
                   "blocked": len(blocked)},
        "overdue": [{"task": f"{project.code}-{t.number}", "title": t.title, "due_date": t.due_date.isoformat(),
                     "days_late": (today - t.due_date).days} for t in sorted(overdue, key=lambda t: t.due_date)][:20],
        "late_milestones": [{"name": m.name, "due_date": m.due_date.isoformat()} for m in late_milestones],
        "next_milestones": [{"name": m.name, "due_date": m.due_date.isoformat()} for m in milestones if not m.reached_at and m.due_date >= today][:5],
        "top_risks": [{"title": r.title, "score": r.score, "status": r.status, "mitigation": r.mitigation} for r in risks[:5]],
        "waiting_on_dependencies": waiting[:20],
        "velocity": vel, "average_velocity": avg_velocity, "remaining_points": remaining_points, "forecast_end": forecast,
        "budget": {"amount": budget, "spent": round(spent, 2), "currency": project.currency,
                   "percent": round(100 * spent / budget) if budget else None, "logged_hours": spent_hours},
        "overloaded_people": overloaded,
    }


def portfolio(db: Session, principal: Any) -> list[dict[str, Any]]:
    out = []
    for p in db.scalars(visible_projects(db, principal).order_by(Project.name)):
        a = analysis(db, p)
        out.append({"id": str(p.id), "code": p.code, "name": p.name, "status": p.status, "methodology": p.methodology,
                    "health": a["health"], "progress_percent": a["progress_percent"], "issues": a["issues"],
                    "end_date": a["project"]["end_date"], "forecast_end": a["forecast_end"], "budget": a["budget"]})
    return out


def save_daily(db: Session, acc: Access, user_id: uuid.UUID, day: date, yesterday: str | None, today: str | None,
               blockers: str | None) -> ProjectDailyNote:
    acc.need("member")
    note = db.scalar(select(ProjectDailyNote).where(ProjectDailyNote.project_id == acc.project.id,
                                                    ProjectDailyNote.user_id == user_id, ProjectDailyNote.day == day))
    active = db.scalar(select(ProjectSprint.id).where(ProjectSprint.project_id == acc.project.id, ProjectSprint.status == "active"))
    if note is None:
        note = ProjectDailyNote(tenant_id=acc.project.tenant_id, project_id=acc.project.id, user_id=user_id, day=day, sprint_id=active)
        db.add(note)
    note.yesterday, note.today, note.blockers = yesterday, today, blockers
    db.flush()
    return note


def search_tasks(db: Session, principal: Any, *, project_id: uuid.UUID | None = None, assignee_me: bool = False,
                 status: str | None = None, overdue: bool = False, limit: int = 50) -> list[ProjectTask]:
    stmt = select(ProjectTask).where(ProjectTask.project_id.in_(visible_projects(db, principal).with_only_columns(Project.id)))
    if project_id:
        stmt = stmt.where(ProjectTask.project_id == project_id)
    if assignee_me:
        stmt = stmt.where(ProjectTask.assignee_id == principal.user.id)
    if status:
        stmt = stmt.where(ProjectTask.status == status)
    if overdue:
        stmt = stmt.where(ProjectTask.due_date < _today(), ProjectTask.status.in_(OPEN))
    return list(db.scalars(stmt.order_by(ProjectTask.due_date.asc().nulls_last(), ProjectTask.priority).limit(limit)))


def task_out(t: ProjectTask, code: str, names: dict[uuid.UUID, str] | None = None) -> dict[str, Any]:
    names = names or {}
    return {"id": str(t.id), "key": f"{code}-{t.number}", "number": t.number, "kind": t.kind, "title": t.title,
            "description": t.description, "acceptance_criteria": t.acceptance_criteria, "status": t.status,
            "priority": t.priority, "assignee_id": str(t.assignee_id) if t.assignee_id else None,
            "assignee_name": names.get(t.assignee_id) if t.assignee_id else None,
            "parent_id": str(t.parent_id) if t.parent_id else None, "sprint_id": str(t.sprint_id) if t.sprint_id else None,
            "milestone_id": str(t.milestone_id) if t.milestone_id else None, "story_points": t.story_points,
            "estimate_hours": float(t.estimate_hours) if t.estimate_hours is not None else None,
            "spent_hours": float(t.spent_hours or 0), "start_date": t.start_date.isoformat() if t.start_date else None,
            "due_date": t.due_date.isoformat() if t.due_date else None,
            "completed_at": t.completed_at.isoformat() if t.completed_at else None, "position": t.position, "tags": t.tags,
            "overdue": bool(t.due_date and t.due_date < _today() and t.status in OPEN)}


__all__ = ["Access", "access", "analysis", "burndown", "capacity", "create_project", "create_task", "portfolio",
           "search_tasks", "task_out", "update_task", "velocity", "visible_projects"]
