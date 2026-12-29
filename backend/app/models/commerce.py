"""Licence requests, module pricing (Pilot) and the tenant billing ledger."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class ModulePrice(UUIDPk, Timestamps, Base):
    """Yearly price of a module, set by the Pilot. ``module = "users"`` prices extra user seats."""

    __tablename__ = "module_prices"
    __table_args__ = (Index("uq_module_prices_module", "module", unique=True),)

    module: Mapped[str] = mapped_column(String(60), nullable=False)
    billing_mode: Mapped[str] = mapped_column(String(20), nullable=False)  # per_user | per_tenant
    unit_price_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)  # per year
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    description: Mapped[str | None] = mapped_column(String(500))


class LicenceRequest(UUIDPk, Timestamps, TenantScoped, Base):
    """User request → tenant admin validation → Pilot decision → licence + billing line."""

    __tablename__ = "licence_requests"
    __table_args__ = (Index("ix_licence_requests_status", "tenant_id", "status"),
                      Index("ix_licence_requests_requested_by_fk", "requested_by"),
                      Index("ix_licence_requests_admin_by_fk", "admin_decided_by"),
                      Index("ix_licence_requests_pilot_by_fk", "pilot_decided_by"),
                      Index("ix_licence_requests_cart", "tenant_id", "cart_id"))

    requested_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    cart_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # lines requested together (one basket)
    module: Mapped[str] = mapped_column(String(60), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    billing_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    annual_amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    # pending_admin | pending_pilot | approved | rejected_admin | rejected_pilot | cancelled
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_admin")
    admin_decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    admin_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    admin_comment: Mapped[str | None] = mapped_column(Text)
    pilot_decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    pilot_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pilot_comment: Mapped[str | None] = mapped_column(Text)


class BillingEntry(UUIDPk, TenantScoped, Base):
    __tablename__ = "billing_entries"
    __table_args__ = (Index("ix_billing_entries_request_id_fk", "request_id"), Index("ix_billing_entries_invoice_id_fk", "invoice_id"))

    request_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("licence_requests.id", ondelete="SET NULL"))
    module: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="SET NULL"))


class Invoice(UUIDPk, TenantScoped, Base):
    """Invoice issued by the platform to a tenant. Seller, buyer and lines are snapshots (an issued invoice never changes)."""

    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("number", name="uq_invoices_number"), Index("ix_invoices_tenant_issued", "tenant_id", "issued_on"))

    number: Mapped[str] = mapped_column(String(30), nullable=False)
    issued_on: Mapped[date] = mapped_column(Date, nullable=False)
    due_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="issued")  # issued | paid | cancelled
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR")
    subtotal_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    vat_rate: Mapped[float] = mapped_column(Float, nullable=False, default=20.0)
    vat_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    lines: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    seller: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    buyer: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    paid_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class UserModuleLicence(UUIDPk, Timestamps, TenantScoped, Base):
    """A per-user licence of a module sold "per user": the administrator assigns the seats the organisation bought."""

    __tablename__ = "user_module_licences"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", "module"),
                      Index("ix_user_module_licences_user_id", "user_id"),
                      Index("ix_user_module_licences_assigned_by_fk", "assigned_by"))

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    module: Mapped[str] = mapped_column(String(60), nullable=False)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))


class UserImportJob(UUIDPk, Timestamps, TenantScoped, Base):
    """Background import of users from an Excel / CSV list, with live progress for the administrator."""

    __tablename__ = "user_import_jobs"
    __table_args__ = (Index("ix_user_import_jobs_created_by_fk", "created_by"),)

    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending_review")  # pending_review | queued | running | done | failed | cancelled
    send_invitations: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # parsed input
    results: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)  # one entry per processed row
    error: Mapped[str | None] = mapped_column(String(500))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
