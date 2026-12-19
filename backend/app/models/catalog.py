"""Versioned business foundation installation records."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class InstallationStatus(str, enum.Enum):
    pending = "pending"
    planning = "planning"
    applying = "applying"
    completed = "completed"
    completed_with_warnings = "completed_with_warnings"
    failed = "failed"
    rolling_back = "rolling_back"
    rolled_back = "rolled_back"


class SocleInstallation(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "socle_installations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "service_id", "socle_code", name="uq_socle_installations_scope_code"),\n        UniqueConstraint("tenant_id", "id", name="uq_socle_installations_tenant_id_id"),
        Index("ix_socle_installations_tenant_status", "tenant_id", "status"),
        ForeignKeyConstraint(["tenant_id", "service_id"], ["tenant_services.tenant_id", "tenant_services.id"],
                             ondelete="CASCADE"),
    )

    service_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    socle_code: Mapped[str] = mapped_column(String(100), nullable=False)
    catalog_version: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[InstallationStatus] = mapped_column(
        Enum(InstallationStatus, name="socle_installation_status"), nullable=False,
        default=InstallationStatus.pending,
    )
    manifest_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    configuration: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    overrides: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    last_error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SocleInstallationItem(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "socle_installation_items"
    __table_args__ = (
        UniqueConstraint("tenant_id", "installation_id", "resource_key",
                         name="uq_socle_installation_items_resource"),
        ForeignKeyConstraint(["tenant_id", "installation_id"], ["socle_installations.tenant_id", "socle_installations.id"], ondelete="CASCADE"),
        Index("ix_socle_installation_items_installation", "tenant_id", "installation_id"),
    )

    installation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    resource_key: Mapped[str] = mapped_column(String(200), nullable=False)
    resource_kind: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
