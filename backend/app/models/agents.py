"""AI workforce: specialised agents configurable per organisation.

An agent is a role (system prompt + context) bound to a model, a set of allowed tools, documentary sources
and usage quotas. It always acts with the permissions of the user talking to it; tools that change data
only *propose* an action that the user must confirm.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class AIAgent(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "ai_agents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code", name="uq_ai_agents_tenant_code"),
        Index("ix_ai_agents_provider_id_fk", "provider_id"),
        Index("ix_ai_agents_created_by_fk", "created_by"),
    )

    code: Mapped[str] = mapped_column(String(60), nullable=False)  # stable "Agent ID"
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(200), nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[str | None] = mapped_column(Text)  # standing instructions / organisation context
    provider_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_providers.id", ondelete="SET NULL"))  # None = organisation default
    model: Mapped[str | None] = mapped_column(String(120))  # None = provider default model
    tools: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    required_permissions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # user must hold all
    allowed_roles: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # role codes; empty = everyone
    sources: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # {folder_ids, document_type_ids, tags}
    monthly_credit_quota: Mapped[int | None] = mapped_column(Integer)  # organisation-wide, per calendar month
    user_daily_message_quota: Mapped[int | None] = mapped_column(Integer)  # per user and per day
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")  # active | disabled
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    icon: Mapped[str | None] = mapped_column(String(40))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
