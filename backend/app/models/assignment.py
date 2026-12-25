"""Assignments: a document or a binder sent to a person or to an AI assistant for validation, review or information."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class Assignment(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "assignments"
    __table_args__ = (
        Index("ix_assignments_assignee", "tenant_id", "assignee_user_id", "status"),
        Index("ix_assignments_target", "tenant_id", "target_type", "target_ref"),
    )

    purpose: Mapped[str] = mapped_column(String(20), nullable=False)  # validation | review | information
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)  # document | binder
    target_ref: Mapped[str] = mapped_column(String(300), nullable=False)  # document id, or binder key
    document_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # snapshot of the documents concerned
    assignee_kind: Mapped[str] = mapped_column(String(10), nullable=False)  # human | ai
    assignee_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    assignee_agent: Mapped[str | None] = mapped_column(String(60))  # victor | agent code
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    instructions: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")  # open | done | rejected | cancelled | failed
    decision: Mapped[str | None] = mapped_column(String(20))  # approved | rejected | acknowledged | commented
    comment: Mapped[str | None] = mapped_column(Text)
    ai_result: Mapped[dict | None] = mapped_column(JSONB)  # AI assessment (summary, findings, recommendation, conversation)
    preset: Mapped[str | None] = mapped_column(String(120))  # name of the saved routing it came from
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
