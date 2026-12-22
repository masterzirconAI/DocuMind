"""External sign-in (SSO) with Google and Microsoft, configured by the platform team.

Platform tables: no tenant_id, no RLS (identity is global, like ``users``)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class IdentityProvider(UUIDPk, Timestamps, Base):
    """One row per provider ("google", "microsoft"). The client secret is Fernet-encrypted; only a hint is returned."""

    __tablename__ = "identity_providers"
    __table_args__ = (Index("ix_identity_providers_updated_by_fk", "updated_by"),)

    provider: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    client_id: Mapped[str | None] = mapped_column(String(300))
    client_secret_encrypted: Mapped[str | None] = mapped_column(Text)
    client_secret_hint: Mapped[str | None] = mapped_column(String(10))
    # Microsoft only: "organizations", "common" or a directory (tenant) id / domain.
    directory: Mapped[str | None] = mapped_column(String(100))
    # Create the account on first sign-in when the address belongs to a verified organisation domain.
    auto_provision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_test_status: Mapped[str | None] = mapped_column(String(30))
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class UserIdentity(UUIDPk, Timestamps, Base):
    """Link between an account and an external identity (provider + immutable subject id)."""

    __tablename__ = "user_identities"
    __table_args__ = (UniqueConstraint("provider", "subject"), Index("ix_user_identities_user_id", "user_id"))

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TenantIdentityProvider(UUIDPk, Timestamps, TenantScoped, Base):
    """An organisation's own Google / Microsoft sign-in (its own OAuth app), set by its admin or by the Pilot.

    Used for people whose e-mail domain the organisation has verified. With ``enforce``, those people must sign in
    through it (password refused), except the organisation's administrators and platform staff (no lock-out)."""

    __tablename__ = "tenant_identity_providers"
    __table_args__ = (UniqueConstraint("tenant_id", "provider"), Index("ix_tenant_identity_providers_updated_by_fk", "updated_by"))

    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    enforce: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    client_id: Mapped[str | None] = mapped_column(String(300))
    client_secret_encrypted: Mapped[str | None] = mapped_column(Text)
    client_secret_hint: Mapped[str | None] = mapped_column(String(10))
    directory: Mapped[str | None] = mapped_column(String(100))
    auto_provision: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_test_status: Mapped[str | None] = mapped_column(String(30))
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
