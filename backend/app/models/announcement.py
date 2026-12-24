"""Announcements: a message shown as a pop-up to its recipients (incident notice or request for information)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class Announcement(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "announcements"
    __table_args__ = (Index("ix_announcements_author_fk", "author_id"),
                      Index("ix_announcements_status", "tenant_id", "status", "created_at"))

    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="info")  # info | incident | question
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="info")  # info | warning | critical
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(200))  # the topic a question is about
    body: Mapped[str] = mapped_column(Text, nullable=False)
    response_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    audience: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # {"all": bool, "users": [], "groups": [], "services": []}
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")  # active | closed
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recipient_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    recipients: Mapped[list[AnnouncementRecipient]] = relationship(back_populates="announcement", cascade="all, delete-orphan")


class AnnouncementRecipient(UUIDPk, TenantScoped, Base):
    __tablename__ = "announcement_recipients"
    __table_args__ = (UniqueConstraint("announcement_id", "user_id"),
                      Index("ix_announcement_recipients_inbox", "tenant_id", "user_id", "acknowledged_at"),
                      Index("ix_announcement_recipients_user_fk", "user_id"))

    announcement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("announcements.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response: Mapped[str | None] = mapped_column(Text)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    announcement: Mapped[Announcement] = relationship(back_populates="recipients")
