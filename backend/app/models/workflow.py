"""Phase 5: configurable approval workflows.

* A **definition** (per tenant) has a trigger (manual or automatic on publication, filtered by document
  type and metadata conditions) and ordered steps. Each step is assigned to a user, a role or a group,
  with a deadline, a reminder and an optional escalation.
* An **instance** runs a frozen copy of the definition's steps on one document (editing a definition
  never changes running instances).
* A **task** is the decision expected from the assignees of the current step: the first decision wins
  (``any`` mode) or every assignee must approve (``all`` mode).
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class InstanceStatus(str, enum.Enum):
    running = "running"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"


class TaskStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    cancelled = "cancelled"  # closed by another assignee's decision or by cancelling the instance


class WorkflowDefinition(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "workflow_definitions"
    __table_args__ = (
        Index("ix_workflow_definitions_created_by_fk", "created_by"),
        ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"], ondelete="RESTRICT"),
    )

    service_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # {"mode": "manual" | "on_publish", "document_type_id": uuid|None, "conditions": [{field, op, value}]}
    trigger: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # [{"name", "assignee": {"kind": "user"|"role"|"group", "id"}, "mode": "any"|"all", "due_hours",
    #   "remind_before_hours", "escalate_to": {"kind", "id"} | None}]
    steps: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reject_document: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    # "approval" = ordered steps (above); "state_machine" = states + transitions drawn in the designer
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="approval", server_default="approval")
    # [{"key", "name", "color", "initial": bool, "final": bool, "document_status": str|None, "x", "y"}]
    states: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    # [{"key", "name", "from", "to", "allowed": [{"kind","id"}], "conditions": [{field,op,value}],
    #   "require_comment": bool, "notify": [{"kind","id"}]}]
    transitions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")


class WorkflowInstance(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "workflow_instances"
    __table_args__ = (
        Index("ix_workflow_instances_document", "document_id", "status"),
        Index("ix_workflow_instances_definition_id_fk", "definition_id"),
        Index("ix_workflow_instances_started_by_fk", "started_by"),
    )

    definition_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_definitions.id", ondelete="SET NULL"))
    definition_name: Mapped[str] = mapped_column(String(160), nullable=False)
    definition_version: Mapped[int] = mapped_column(Integer, nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[InstanceStatus] = mapped_column(
        Enum(InstanceStatus, name="workflow_instance_status"), nullable=False, default=InstanceStatus.running)
    current_step: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    steps: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    reject_document: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    started_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    trigger: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")  # manual | automatic
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="approval", server_default="approval")
    current_state: Mapped[str | None] = mapped_column(String(60))
    states: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    transitions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    history: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")

    tasks: Mapped[list[WorkflowTask]] = relationship(
        back_populates="instance", cascade="all, delete-orphan", order_by="WorkflowTask.created_at")


class WorkflowTask(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "workflow_tasks"
    __table_args__ = (
        Index("ix_workflow_tasks_assignee", "tenant_id", "assignee_id", "status"),
        Index("ix_workflow_tasks_instance", "instance_id", "step_index"),
        Index("ix_workflow_tasks_due", "status", "due_at"),
        Index("ix_workflow_tasks_decided_by_fk", "decided_by"),
    )

    instance_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_instances.id", ondelete="CASCADE"), nullable=False)
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    step_name: Mapped[str] = mapped_column(String(160), nullable=False)
    assignee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus, name="workflow_task_status"), nullable=False, default=TaskStatus.pending)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_escalation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comment: Mapped[str | None] = mapped_column(Text)

    instance: Mapped[WorkflowInstance] = relationship(back_populates="tasks")
