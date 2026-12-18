"""Licence requests, module pricing (Pilot) and the tenant billing ledger."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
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
                      Index("ix_licence_requests_pilot_by_fk", "pilot_decided_by"))

    requested_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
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
    __table_args__ = (Index("ix_billing_entries_request_id_fk", "request_id"),)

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
