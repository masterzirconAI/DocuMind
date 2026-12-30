"""Platform infrastructure: object-storage configuration (Cloudflare R2 first), health checks, storage operations.

These tables belong to the platform, not to a tenant (no tenant_id, no RLS policy), except ``storage_operations``
which records per-tenant document traffic and is therefore tenant-scoped like every business table."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class SystemStorageConfig(UUIDPk, Timestamps, Base):
    """One row per provider code ("r2"). Secrets are Fernet-encrypted; only a 4-character hint is ever returned."""

    __tablename__ = "system_storage_config"

    provider: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    account_id: Mapped[str | None] = mapped_column(String(64))
    endpoint_url: Mapped[str | None] = mapped_column(String(300))
    bucket: Mapped[str] = mapped_column(String(63), nullable=False)
    region: Mapped[str] = mapped_column(String(40), nullable=False, default="auto")
    protocol: Mapped[str] = mapped_column(String(10), nullable=False, default="https")
    storage_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="private")
    access_key_id_encrypted: Mapped[str | None] = mapped_column(Text)
    secret_access_key_encrypted: Mapped[str | None] = mapped_column(Text)
    access_key_hint: Mapped[str | None] = mapped_column(String(10))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_test_status: Mapped[str | None] = mapped_column(String(30))
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_latency_ms: Mapped[int | None] = mapped_column(Integer)
    last_test_detail: Mapped[str | None] = mapped_column(String(500))
    last_test_write_ok: Mapped[bool | None] = mapped_column(Boolean)
    config_fingerprint: Mapped[str | None] = mapped_column(String(64))  # what the last successful test validated
    # Amazon S3 / Azure Blob / Azure Files rows: non-secret settings and a Fernet-encrypted JSON of secrets.
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    secrets_encrypted: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class StorageHealthCheck(UUIDPk, Base):
    __tablename__ = "storage_health_checks"
    __table_args__ = (Index("ix_storage_health_checks_kind_created", "kind", "created_at"),
                      Index("ix_storage_health_checks_checked_by_fk", "checked_by"))

    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # database | storage | reconciliation
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[str | None] = mapped_column(String(500))
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    checked_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class StorageOperation(UUIDPk, TenantScoped, Base):
    """Traceability of every write to object storage, recorded even when the business transaction rolls back."""

    __tablename__ = "storage_operations"
    __table_args__ = (Index("ix_storage_operations_tenant_created", "tenant_id", "created_at"),
                      Index("ix_storage_operations_status", "status"))

    operation: Mapped[str] = mapped_column(String(30), nullable=False)  # upload | restore | delete | copy
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    version_number: Mapped[int | None] = mapped_column(Integer)
    storage_key: Mapped[str] = mapped_column(String(1000), nullable=False)
    sha256: Mapped[str | None] = mapped_column(String(64))
    size: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # pending | available | failed
    error: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TenantStorageProfile(UUIDPk, Timestamps, TenantScoped, Base):
    """A storage account an organisation brings itself (R2, Amazon S3, Azure Blob, Azure Files).

    The tenant administrator chooses where *new* documents go: the platform storage, or one active profile.
    Documents keep the storage they were written to (``documents.storage_provider = "tp:<id>"``), so a profile that
    still holds documents can be deactivated but not deleted. Secrets are Fernet-encrypted JSON, never returned."""

    __tablename__ = "tenant_storage_profiles"
    __table_args__ = (
        Index("uq_tenant_storage_profiles_active", "tenant_id", unique=True, postgresql_where=text("is_active")),
        Index("ix_tenant_storage_profiles_created_by_fk", "created_by"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)  # r2 | s3 | azure_blob | azure_files
    settings: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    secrets_encrypted: Mapped[str | None] = mapped_column(Text)
    secret_hint: Mapped[str | None] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_test_status: Mapped[str | None] = mapped_column(String(30))
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_test_detail: Mapped[str | None] = mapped_column(String(500))
    last_test_latency_ms: Mapped[int | None] = mapped_column(Integer)
    tested_fingerprint: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
