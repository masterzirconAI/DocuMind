"""Tenant-level organisational services and their user memberships."""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class TenantService(UUIDPk, Timestamps, TenantScoped, Base):
    """An organisational scope inside a tenant; it never replaces tenant isolation."""

    __tablename__ = "tenant_services"
    __table_args__ = (
        UniqueConstraint("tenant_id", "code"),
        UniqueConstraint("tenant_id", "id"),
        Index("ix_tenant_services_tenant_active", "tenant_id", "is_active"),
    )

    code: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")


class TenantServiceMember(UUIDPk, Timestamps, TenantScoped, Base):
    """Explicit user-to-service assignment; tenant membership remains independently required."""

    __tablename__ = "tenant_service_members"
    __table_args__ = (
        UniqueConstraint("tenant_id", "service_id", "user_id"),
        ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["tenant_id", "user_id"], ["user_tenants.tenant_id", "user_tenants.user_id"], ondelete="CASCADE"),
        Index("ix_tenant_service_members_user", "tenant_id", "user_id"),
    )

    service_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )


class ServiceResourceShare(UUIDPk, Timestamps, TenantScoped, Base):
    """Explicit cross-service visibility for selected reference/schema resources."""

    __tablename__ = "service_resource_shares"
    __table_args__ = (
        UniqueConstraint("tenant_id", "service_id", "resource_kind", "resource_id",
                         name="uq_service_resource_shares_target_resource"),
        ForeignKeyConstraint(["tenant_id", "service_id"],
                             ["tenant_services.tenant_id", "tenant_services.id"], ondelete="CASCADE"),
        Index("ix_service_resource_shares_resource", "tenant_id", "resource_kind", "resource_id"),
    )

    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    resource_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
