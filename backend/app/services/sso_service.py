"""Sign in with Google or Microsoft (OpenID Connect, authorization code + PKCE).

The platform team configures each provider (client id, encrypted secret, Microsoft directory). A person signs in
only if:
- an account already linked to this external identity exists, or
- an account with the same, *verified* e-mail exists (it is then linked), or
- auto-provisioning is on and the address belongs to a domain an organisation has verified: the account is created
  as a standard user of that organisation.
Microsoft e-mails are trusted only from a fixed directory, or when Entra marks the domain as verified (xms_edov),
to rule out the "nOAuth" impersonation pattern. ID tokens are checked against the provider's signing keys.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.core.logging import get_logger
from app.models import ActionToken, IdentityProvider, Role, TenantIdentityProvider, User, UserIdentity, UserRole
from app.security import secrets as secret_box

log = get_logger(__name__)
STATE_TTL = 600
GENERIC_DIRECTORIES = {"common", "organizations", "consumers"}


@dataclass(frozen=True)
class Spec:
    label: str
    scope: str = "openid email profile"


SPECS = {"google": Spec("Google"), "microsoft": Spec("Microsoft")}


def _spec(provider: str) -> Spec:
    if provider not in SPECS:
        raise NotFound("Unknown sign-in provider")
    return SPECS[provider]


Cfg = IdentityProvider | TenantIdentityProvider


def _directory(cfg: Cfg) -> str:
    return (cfg.directory or "organizations").strip() or "organizations"


def discovery_url(provider: str, cfg: Cfg | None) -> str:
    if provider == "google":
        return "https://accounts.google.com/.well-known/openid-configuration"
    return f"https://login.microsoftonline.com/{_directory(cfg) if cfg else 'organizations'}/v2.0/.well-known/openid-configuration"


def redirect_uri(provider: str) -> str:
    s = get_settings()
    return f"{s.public_app_url.rstrip('/')}{s.api_prefix}/auth/sso/{provider}/callback"


# ------------------------------------------------------------------ configuration (Pilot)
def get(db: Session, provider: str) -> IdentityProvider | None:
    _spec(provider)
    return db.scalar(select(IdentityProvider).where(IdentityProvider.provider == provider))


def view(provider: str, cfg: Cfg | None) -> dict:
    return {"provider": provider, "label": SPECS[provider].label, "enabled": bool(cfg and cfg.enabled),
            "configured": bool(cfg and cfg.client_id and cfg.client_secret_encrypted),
            "client_id": cfg.client_id if cfg else None, "client_secret_hint": cfg.client_secret_hint if cfg else None,
            "directory": (cfg.directory if cfg else None) if provider == "microsoft" else None,
            "auto_provision": bool(cfg and cfg.auto_provision), "redirect_uri": redirect_uri(provider),
            "last_test_status": cfg.last_test_status if cfg else None, "last_test_at": cfg.last_test_at if cfg else None,
            "updated_at": cfg.updated_at if cfg else None,
            **({"enforce": bool(cfg and cfg.enforce)} if isinstance(cfg, TenantIdentityProvider) or cfg is None else {})}


def save(db: Session, provider: str, *, client_id: str | None, client_secret: str | None, directory: str | None,
         enabled: bool, auto_provision: bool, actor_id: uuid.UUID) -> IdentityProvider:
    cfg = get(db, provider)
    if cfg is None:
        cfg = IdentityProvider(provider=provider)
        db.add(cfg)
    _apply(db, cfg, provider, client_id=client_id, client_secret=client_secret, directory=directory, enabled=enabled,
           auto_provision=auto_provision, actor_id=actor_id)
    return cfg


def get_tenant(db: Session, tenant_id: uuid.UUID, provider: str) -> TenantIdentityProvider | None:
    _spec(provider)
    return db.scalar(select(TenantIdentityProvider).where(TenantIdentityProvider.tenant_id == tenant_id,
                                                          TenantIdentityProvider.provider == provider))


def tenant_views(db: Session, tenant_id: uuid.UUID) -> list[dict]:
    return [view(p, get_tenant(db, tenant_id, p)) for p in SPECS]


def save_tenant(db: Session, tenant_id: uuid.UUID, provider: str, *, client_id: str | None, client_secret: str | None,
                directory: str | None, enabled: bool, auto_provision: bool, enforce: bool, actor_id: uuid.UUID) -> TenantIdentityProvider:
    cfg = get_tenant(db, tenant_id, provider)
    if cfg is None:
        cfg = TenantIdentityProvider(tenant_id=tenant_id, provider=provider)
        db.add(cfg)
    _apply(db, cfg, provider, client_id=client_id, client_secret=client_secret, directory=directory, enabled=enabled,
           auto_provision=auto_provision, actor_id=actor_id)
    if enforce and not cfg.enabled:
        raise ValidationFailed("Enable this sign-in before making it mandatory", code="sso_enforce_disabled")
    cfg.enforce = enforce
    db.flush()
    return cfg


def _apply(db: Session, cfg: Cfg, provider: str, *, client_id: str | None, client_secret: str | None,
           directory: str | None, enabled: bool, auto_provision: bool, actor_id: uuid.UUID) -> None:
    cfg.client_id = (client_id or "").strip() or None
    if client_secret:  # empty = keep the stored secret
        cfg.client_secret_encrypted = secret_box.encrypt(client_secret.strip())
        cfg.client_secret_hint = secret_box.hint(client_secret.strip())
    if provider == "microsoft":
        d = (directory or "").strip()
        if d and not all(c.isalnum() or c in "-." for c in d):
            raise ValidationFailed("Directory must be organizations, common, a tenant id or a domain", code="invalid_directory")
        cfg.directory = d or "organizations"
    if enabled and not (cfg.client_id and cfg.client_secret_encrypted):
        raise ValidationFailed("Enter the client id and secret before enabling this sign-in", code="sso_incomplete")
    cfg.enabled, cfg.auto_provision, cfg.updated_by = enabled, auto_provision, actor_id
    db.flush()


def test(db: Session, provider: str, cfg: Cfg | None = None) -> dict:
    """Reach the provider's discovery document (checks the directory and the server's network access)."""
    cfg = cfg if cfg is not None else get(db, provider)
    try:
        r = httpx.get(discovery_url(provider, cfg), timeout=8)
        r.raise_for_status()
        ok = "authorization_endpoint" in r.json()
        detail = "Fournisseur joignable" if ok else "Réponse inattendue du fournisseur"
    except Exception as exc:  # noqa: BLE001 - reported to the Pilot as is
        ok, detail = False, f"Fournisseur injoignable ({type(exc).__name__})"
    if cfg is not None:
        cfg.last_test_status, cfg.last_test_at = ("ok" if ok else "failure"), datetime.now(UTC)
        db.flush()
    return {"ok": ok, "detail": detail, "configured": bool(cfg and cfg.client_id and cfg.client_secret_encrypted)}


def _tenant_cfgs_for(db: Session, email: str | None) -> dict[str, TenantIdentityProvider]:
    if not email or "@" not in email:
        return {}
    from app.services import domain_service

    owner = domain_service.owner_of(email)
    if owner is None:
        return {}
    return {c.provider: c for c in db.scalars(select(TenantIdentityProvider).where(
        TenantIdentityProvider.tenant_id == owner, TenantIdentityProvider.enabled))}


def public_list(db: Session, email: str | None = None) -> list[dict]:
    """Providers the login page can offer; with an e-mail, the organisation's own sign-in is taken into account."""
    rows = {c.provider: c for c in db.scalars(select(IdentityProvider))}
    own = _tenant_cfgs_for(db, email)
    return [{"id": p, "label": s.label, "enabled": bool(p in own or (rows.get(p) and rows[p].enabled)),
             "organisation": p in own, "required": bool(own.get(p) and own[p].enforce)} for p, s in SPECS.items()]


