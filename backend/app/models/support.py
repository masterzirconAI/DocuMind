"""Support tickets: any member of a tenant whose Pilot enabled ``support`` can report an anomaly."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class SupportTicket(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "support_tickets"
    __table_args__ = (Index("uq_support_tickets_number", "tenant_id", "number", unique=True),
                      Index("ix_support_tickets_status", "status", "updated_at"),
                      Index("ix_support_tickets_created_by_fk", "created_by"),
                      Index("ix_support_tickets_assigned_to_fk", "assigned_to"))

    number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    module: Mapped[str] = mapped_column(String(60), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # pre-synthesis lines kept by the user
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="normal")  # low | normal | high | urgent
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")  # open | in_progress | waiting | resolved | closed
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handled_by: Mapped[str] = mapped_column(String(10), nullable=False, default="human", server_default="human")  # agent | human
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    agent_turns: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    messages: Mapped[list[SupportMessage]] = relationship(
        back_populates="ticket", cascade="all, delete-orphan", order_by="SupportMessage.created_at")


class SupportMessage(UUIDPk, TenantScoped, Base):
    __tablename__ = "support_messages"
    __table_args__ = (Index("ix_support_messages_ticket", "ticket_id", "created_at"),
                      Index("ix_support_messages_author_id_fk", "author_id"))

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False)
    author_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))  # None: support agent / system
    from_support: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    author_kind: Mapped[str] = mapped_column(String(10), nullable=False, default="user", server_default="user")  # user | agent | human | system
    extra: Mapped[dict | None] = mapped_column(JSONB)  # agent: recommendations, choices
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    ticket: Mapped[SupportTicket] = relationship(back_populates="messages")
