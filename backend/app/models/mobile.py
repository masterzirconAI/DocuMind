"""Mobile app: enrolled phones and the sign-ins waiting for their approval (platform tables, no RLS, like users)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, Timestamps, UUIDPk


class MobileDevice(UUIDPk, Timestamps, Base):
    """A phone trusted to approve sign-ins. Only the SHA-256 of its secret is stored."""

    __tablename__ = "mobile_devices"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    platform: Mapped[str] = mapped_column(String(20), nullable=False)  # ios | android | web (development)
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    push_token: Mapped[str | None] = mapped_column(String(200))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginChallenge(UUIDPk, Timestamps, Base):
    """A sign-in whose first factor succeeded and that waits for a decision on an enrolled phone."""

    __tablename__ = "login_challenges"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"),
                                                        index=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # web | device
    via: Mapped[str] = mapped_column(String(20), nullable=False)  # password | google | microsoft
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)  # shown on the screen that signs in
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")  # approved | denied | used | expired
    device_name: Mapped[str | None] = mapped_column(String(120))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(400))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True),
                                                         ForeignKey("mobile_devices.id", ondelete="SET NULL"), index=True)
