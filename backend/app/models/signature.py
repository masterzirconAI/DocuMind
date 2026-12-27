"""Electronic signature: requests sent to internal or external signers.

Level: *simple electronic signature* (eIDAS "SES"). Each signer proves control of the e-mail link
(random token, only its SHA-256 is stored), types their name, accepts the consent statement and may draw
a signature. The proof kept for every signer: timestamp, IP address, user agent, the SHA-256 of the exact
file presented, and the consent text. Once everyone has signed, a new version of the document is created:
the original pages followed by a certificate page listing that evidence.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class SignatureRequest(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "signature_requests"
    __table_args__ = (
        Index("ix_signature_requests_document", "tenant_id", "document_id"),
        Index("ix_signature_requests_document_id_fk", "document_id"),
        Index("ix_signature_requests_created_by_fk", "created_by"),
        Index("ix_signature_requests_status", "status", "expires_at"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)  # the version presented for signature
    document_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    message: Mapped[str | None] = mapped_column(Text)
    sequential: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # pending → completed | declined | cancelled | expired
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reminder_days: Mapped[int] = mapped_column(Integer, nullable=False, default=3)  # 0 = no automatic reminder
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signed_version_number: Mapped[int | None] = mapped_column(Integer)
    signed_sha256: Mapped[str | None] = mapped_column(String(64))
    cancelled_reason: Mapped[str | None] = mapped_column(Text)
    # native (Doctasens signature pages) | docusign (envelope in the organisation's DocuSign account)
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default="native", server_default="native")
    provider_ref: Mapped[str | None] = mapped_column(String(120))  # DocuSign envelope id
    provider_status: Mapped[str | None] = mapped_column(String(40))


class SignatureSigner(UUIDPk, TenantScoped, Base):
    __tablename__ = "signature_signers"
    __table_args__ = (
        Index("uq_signature_signers_token_hash", "token_hash", unique=True),
        Index("ix_signature_signers_request", "request_id", "position"),
        Index("ix_signature_signers_user_id_fk", "user_id"),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("signature_requests.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending | signed | declined
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    viewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    declined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decline_reason: Mapped[str | None] = mapped_column(Text)
    typed_name: Mapped[str | None] = mapped_column(String(200))
    signature_image: Mapped[str | None] = mapped_column(Text)  # data:image/png;base64,… (drawn), bounded in size
    consent_text: Mapped[str | None] = mapped_column(Text)
    signed_document_sha256: Mapped[str | None] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