def enforced_for(db: Session, user: User) -> list[str]:
    """Providers a person must use instead of a password (empty = password allowed). Never locks out platform
    staff or the organisation's administrators."""
    if user.platform_role is not None:
        return []
    own = _tenant_cfgs_for(db, user.email)
    required = [p for p, c in own.items() if c.enforce]
    if not required:
        return []
    tenant_id = next(iter(own.values())).tenant_id
    is_admin = db.scalar(select(UserRole.id).join(Role, Role.id == UserRole.role_id).where(
        UserRole.tenant_id == tenant_id, UserRole.user_id == user.id, Role.code == "tenant_admin"))
    return [] if is_admin else required


# ------------------------------------------------------------------ flow
def _sign(payload: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()
    mac = hmac.new(get_settings().secret_key.encode(), f"sso:{body}".encode(), hashlib.sha256).hexdigest()
    return f"{body}.{mac}"


def _unsign(value: str | None) -> dict:
    try:
        body, mac = (value or "").rsplit(".", 1)
        good = hmac.new(get_settings().secret_key.encode(), f"sso:{body}".encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac, good):
            raise ValueError
        data = json.loads(base64.urlsafe_b64decode(body.encode()))
    except Exception as exc:  # noqa: BLE001
        raise Forbidden("Sign-in session expired, please try again", code="sso_state") from exc
    if time.time() - data.get("ts", 0) > STATE_TTL:
        raise Forbidden("Sign-in session expired, please try again", code="sso_state")
    return data


def _enabled(db: Session, provider: str, tenant_id: str | None = None) -> Cfg:
    _spec(provider)
    if tenant_id:
        tcfg = get_tenant(db, uuid.UUID(tenant_id), provider)
        if tcfg is not None and tcfg.enabled and tcfg.client_id and tcfg.client_secret_encrypted:
            return tcfg
        raise Forbidden(f"{SPECS[provider].label} sign-in is not configured", code="sso_not_configured")
    cfg = get(db, provider)
    if cfg is None or not cfg.enabled or not cfg.client_id or not cfg.client_secret_encrypted:
        raise Forbidden(f"{SPECS[provider].label} sign-in is not configured", code="sso_not_configured")
    return cfg


def _metadata(provider: str, cfg: Cfg) -> dict:
    r = httpx.get(discovery_url(provider, cfg), timeout=8)
    r.raise_for_status()
    return r.json()


def start(db: Session, provider: str, email: str | None = None, app_challenge: str | None = None) -> tuple[str, str]:
    """Returns (authorization URL, signed state cookie). With an e-mail of a verified organisation domain, that
    organisation's own sign-in is used when it has one. app_challenge: the flow was opened by the mobile app."""
    own = _tenant_cfgs_for(db, email).get(provider)
    tid = str(own.tenant_id) if own is not None else None
    cfg = _enabled(db, provider, tid)
    meta = _metadata(provider, cfg)
    state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    params = {"client_id": cfg.client_id, "response_type": "code", "redirect_uri": redirect_uri(provider),
              "scope": SPECS[provider].scope, "state": state, "nonce": nonce, "code_challenge": challenge,
              "code_challenge_method": "S256", "prompt": "select_account"}
    if email and "@" in email:
        params["login_hint"] = email
    cookie = _sign({"p": provider, "s": state, "n": nonce, "v": verifier, "t": tid, "m": app_challenge, "ts": int(time.time())})
    return f"{meta['authorization_endpoint']}?{urlencode(params)}", cookie


def app_challenge_of(cookie: str | None) -> str | None:
    """The mobile app's challenge when it opened this flow (None: the website did, or the cookie is unusable)."""
    try:
        return _unsign(cookie).get("m")
    except Forbidden:
        return None


# The browser hands the result to the app through a link another app could intercept: the code is useless without the
# verifier that only the app that started the flow holds (PKCE). Single use, two minutes.
def issue_app_code(db: Session, user: User, provider: str, app_challenge: str) -> str:
    raw = secrets.token_urlsafe(32)
    db.add(ActionToken(user_id=user.id, purpose=f"app_{provider}", expires_at=datetime.now(UTC) + timedelta(minutes=2),
                       token_hash=hashlib.sha256(f"{raw}:{app_challenge}".encode()).hexdigest()))
    db.flush()
    return raw


def redeem_app_code(db: Session, code: str, verifier: str) -> tuple[User, str]:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    now = datetime.now(UTC)
    row = db.execute(update(ActionToken).where(
        ActionToken.token_hash == hashlib.sha256(f"{code}:{challenge}".encode()).hexdigest(),
        ActionToken.purpose.like("app\\_%"), ActionToken.used_at.is_(None), ActionToken.expires_at > now)
        .values(used_at=now).returning(ActionToken.user_id, ActionToken.purpose)).first()
    user = db.get(User, row.user_id) if row else None
    if row is None or user is None or not user.is_active:
        raise Forbidden("Sign-in session expired, please try again", code="sso_state")
    return user, row.purpose.removeprefix("app_")


@dataclass
class ExternalIdentity:
    subject: str
    email: str | None
    email_verified: bool
    name: str


def _identity(provider: str, cfg: Cfg, meta: dict, code: str, flow: dict) -> ExternalIdentity:
    token = httpx.post(meta["token_endpoint"], timeout=10, data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(provider),
        "client_id": cfg.client_id, "client_secret": secret_box.decrypt(cfg.client_secret_encrypted or ""),
        "code_verifier": flow["v"]})
    if token.status_code != 200:
        log.warning("sso_token_exchange_failed", extra={"provider": provider, "status": token.status_code})
        raise Forbidden("The provider refused the sign-in", code="sso_exchange")
    id_token = token.json().get("id_token")
    if not id_token:
        raise Forbidden("The provider returned no identity", code="sso_exchange")
    key = jwt.PyJWKClient(meta["jwks_uri"]).get_signing_key_from_jwt(id_token).key
    claims = jwt.decode(id_token, key, algorithms=["RS256"], audience=cfg.client_id,
                        options={"verify_iss": False, "require": ["exp", "iat", "sub", "iss"]})
    if claims.get("nonce") != flow["n"]:
        raise Forbidden("Invalid sign-in response", code="sso_nonce")
    if provider == "google":
        if claims["iss"] not in ("https://accounts.google.com", "accounts.google.com"):
            raise Forbidden("Invalid sign-in response", code="sso_issuer")
        return ExternalIdentity(subject=claims["sub"], email=(claims.get("email") or "").lower() or None,
                                email_verified=claims.get("email_verified") is True, name=claims.get("name") or "")
    tid = claims.get("tid", "")
    if claims["iss"] != f"https://login.microsoftonline.com/{tid}/v2.0":
        raise Forbidden("Invalid sign-in response", code="sso_issuer")
    fixed = _directory(cfg).lower() not in GENERIC_DIRECTORIES
    email = (claims.get("email") or claims.get("preferred_username") or "").lower() or None
    return ExternalIdentity(subject=f"{tid}:{claims.get('oid') or claims['sub']}", email=email,
                            email_verified=bool(email) and (fixed or claims.get("xms_edov") in (True, "1", 1)),
                            name=claims.get("name") or "")


