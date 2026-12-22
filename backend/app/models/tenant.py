"""SaaS domain: plans, tenants, modules and quotas."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, Index, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class TenantStatus(str, enum.Enum):
    provisioning = "provisioning"
    active = "active"
    suspended = "suspended"
    archived = "archived"


class SubscriptionPlan(UUIDPk, Timestamps, Base):
    __tablename__ = "subscription_plans"

    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))
    max_users: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    max_storage_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=10 * 1024**3)
    monthly_ai_credits: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)
    modules: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Tenant(UUIDPk, Timestamps, Base):
    __tablename__ = "tenants"

    slug: Mapped[str] = mapped_column(String(63), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[TenantStatus] = mapped_column(
        Enum(TenantStatus, name="tenant_status"), nullable=False, default=TenantStatus.provisioning
    )
    plan_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("subscription_plans.id"))
    storage_provider: Mapped[str] = mapped_column(String(30), nullable=False, default="local")
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set only for self-service demos: past this instant the organisation is read-locked (login refused).
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def trial_expired(self) -> bool:
        from datetime import UTC

        return self.trial_ends_at is not None and self.trial_ends_at <= datetime.now(UTC)

    plan: Mapped[SubscriptionPlan | None] = relationship(lazy="joined")


class TenantSetting(UUIDPk, Timestamps, TenantScoped, Base):
    """Tenant override of a platform default (Platform → Tenant → User hierarchy)."""

    __tablename__ = "tenant_settings"
    __table_args__ = (UniqueConstraint("tenant_id", "key"),)

    key: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[object] = mapped_column(JSONB, nullable=False)


class SystemSetting(UUIDPk, Timestamps, Base):
    """Platform default settings."""

    __tablename__ = "system_settings"

    key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    value: Mapped[object] = mapped_column(JSONB, nullable=False)
    description: Mapped[str | None] = mapped_column(String(500))


class TenantModule(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "tenant_modules"
    __table_args__ = (UniqueConstraint("tenant_id", "module"),)

    module: Mapped[str] = mapped_column(String(60), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TenantQuota(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "tenant_quotas"
    __table_args__ = (UniqueConstraint("tenant_id", "metric"),)

    metric: Mapped[str] = mapped_column(String(60), nullable=False)  # users | storage_bytes | ai_credits
    limit_value: Mapped[int] = mapped_column(BigInteger, nullable=False)


class LicenseGrant(UUIDPk, TenantScoped, Base):
    """Extra licences granted by the Pilot on top of the tenant's pack (users, storage, AI credits)."""

    __tablename__ = "license_grants"
    __table_args__ = (Index("ix_license_grants_granted_by_fk", "granted_by"),)

    metric: Mapped[str] = mapped_column(String(60), nullable=False)  # users | storage_bytes | ai_credits_monthly
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500))
    granted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TenantDomain(UUIDPk, Timestamps, TenantScoped, Base):
    """An e-mail domain the organisation controls: its people are managed by this organisation only.

    Added by the Pilot → verified at once. Added by the tenant admin → pending until a DNS TXT record proves
    ownership, or the Pilot approves it."""

    __tablename__ = "tenant_domains"
    __table_args__ = (Index("ix_tenant_domains_added_by_fk", "added_by"),)

    domain: Mapped[str] = mapped_column(String(253), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending | verified
    verification_token: Mapped[str] = mapped_column(String(64), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[str | None] = mapped_column(String(20))  # dns | platform
    added_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
