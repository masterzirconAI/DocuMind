"""Discussions: a forum thread started on a document or a binder, with the people tagged by its author.

Only the person who started a discussion closes it; a closed discussion stays readable, with its whole history."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class Discussion(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "discussions"
    __table_args__ = (Index("ix_discussions_target", "tenant_id", "target_type", "target_ref"),
                      Index("ix_discussions_created_by_fk", "created_by"),
                      Index("ix_discussions_closed_by_fk", "closed_by"))

    target_type: Mapped[str] = mapped_column(String(20), nullable=False)  # document | binder
    target_ref: Mapped[str] = mapped_column(String(300), nullable=False)  # document id, or binder key
    target_label: Mapped[str] = mapped_column(String(300), nullable=False)
    document_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # documents concerned when it was started
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    participants: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # user ids (author included)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="open")  # open | closed
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    conclusion: Mapped[str | None] = mapped_column(Text)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DiscussionMessage(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "discussion_messages"
    __table_args__ = (Index("ix_discussion_messages_thread", "discussion_id", "created_at"),
                      Index("ix_discussion_messages_author_fk", "author_id"))

    discussion_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("discussions.id", ondelete="CASCADE"), nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    mentions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="message")  # message | event (joined, closed…)
