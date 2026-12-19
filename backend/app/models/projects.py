"""Project management (module ``projects``, usable without the GED).

Work items live in one table (``project_tasks``) with a ``kind``: epic, story (user story), task, bug or
deliverable — one backlog, one Kanban, one set of dependencies. Access is by membership: a project is visible
to its members, and to holders of ``project:administer``.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk

METHODOLOGIES = ("v_cycle", "scrum", "kanban", "hybrid")
PROJECT_STATUSES = ("planned", "active", "on_hold", "completed", "cancelled")
TASK_KINDS = ("epic", "story", "task", "bug", "deliverable")
TASK_STATUSES = ("backlog", "todo", "in_progress", "review", "blocked", "done")


class Project(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_projects_tenant_code"),
        CheckConstraint(f"methodology IN {METHODOLOGIES}", name="methodology"),
        CheckConstraint(f"status IN {PROJECT_STATUSES}", name="status"),
        Index("ix_projects_owner_id_fk", "owner_id"),
        Index("ix_projects_folder_id_fk", "folder_id"),
        Index("ix_projects_tenant_status", "tenant_id", "status"),
    )

    code: Mapped[str] = mapped_column(String(30), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    methodology: Mapped[str] = mapped_column(String(20), nullable=False, default="scrum")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="planned")
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    budget_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    spent_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    hourly_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))  # to value logged hours
    sprint_length_days: Mapped[int] = mapped_column(Integer, nullable=False, default=14)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    folder_id: Mapped[uuid.UUID | None] = mapped_column(  # project documentation in the GED
        UUID(as_uuid=True), ForeignKey("folders.id", ondelete="SET NULL"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectMember(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "project_members"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_members_project_user"),
        CheckConstraint("role IN ('manager', 'member', 'viewer')", name="role"),
        Index("ix_project_members_user", "tenant_id", "user_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="member")
    weekly_capacity_hours: Mapped[Decimal] = mapped_column(Numeric(5, 1), nullable=False, default=35)
    skills: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)


class ProjectMilestone(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "project_milestones"
    __table_args__ = (Index("ix_project_milestones_project", "project_id", "due_date"),)

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    reached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectSprint(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "project_sprints"
    __table_args__ = (
        CheckConstraint("status IN ('planned', 'active', 'closed')", name="status"),
        CheckConstraint("end_date >= start_date", name="dates"),
        Index("ix_project_sprints_project", "project_id", "start_date"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    goal: Mapped[str | None] = mapped_column(Text)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="planned")
    committed_points: Mapped[int | None] = mapped_column(Integer)  # frozen at sprint start
    review_notes: Mapped[str | None] = mapped_column(Text)
    retrospective: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # {went_well, to_improve, actions}
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectTask(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "project_tasks"
    __table_args__ = (
        CheckConstraint(f"kind IN {TASK_KINDS}", name="kind"),
        CheckConstraint(f"status IN {TASK_STATUSES}", name="status"),
        CheckConstraint("priority BETWEEN 1 AND 4", name="priority"),
        UniqueConstraint("project_id", "number", name="uq_project_tasks_number"),
        Index("ix_project_tasks_board", "project_id", "status", "position"),
        Index("ix_project_tasks_assignee", "tenant_id", "assignee_id", "status"),
        Index("ix_project_tasks_sprint_id_fk", "sprint_id"),
        Index("ix_project_tasks_milestone_id_fk", "milestone_id"),
        Index("ix_project_tasks_parent_id_fk", "parent_id"),
        Index("ix_project_tasks_created_by_fk", "created_by"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)  # PRJ-42
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="task")
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("project_tasks.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    acceptance_criteria: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="backlog")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3)  # 1 critical … 4 low
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    sprint_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("project_sprints.id", ondelete="SET NULL"))
    milestone_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("project_milestones.id", ondelete="SET NULL"))
    story_points: Mapped[int | None] = mapped_column(Integer)
    estimate_hours: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    spent_hours: Mapped[Decimal] = mapped_column(Numeric(7, 1), nullable=False, default=0)
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tags: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class ProjectTaskDependency(UUIDPk, TenantScoped, Base):
    __tablename__ = "project_task_dependencies"
    __table_args__ = (
        UniqueConstraint("task_id", "depends_on_id", name="uq_project_task_dependencies_pair"),
        CheckConstraint("task_id <> depends_on_id", name="not_self"),
        Index("ix_project_task_dependencies_depends_on_id_fk", "depends_on_id"),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("project_tasks.id", ondelete="CASCADE"), nullable=False)
    depends_on_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("project_tasks.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ProjectRisk(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "project_risks"
    __table_args__ = (
        CheckConstraint("probability BETWEEN 1 AND 5", name="probability"),
        CheckConstraint("impact BETWEEN 1 AND 5", name="impact"),
        CheckConstraint("status IN ('open', 'mitigating', 'closed', 'occurred')", name="status"),
        Index("ix_project_risks_project", "project_id", "status"),
        Index("ix_project_risks_owner_id_fk", "owner_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    probability: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    impact: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    score: Mapped[int] = mapped_column(Integer, Computed("probability * impact", persisted=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    mitigation: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    due_date: Mapped[date | None] = mapped_column(Date)


class ResourceAssignment(UUIDPk, Timestamps, TenantScoped, Base):
    """Planned allocation of a person to a project over a period (capacity planning across projects)."""

    __tablename__ = "resource_assignments"
    __table_args__ = (
        CheckConstraint("allocation_percent BETWEEN 1 AND 100", name="allocation"),
        CheckConstraint("end_date >= start_date", name="dates"),
        Index("ix_resource_assignments_user", "tenant_id", "user_id", "start_date"),
        Index("ix_resource_assignments_project_id_fk", "project_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    allocation_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    role: Mapped[str | None] = mapped_column(String(120))


class ProjectDailyNote(UUIDPk, TenantScoped, Base):
    """Daily Scrum: what was done, what is next, blockers — one note per person and day."""

    __tablename__ = "project_daily_notes"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", "day", name="uq_project_daily_notes_person_day"),
        Index("ix_project_daily_notes_user_id_fk", "user_id"),
        Index("ix_project_daily_notes_sprint_id_fk", "sprint_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    sprint_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("project_sprints.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    yesterday: Mapped[str | None] = mapped_column(Text)
    today: Mapped[str | None] = mapped_column(Text)
    blockers: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
