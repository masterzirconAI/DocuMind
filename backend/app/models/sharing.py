"""External sharing: give someone outside the organisation access to documents, by secure link.

* ``documents`` mode: an explicit selection (one or several documents). One document → the link opens it;
  several → the recipient gets a small portal listing them, with search and filters.
* ``filter`` mode: a live filter (folder, document type, tag) — every published document that matches,
  now or later, is visible until the share expires.

Only users holding ``document:share`` (granted by their administrator) can create shares. The token is
random and only its SHA-256 is stored; links expire, can be revoked, can require a password, can forbid
downloads, and every access is logged.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class ExternalShare(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "external_shares"
    __table_args__ = (
        Index("uq_external_shares_token_hash", "token_hash", unique=True),
        Index("ix_external_shares_created_by_fk", "created_by"),
        Index("ix_external_shares_revoked_by_fk", "revoked_by"),
        Index("ix_external_shares_service_id", "service_id"),
    )

    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    recipient_email: Mapped[str] = mapped_column(String(320), nullable=False)
    recipient_name: Mapped[str | None] = mapped_column(String(200))
    message: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)  # documents | filter
    document_ids: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    filter: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)  # {folder_id, document_type_id, tag}
    allow_download: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    email_status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_configured")  # queued | not_configured
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Service context the share was created in (None = tenant-global): the public portal never shows more.
    service_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenant_services.id", ondelete="CASCADE"))
    access_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ExternalShareAccess(UUIDPk, TenantScoped, Base):
    __tablename__ = "external_share_accesses"
    __table_args__ = (Index("ix_external_share_accesses_share", "share_id", "created_at"),
                      Index("ix_external_share_accesses_document_id_fk", "document_id"))

    share_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("external_shares.id", ondelete="CASCADE"), nullable=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(20), nullable=False)  # open | unlock_failed | view | download
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ExternalShareComment(UUIDPk, TenantScoped, Base):
    """A comment left by the external recipient of a share on one shared document (their only possible action)."""

    __tablename__ = "external_share_comments"
    __table_args__ = (Index("ix_external_share_comments_doc", "tenant_id", "document_id", "created_at"),
                      Index("ix_external_share_comments_share_fk", "share_id"))

    share_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("external_shares.id", ondelete="CASCADE"), nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    author_name: Mapped[str | None] = mapped_column(String(200))
    author_email: Mapped[str] = mapped_column(String(320), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