def complete(db: Session, provider: str, *, code: str, state: str, cookie: str | None) -> User:
    """Must be called with a bypass-RLS session. Returns the signed-in account (created when allowed)."""
    flow = _unsign(cookie)
    if flow.get("p") != provider or not hmac.compare_digest(flow.get("s", ""), state or ""):
        raise Forbidden("Sign-in session expired, please try again", code="sso_state")
    cfg = _enabled(db, provider, flow.get("t"))
    ext = _identity(provider, cfg, _metadata(provider, cfg), code, flow)
    return _resolve(db, provider, cfg, ext)


def _resolve(db: Session, provider: str, cfg: Cfg, ext: ExternalIdentity) -> User:
    link = db.scalar(select(UserIdentity).where(UserIdentity.provider == provider, UserIdentity.subject == ext.subject))
    user = db.get(User, link.user_id) if link else None
    if user is None:
        if not (ext.email and ext.email_verified):
            raise Forbidden("Your provider did not confirm this e-mail address", code="sso_email_unverified")
        user = db.scalar(select(User).where(User.email == ext.email))
        if user is None:
            user = _provision(db, cfg, ext)
        link = UserIdentity(user_id=user.id, provider=provider, subject=ext.subject, email=ext.email)
        db.add(link)
    if not user.is_active:
        raise Forbidden("This account is disabled", code="account_disabled")
    link.last_login_at = datetime.now(UTC)
    db.flush()
    return user


def _provision(db: Session, cfg: Cfg, ext: ExternalIdentity) -> User:
    from app.services import domain_service, user_service

    owner = domain_service.owner_of(ext.email or "")
    if isinstance(cfg, TenantIdentityProvider) and owner != cfg.tenant_id:
        owner = None  # an organisation's own sign-in only creates accounts for its own domains
    if not cfg.auto_provision or owner is None:
        raise Forbidden("No account exists for this address: ask your administrator to invite you", code="sso_no_account")
    m = user_service.add_member(db, owner, email=ext.email or "", full_name=ext.name or (ext.email or "").split("@")[0],
                                password=None, department=None, job_title=None, role_codes=["standard_user"],
                                by_platform=True)
    from app.models import MembershipStatus

    m.status = MembershipStatus.active  # the provider vouched for the address: no invitation step
    db.flush()
    return db.get(User, m.user_id)  # type: ignore[return-value]
