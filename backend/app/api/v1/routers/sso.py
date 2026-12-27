"""Sign in with Google / Microsoft: public flow endpoints and the Pilot's configuration screen."""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import DomainError
from app.core.logging import get_logger
from app.database.session import get_db, set_session_tenant
from app.security.context import Principal, require, require_platform
from app.services import approval_service, auth_service, sso_service

router = APIRouter(tags=["SSO"])
log = get_logger(__name__)
STATE_COOKIE = "documind_sso"


def _login_url(**params: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}/login?{urlencode(params)}"


def _app_url(**params: str) -> str:
    return f"{get_settings().mobile_app_scheme}://sso?{urlencode(params)}"


@router.get("/auth/sso/providers")
def providers(email: str | None = None, db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    """Public: which external sign-ins the login page can offer (with an e-mail: the organisation's own, if any).
    Answers the same shape for every address, so it does not reveal whether an account exists."""
    set_session_tenant(db, None, bypass_rls=True)
    return sso_service.public_list(db, (email or "").strip().lower()[:320] or None)


@router.get("/auth/sso/{provider}/start")
def start(provider: str, email: str | None = None,
          app_challenge: str | None = Query(default=None, pattern=r"^[A-Za-z0-9_-]{43}$"),
          db: Session = Depends(get_db, scope="function")) -> RedirectResponse:
    """app_challenge (S256 of a verifier kept by the mobile app): the result goes back to the app, not to the website."""
    set_session_tenant(db, None, bypass_rls=True)
    result_url = _app_url if app_challenge else _login_url
    try:
        url, state = sso_service.start(db, provider, (email or "").strip().lower()[:320] or None, app_challenge)
    except DomainError as exc:
        return RedirectResponse(result_url(sso="error", reason=exc.code or "sso_error"), status_code=303)
    except Exception:  # noqa: BLE001 - provider unreachable
        log.warning("sso_start_failed", extra={"provider": provider})
        return RedirectResponse(result_url(sso="error", reason="sso_unreachable"), status_code=303)
    s = get_settings()
    resp = RedirectResponse(url, status_code=303)
    # Lax (not Strict): the provider sends the browser back with a top-level GET, which must carry this cookie.
    resp.set_cookie(STATE_COOKIE, state, httponly=True, secure=s.secure_cookies, samesite="lax",
                    max_age=sso_service.STATE_TTL, path=f"{s.api_prefix}/auth/sso")
    return resp


@router.get("/auth/sso/{provider}/callback")
def callback(provider: str, request: Request, code: str | None = None, state: str | None = None,
             error: str | None = None, db: Session = Depends(get_db, scope="function"),
             flow: str | None = Cookie(default=None, alias=STATE_COOKIE)) -> RedirectResponse:
    from app.api.v1.routers.auth import _set_cookie, set_approval_cookie

    s = get_settings()
    app_challenge = sso_service.app_challenge_of(flow)
    result_url = _app_url if app_challenge else _login_url
    set_session_tenant(db, None, bypass_rls=True)
    ip, ua = (request.client.host if request.client else None), request.headers.get("user-agent")
    if error or not code:
        target = result_url(sso="error", reason="sso_cancelled" if error == "access_denied" else "sso_error")
        resp = RedirectResponse(target, status_code=303)
    else:
        try:
            user = sso_service.complete(db, provider, code=code, state=state or "", cookie=flow)
            tenant = auth_service.default_tenant(db, user)
            if app_challenge:  # the app exchanges the code itself (/auth/mobile/sso/exchange)
                app_code = sso_service.issue_app_code(db, user, provider, app_challenge)
                db.commit()
                resp = RedirectResponse(result_url(sso="ok", code=app_code), status_code=303)
            elif approval_service.required_for(db, user):
                challenge, raw = approval_service.request(db, user, kind="web", via=provider, tenant=tenant, ip=ip, user_agent=ua)
                db.commit()
                approval_service.alert_phones(db, challenge)
                resp = RedirectResponse(result_url(sso="approval"), status_code=303)
                set_approval_cookie(resp, raw)
            else:
                issued = auth_service.open_session(db, user=user, tenant=tenant, ip=ip, user_agent=ua, details={"via": provider})
                db.commit()
                resp = RedirectResponse(result_url(sso="ok"), status_code=303)
                _set_cookie(resp, issued.refresh_token)
        except DomainError as exc:
            db.rollback()
            resp = RedirectResponse(result_url(sso="error", reason=exc.code or "sso_error"), status_code=303)
        except Exception:  # noqa: BLE001 - provider / network failure: never a stack trace to the browser
            db.rollback()
            log.exception("sso_callback_failed", extra={"provider": provider})
            resp = RedirectResponse(result_url(sso="error", reason="sso_error"), status_code=303)
    resp.delete_cookie(STATE_COOKIE, path=f"{s.api_prefix}/auth/sso")
    return resp


# ------------------------------------------------------------------ Pilot configuration
class ProviderIn(BaseModel):
    client_id: str | None = Field(default=None, max_length=300)
    client_secret: str | None = Field(default=None, max_length=500)
    directory: str | None = Field(default=None, max_length=100)
    enabled: bool = False
    auto_provision: bool = False


@router.get("/platform/sso")
def list_config(_: Principal = Depends(require_platform("platform:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    set_session_tenant(db, None, bypass_rls=True)
    return [sso_service.view(p, sso_service.get(db, p)) for p in sso_service.SPECS]


@router.put("/platform/sso/{provider}")
def save_config(provider: str, body: ProviderIn, p: Principal = Depends(require_platform("platform:administer")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    cfg = sso_service.save(db, provider, client_id=body.client_id, client_secret=body.client_secret,
                           directory=body.directory, enabled=body.enabled, auto_provision=body.auto_provision,
                           actor_id=p.user.id)
    p.audit(db, "platform.sso_configured", tenant_id=None, resource_type="identity_provider", resource_id=cfg.id,
            details={"provider": provider, "enabled": cfg.enabled, "auto_provision": cfg.auto_provision,
                     "secret_changed": bool(body.client_secret)})
    return sso_service.view(provider, cfg)


@router.post("/platform/sso/{provider}/test")
def test_config(provider: str, _: Principal = Depends(require_platform("platform:administer")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    sso_service._spec(provider)
    return sso_service.test(db, provider)


# ------------------------------------------------------------------ organisation's own sign-in (admin or Pilot)
class TenantProviderIn(ProviderIn):
    enforce: bool = False


def _tenant_save(db: Session, tenant_id: uuid.UUID, provider: str, body: TenantProviderIn, p: Principal,
                 by_platform: bool) -> dict[str, Any]:
    cfg = sso_service.save_tenant(db, tenant_id, provider, client_id=body.client_id, client_secret=body.client_secret,
                                  directory=body.directory, enabled=body.enabled, auto_provision=body.auto_provision,
                                  enforce=body.enforce, actor_id=p.user.id)
    p.audit(db, "platform.tenant_sso_configured" if by_platform else "tenant.sso_configured",
            tenant_id=None if by_platform else p.tenant_id, resource_type="tenant_identity_provider", resource_id=cfg.id,
            details={"provider": provider, "enabled": cfg.enabled, "enforce": cfg.enforce, "tenant_id": str(tenant_id),
                     "secret_changed": bool(body.client_secret)})
    return sso_service.view(provider, cfg)


@router.get("/tenant/sso")
def tenant_list(p: Principal = Depends(require("tenant_settings:administer")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return sso_service.tenant_views(db, p.tenant_id)


@router.put("/tenant/sso/{provider}")
def tenant_save(provider: str, body: TenantProviderIn, p: Principal = Depends(require("tenant_settings:administer")),
                db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return _tenant_save(db, p.tenant_id, provider, body, p, by_platform=False)


@router.post("/tenant/sso/{provider}/test")
def tenant_test(provider: str, p: Principal = Depends(require("tenant_settings:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return sso_service.test(db, provider, sso_service.get_tenant(db, p.tenant_id, provider))


@router.get("/platform/tenants/{tenant_id}/sso")
def pilot_tenant_list(tenant_id: uuid.UUID, _: Principal = Depends(require_platform("platform:read")),
                      db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    set_session_tenant(db, None, bypass_rls=True)
    return sso_service.tenant_views(db, tenant_id)


@router.put("/platform/tenants/{tenant_id}/sso/{provider}")
def pilot_tenant_save(tenant_id: uuid.UUID, provider: str, body: TenantProviderIn,
                      p: Principal = Depends(require_platform("platform:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    from app.core.errors import NotFound
    from app.models import Tenant

    set_session_tenant(db, None, bypass_rls=True)
    if db.get(Tenant, tenant_id) is None:
        raise NotFound("Tenant not found")
    return _tenant_save(db, tenant_id, provider, body, p, by_platform=True)


@router.post("/platform/tenants/{tenant_id}/sso/{provider}/test")
def pilot_tenant_test(tenant_id: uuid.UUID, provider: str, _: Principal = Depends(require_platform("platform:administer")),
                      db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    set_session_tenant(db, None, bypass_rls=True)
    return sso_service.test(db, provider, sso_service.get_tenant(db, tenant_id, provider))
