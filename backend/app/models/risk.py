"""Risk register: business risks detected from the documents or entered by hand, with evaluation history."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TenantScoped, Timestamps, UUIDPk


class Risk(UUIDPk, Timestamps, TenantScoped, Base):
    __tablename__ = "risks"
    __table_args__ = (UniqueConstraint("tenant_id", "reference"), UniqueConstraint("tenant_id", "scenario_code"),
                      Index("ix_risks_owner_fk", "owner_id"), Index("ix_risks_created_by_fk", "created_by"),
                      Index("ix_risks_tenant_status", "tenant_id", "status", "score"))

    reference: Mapped[str] = mapped_column(String(20), nullable=False)  # R-0001
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    template: Mapped[str | None] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(60), nullable=False)
    scenario_code: Mapped[str | None] = mapped_column(String(60))  # set for automatically detected risks
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="manual")  # manual | auto
    probability: Mapped[int] = mapped_column(Integer, nullable=False)
    impact: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    level: Mapped[str] = mapped_column(String(20), nullable=False)  # low | moderate | high | critical
    residual_probability: Mapped[int | None] = mapped_column(Integer)
    residual_impact: Mapped[int | None] = mapped_column(Integer)
    exposure: Mapped[float | None] = mapped_column(Float)  # estimated money at stake (EUR)
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")  # open | treating | accepted | closed
    treatment: Mapped[str | None] = mapped_column(Text)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    due_date: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    last_detected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RiskReview(UUIDPk, TenantScoped, Base):
    """One line of a risk's history: creation, re-evaluation, detection, closing."""

    __tablename__ = "risk_reviews"
    __table_args__ = (Index("ix_risk_reviews_user_fk", "user_id"),)

    risk_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("risks.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    from_score: Mapped[int | None] = mapped_column(Integer)
    to_score: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class RiskSnapshot(UUIDPk, TenantScoped, Base):
    """Daily picture of the register, for the trend chart."""

    __tablename__ = "risk_snapshots"
    __table_args__ = (UniqueConstraint("tenant_id", "day"),)

    day: Mapped[date] = mapped_column(Date, nullable=False)
    open_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    critical_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    high_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exposure: Mapped[float] = mapped_column(Float, nullable=False, default=0)
