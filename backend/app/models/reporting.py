"""Reports: personal reports, reports shared with colleagues, and organisation reports published by admins."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class Report(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "reports"
    __table_args__ = (Index("ix_reports_owner_id_fk", "owner_id"), Index("ix_reports_share_decided_by_fk", "share_decided_by"), Index("ix_reports_tenant_scope", "tenant_id", "scope"))

    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    scope: Mapped[str] = mapped_column(String(20), nullable=False, default="personal")  # personal | tenant
    audience: Mapped[list | None] = mapped_column(JSONB)  # [{kind: user|role|group, id}]; tenant scope: null = everyone
    definition: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    # Sharing of a personal report needs an administrator's approval: none | pending | approved | rejected
    share_status: Mapped[str] = mapped_column(String(20), nullable=False, default="none")
    share_decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    share_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    share_comment: Mapped[str | None] = mapped_column(String(1000))
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # shown on the home dashboard
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
