"""Mobile app: sign-in, enrolled phones, and approval of the sign-ins made on the website or on a new phone.

The website keeps its refresh token in an httpOnly cookie; the app receives its own in the answer and keeps it in the
phone's secure storage (Keychain / Keystore)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.routers.auth import _client, _session_payload
from app.core.errors import Forbidden, NotFound
from app.core.rate_limit import hit
from app.database.session import get_db, set_session_tenant
from app.models import MobileDevice, Tenant, User, UserSession
from app.schemas.common import Message
from app.schemas.identity import ApprovalPending, ApprovalState, LoginRequest, SessionOut
from app.security.context import Principal, get_principal
from app.services import approval_service, auth_service, sso_service

router = APIRouter(prefix="/auth", tags=["Mobile app"])


class DeviceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    platform: Literal["ios", "android", "web"]
    # Given at enrolment: the same phone signs in again without a second approval.
    id: uuid.UUID | None = None
    secret: str | None = Field(default=None, max_length=200)


class MobileLoginIn(LoginRequest):
    device: DeviceIn


class MobileSessionOut(SessionOut):
    refresh_token: str
    device_id: uuid.UUID
    device_secret: str | None = None  # only when the phone has just been enrolled


class MobileApprovalPending(ApprovalPending):
    approval_token: str


class SsoExchangeIn(BaseModel):
    code: str = Field(min_length=20, max_length=200)
    verifier: str = Field(min_length=43, max_length=128)
    device: DeviceIn


class ApprovalTokenIn(BaseModel):
    approval_token: str = Field(min_length=20, max_length=200)


class CompleteIn(ApprovalTokenIn):
    device: DeviceIn


class MobileRefreshIn(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=200)
    tenant_id: uuid.UUID | None = None  # change organisation


class DecisionIn(BaseModel):
    approve: bool
    number: int | None = Field(default=None, ge=10, le=99)


class PushTokenIn(BaseModel):
    token: str | None = Field(default=None, max_length=200, pattern=r"^Expo(nent)?PushToken\[[^\]]+\]$")


class ApprovalOut(BaseModel):
    id: uuid.UUID
    kind: str
    via: str
    device_name: str | None
    user_agent: str | None
    ip_address: str | None
    tenant_name: str | None
    created_at: datetime
    expires_at: datetime
    expires_in: int
    choices: list[int]


class DeviceOut(BaseModel):
    id: uuid.UUID
    name: str
    platform: str
    created_at: datetime
    last_seen_at: datetime | None
    current: bool


def _open(db: Session, request: Request, user: User, tenant: Tenant | None, device: MobileDevice | None, body: DeviceIn,
          via: str) -> MobileSessionOut:
    ip, ua = _client(request)
    secret: str | None = None
    if device is None:
        device, secret = approval_service.enroll(db, user, name=body.name, platform=body.platform, ip=ip)
    issued = auth_service.open_session(db, user=user, tenant=tenant, ip=ip, user_agent=ua, device_id=device.id,
                                       details={"via": via, "mobile": device.name})
    return _mobile_session(db, issued, device.id, secret)


def _mobile_session(db: Session, issued: auth_service.IssuedTokens, device_id: uuid.UUID, secret: str | None = None) -> MobileSessionOut:
    return MobileSessionOut(**_session_payload(db, issued).model_dump(), refresh_token=issued.refresh_token,
                            device_id=device_id, device_secret=secret)


def _enter(db: Session, request: Request, user: User, tenant: Tenant | None, body: DeviceIn, via: str) -> MobileSessionOut | JSONResponse:
    """First factor done: a known phone, or the very first one, enters; another phone waits for an approval."""
    needs_approval = approval_service.required_for(db, user)
    known = approval_service.known_device(db, user, body.id, body.secret)
    if known is None and needs_approval:
        ip, ua = _client(request)
        c, raw = approval_service.request(db, user, kind="device", via=via, tenant=tenant, ip=ip, user_agent=ua, device_name=body.name)
        db.commit()
        approval_service.alert_phones(db, c)
        pending = MobileApprovalPending(**approval_service.public_view(c), approval_token=raw)
        return JSONResponse(pending.model_dump(mode="json"), status_code=202)
    return _open(db, request, user, tenant, known, body, via)


# ------------------------------------------------------------------ sign-in from the app
@router.post("/mobile/login", response_model=MobileSessionOut, responses={202: {"model": MobileApprovalPending}})
def mobile_login(body: MobileLoginIn, request: Request, db: Session = Depends(get_db, scope="function")) -> Any:
    set_session_tenant(db, None, bypass_rls=True)
    ip, ua = _client(request)
    user, tenant = auth_service.authenticate(db, email=body.email, password=body.password, tenant_slug=body.tenant_slug,
                                             ip=ip, user_agent=ua)
    return _enter(db, request, user, tenant, body.device, "password")


@router.post("/mobile/sso/exchange", response_model=MobileSessionOut, responses={202: {"model": MobileApprovalPending}})
def mobile_sso_exchange(body: SsoExchangeIn, request: Request, db: Session = Depends(get_db, scope="function")) -> Any:
    hit(f"app-sso:{_client(request)[0]}", 20)
    set_session_tenant(db, None, bypass_rls=True)
    user, provider = sso_service.redeem_app_code(db, body.code, body.verifier)
    return _enter(db, request, user, auth_service.default_tenant(db, user), body.device, provider)


@router.post("/mobile/approval/status", response_model=ApprovalState)
def mobile_approval_status(body: ApprovalTokenIn, db: Session = Depends(get_db, scope="function")) -> dict:
    set_session_tenant(db, None, bypass_rls=True)
    return approval_service.public_view(approval_service.find(db, body.approval_token, "device"))


@router.post("/mobile/approval/complete", response_model=MobileSessionOut)
def mobile_approval_complete(body: CompleteIn, request: Request, db: Session = Depends(get_db, scope="function")) -> MobileSessionOut:
    set_session_tenant(db, None, bypass_rls=True)
    c, user = approval_service.consume(db, body.approval_token, "device")
    return _open(db, request, user, auth_service.default_tenant(db, user, c.tenant_id), None, body.device, c.via)


@router.post("/mobile/refresh", response_model=MobileSessionOut)
def mobile_refresh(body: MobileRefreshIn, request: Request, db: Session = Depends(get_db, scope="function")) -> MobileSessionOut:
    set_session_tenant(db, None, bypass_rls=True)
    issued = auth_service.mobile_refresh(db, refresh_token=body.refresh_token, ip=_client(request)[0], tenant_id=body.tenant_id)
    assert issued.session.device_id is not None
    return _mobile_session(db, issued, issued.session.device_id)


# ------------------------------------------------------------------ approving, from an enrolled phone
def _phone(db: Session, p: Principal) -> MobileDevice:
    """The enrolled phone behind this request. A browser session or an API key can never approve a sign-in."""
    set_session_tenant(db, None, bypass_rls=True)
    session = db.get(UserSession, p.session_id) if p.api_key_id is None else None
    device = db.get(MobileDevice, session.device_id) if session is not None and session.device_id else None
    if device is None or device.revoked_at is not None:
        raise Forbidden("Only the mobile app can do this", code="mobile_only")
    return device


@router.get("/mobile/approvals", response_model=list[ApprovalOut])
def list_approvals(p: Principal = Depends(get_principal), db: Session = Depends(get_db, scope="function")) -> list[ApprovalOut]:
    _phone(db, p)
    out = []
    for c in approval_service.waiting(db, p.user.id):
        tenant = db.get(Tenant, c.tenant_id) if c.tenant_id else None
        out.append(ApprovalOut(id=c.id, kind=c.kind, via=c.via, device_name=c.device_name, user_agent=c.user_agent,
                               ip_address=c.ip_address, tenant_name=tenant.name if tenant else None, created_at=c.created_at,
                               expires_at=c.expires_at, expires_in=approval_service.public_view(c)["expires_in"],
                               choices=approval_service.choices(c)))
    return out


@router.post("/mobile/approvals/{challenge_id}/decision")
def decide_approval(challenge_id: uuid.UUID, body: DecisionIn, p: Principal = Depends(get_principal),
                    db: Session = Depends(get_db, scope="function")) -> dict[str, str]:
    device = _phone(db, p)
    status = approval_service.decide(db, p.user, device, challenge_id, approve=body.approve, number=body.number, ip=p.ip)
    db.commit()
    return {"status": status}


@router.put("/mobile/push-token", response_model=Message)
def set_push_token(body: PushTokenIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db, scope="function")) -> Message:
    _phone(db, p).push_token = body.token
    return Message(message="Saved")


# ------------------------------------------------------------------ the person's phones (app and website)
def _own_account(p: Principal) -> None:
    if p.api_key_id is not None or p.supervising:
        raise Forbidden("Sign in to manage your phones", code="session_required")


@router.get("/devices", response_model=list[DeviceOut])
def my_devices(p: Principal = Depends(get_principal), db: Session = Depends(get_db, scope="function")) -> list[DeviceOut]:
    _own_account(p)
    set_session_tenant(db, None, bypass_rls=True)
    session = db.get(UserSession, p.session_id)
    return [DeviceOut(id=d.id, name=d.name, platform=d.platform, created_at=d.created_at, last_seen_at=d.last_seen_at,
                      current=session is not None and session.device_id == d.id)
            for d in approval_service.active_devices(db, p.user.id)]


@router.delete("/devices/{device_id}", response_model=Message)
def remove_device(device_id: uuid.UUID, p: Principal = Depends(get_principal), db: Session = Depends(get_db, scope="function")) -> Message:
    """From the app only: a browser session left open must not be able to switch the protection off."""
    _own_account(p)
    _phone(db, p)
    if not approval_service.revoke_devices(db, p.user.id, device_id):
        raise NotFound("Phone not found")
    p.audit(db, "auth.device_removed", resource_type="mobile_device", resource_id=device_id)
    db.commit()
    return Message(message="Phone removed")
