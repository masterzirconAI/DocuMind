from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, TypeAdapter, field_validator

from app.models import MembershipStatus, PlatformRole, TenantStatus
from app.schemas.common import ORM


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)  # e-mail, or a short identifier such as "pilote"
    password: str = Field(min_length=1, max_length=200)
    tenant_slug: str | None = Field(default=None, max_length=63)

    @field_validator("email")
    @classmethod
    def _identifier(cls, v: str) -> str:
        import re

        from app.core.config import get_settings

        v = v.strip().lower()
        if "@" not in v:
            if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,62}", v):
                raise ValueError("Invalid sign-in identifier")
            settings = get_settings()
            v = settings.login_alias_map().get(v) or f"{v}@{settings.login_alias_domain}"
        return str(TypeAdapter(EmailStr).validate_python(v)).lower()


class SwitchTenantRequest(BaseModel):
    tenant_id: uuid.UUID


class TenantBrief(ORM):
    id: uuid.UUID
    slug: str
    name: str
    status: TenantStatus
    trial_ends_at: datetime | None = None


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    platform_role: PlatformRole | None
    is_active: bool
    locale: str
    last_login_at: datetime | None
    must_change_password: bool = False


class SessionOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
    tenant: TenantBrief | None
    tenants: list[TenantBrief]
    permissions: list[str]
    platform_capabilities: list[str]


class ApprovalState(BaseModel):
    status: Literal["pending", "approved", "denied", "expired", "used"]
    number: int  # to pick on the phone
    expires_in: int


class ApprovalPending(ApprovalState):
    """Sign-in accepted, waiting for the person's phone: no session exists yet."""

    approval_required: Literal[True] = True


class RoleBrief(ORM):
    id: uuid.UUID
    code: str
    name: str


class MemberOut(BaseModel):
    user: UserOut
    status: MembershipStatus
    department: str | None
    job_title: str | None
    roles: list[RoleBrief]
    joined_at: datetime
    invitation_status: str | None = None  # sent | not_configured (link returned to the admin)
    invitation_link: str | None = None
    locked_until: datetime | None = None
    active_sessions: int = 0
    licences: list[str] = []
    mobile_devices: int = 0  # enrolled phones: sign-ins wait for their approval


class MemberCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str | None = Field(default=None, max_length=200)
    department: str | None = Field(default=None, max_length=120)
    job_title: str | None = Field(default=None, max_length=120)
    role_codes: list[str] = Field(default_factory=lambda: ["standard_user"])


class MemberUpdate(BaseModel):
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, max_length=200)
    locale: Literal["fr", "en"] | None = None
    status: MembershipStatus | None = None
    department: str | None = Field(default=None, max_length=120)
    job_title: str | None = Field(default=None, max_length=120)
    role_codes: list[str] | None = None


class RoleOut(ORM):
    id: uuid.UUID
    code: str
    name: str
    description: str | None
    is_system: bool
    permissions: list[str]
    document_type_scope: list[str] | None = None


class RoleUpsert(BaseModel):
    code: str = Field(pattern=r"^[a-z][a-z0-9_]{2,59}$")
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    permissions: list[str]
    document_type_scope: list[str] | None = Field(
        default=None, description="null = every document type; otherwise type ids and/or 'unclassified'")


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=1, max_length=200)
