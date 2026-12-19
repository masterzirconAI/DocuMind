"""System-issued document certification records (separate from user e-signatures)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKeyConstraint, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class DocumentCertification(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "document_certifications"
    __table_args__ = (
        UniqueConstraint("verification_id", name="uq_document_certifications_verification_id"),
        Index("ix_document_certifications_document_version", "tenant_id", "document_id", "version_number"),
        Index("ix_document_certifications_status", "tenant_id", "status"),
        ForeignKeyConstraint(["tenant_id", "document_id"], ["documents.tenant_id", "documents.id"], ondelete="RESTRICT"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )
    version_number: Mapped[int] = mapped_column(nullable=False)
    verification_id: Mapped[str] = mapped_column(String(80), nullable=False)
    document_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    signature_algorithm: Mapped[str] = mapped_column(String(40), nullable=False)
    key_reference: Mapped[str] = mapped_column(String(500), nullable=False)
    signature: Mapped[str] = mapped_column(Text, nullable=False)
    certified_storage_path: Mapped[str | None] = mapped_column(String(1000))
    certified_sha256: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="authentic")
    visible_metadata: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(Text)
