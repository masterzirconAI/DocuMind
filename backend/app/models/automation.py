"""Event handlers (automation rules) configured by tenant administrators."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class EventRule(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "event_rules"
    __table_args__ = (
        Index("ix_event_rules_event", "tenant_id", "event", "is_active"),
        Index("ix_event_rules_created_by_fk", "created_by"),
        ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"],
                             ondelete="RESTRICT"),
    )

    service_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    event: Mapped[str] = mapped_column(String(60), nullable=False)  # document.created | document.updated | ...
    # {"document_type_id", "folder_id", "tag", "conditions": [{field, op, value}]}
    conditions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # [{"type": "add_tag"|"remove_tag"|"move_to_folder"|"set_metadata"|"notify"|"start_workflow", ...}]
    actions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    run_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EventRuleRun(UUIDPk, TenantScoped, Base):
    __tablename__ = "event_rule_runs"
    __table_args__ = (Index("ix_event_rule_runs_rule", "rule_id", "created_at"),
                      Index("ix_event_rule_runs_document_id_fk", "document_id"))

    rule_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("event_rules.id", ondelete="CASCADE"),
                                               nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"))
    event: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # done | skipped | error
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
