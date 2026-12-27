"""Sign-in approval from the Doctasens AI mobile app.

- A phone is *enrolled* the first time its owner signs in to the app. It receives a secret kept in the phone's
  secure storage: with it, the same phone can sign in again without a second approval.
- As soon as a person has an enrolled phone, every sign-in on the website (password, Google, Microsoft) and every
  new phone waits for a decision taken on an enrolled phone. No session exists before that decision.
- The screen that signs in shows a two-digit number, to be picked among three on the phone: approving a request
  one did not start is therefore not a reflex tap. A wrong number refuses the request.
- A request lives two minutes, is bound to the browser (or phone) that made it and opens one session only.

Every function expects a bypass-RLS session: identity is cross-tenant.
"""

from __future__ import annotations

import hmac
import random
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, NotFound, Unauthorized
from app.core.logging import get_logger
from app.core.rate_limit import hit
from app.models import LoginChallenge, MobileDevice, Tenant, User, UserSession
from app.security.crypto import new_refresh_token, sha256_hex
from app.services import audit_service

log = get_logger(__name__)
MAX_DEVICES = 5


# ------------------------------------------------------------------ phones
def active_devices(db: Session, user_id: uuid.UUID) -> list[MobileDevice]:
    return list(db.scalars(select(MobileDevice).where(MobileDevice.user_id == user_id, MobileDevice.revoked_at.is_(None))
                           .order_by(MobileDevice.created_at)))


def required_for(db: Session, user: User) -> bool:
    """Lock the account row first: two phones signing in together must not both count as "the first one"."""
    if not get_settings().login_approval_enabled:
        return False
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    return bool(active_devices(db, user.id))


def known_device(db: Session, user: User, device_id: uuid.UUID | None, secret: str | None) -> MobileDevice | None:
    if device_id is None or not secret:
        return None
    device = db.get(MobileDevice, device_id)
    if device is None or device.user_id != user.id or device.revoked_at is not None:
        return None
    return device if hmac.compare_digest(device.secret_hash, sha256_hex(secret)) else None


def enroll(db: Session, user: User, *, name: str, platform: str, ip: str | None) -> tuple[MobileDevice, str]:
    """Trust a phone. Returns (device, secret); the secret is given once."""
    if len(active_devices(db, user.id)) >= MAX_DEVICES:
        raise Conflict("Too many phones on this account: remove one first", code="too_many_devices")
    secret = secrets.token_urlsafe(48)
    device = MobileDevice(user_id=user.id, name=name.strip()[:120] or "Mobile", platform=platform, secret_hash=sha256_hex(secret),
                          last_seen_at=datetime.now(UTC))
    db.add(device)
    db.flush()
    audit_service.record(db, action="auth.device_enrolled", tenant_id=None, actor_user_id=user.id, actor_email=user.email,
                         resource_type="mobile_device", resource_id=device.id, ip_address=ip,
                         details={"name": device.name, "platform": platform})
    _mail(user, "Un téléphone valide désormais vos connexions",
          f"Bonjour {user.full_name},\n\nLe téléphone « {device.name} » a été associé à votre compte Doctasens AI. Vos connexions "
          "au site devront être validées depuis l'application.\n\nSi ce n'est pas vous, changez votre mot de passe et "
          "prévenez votre administrateur : il peut dissocier ce téléphone.")
    return device, secret


def revoke_devices(db: Session, user_id: uuid.UUID, device_id: uuid.UUID | None = None) -> int:
    """Forget one phone, or all of them; closes their sessions and any sign-in still waiting."""
    now = datetime.now(UTC)
    q = select(MobileDevice).where(MobileDevice.user_id == user_id, MobileDevice.revoked_at.is_(None))
    if device_id is not None:
        q = q.where(MobileDevice.id == device_id)
    devices = list(db.scalars(q))
    for d in devices:
        d.revoked_at, d.push_token = now, None
        db.execute(update(UserSession).where(UserSession.device_id == d.id, UserSession.revoked_at.is_(None)).values(revoked_at=now))
    if devices:
        db.execute(update(LoginChallenge).where(LoginChallenge.user_id == user_id, LoginChallenge.status.in_(("pending", "approved")))
                   .values(status="expired"))
    db.flush()
    return len(devices)


def notify_reset(user: User) -> None:
    _mail(user, "Vos téléphones ont été dissociés",
          f"Bonjour {user.full_name},\n\nUn administrateur a dissocié les téléphones de votre compte Doctasens AI. Vos connexions "
          "au site ne demandent plus de validation tant que vous ne vous reconnectez pas dans l'application mobile.")


def _mail(user: User, subject: str, text: str) -> None:
    from app.services.notification_service import email_configured

    if email_configured():
        from app.workers.celery_app import enqueue_email

        enqueue_email(user.email, subject, text)


# ------------------------------------------------------------------ sign-ins waiting for a decision
def request(db: Session, user: User, *, kind: str, via: str, tenant: Tenant | None, ip: str | None, user_agent: str | None,
            device_name: str | None = None) -> tuple[LoginChallenge, str]:
    """Open a request and alert the phones. Returns (request, raw token kept by the browser or phone signing in)."""
    hit(f"approval:{user.id}", 6)
    db.execute(update(LoginChallenge).where(LoginChallenge.user_id == user.id, LoginChallenge.kind == kind,
                                            LoginChallenge.status == "pending").values(status="expired"))
    raw, digest = new_refresh_token()
    c = LoginChallenge(user_id=user.id, tenant_id=tenant.id if tenant else None, kind=kind, via=via, token_hash=digest,
                       number=secrets.randbelow(90) + 10, status="pending", device_name=(device_name or None) and device_name[:120],
                       ip_address=ip, user_agent=(user_agent or "")[:400] or None,
                       expires_at=datetime.now(UTC) + timedelta(seconds=get_settings().login_approval_ttl_seconds))
    db.add(c)
    db.flush()
    audit_service.record(db, action="auth.approval_requested", tenant_id=c.tenant_id, actor_user_id=user.id,
                         actor_email=user.email, ip_address=ip, user_agent=user_agent, details={"kind": kind, "via": via})
    return c, raw


def alert_phones(db: Session, challenge: LoginChallenge) -> None:
    """Call once the request is committed. The alert names no one: the details are read in the app."""
    tokens = [d.push_token for d in active_devices(db, challenge.user_id) if d.push_token]
    if not tokens:
        return
    from app.workers.celery_app import enqueue_push

    try:
        enqueue_push(tokens, "Connexion à valider", "Une connexion à Doctasens AI attend votre décision.",
                     {"type": "login_approval"}, ttl=get_settings().login_approval_ttl_seconds)
    except Exception:  # noqa: BLE001 - queue down: the request still shows in the app
        log.warning("push_enqueue_failed")


def status_of(c: LoginChallenge) -> str:
    return "expired" if c.status in ("pending", "approved") and c.expires_at <= datetime.now(UTC) else c.status


def find(db: Session, raw: str | None, kind: str) -> LoginChallenge:
    c = db.scalar(select(LoginChallenge).where(LoginChallenge.token_hash == sha256_hex(raw or ""), LoginChallenge.kind == kind))
    if c is None:
        raise Unauthorized("No sign-in is waiting for approval", code="approval_unknown")
    return c


def public_view(c: LoginChallenge) -> dict:
    """What the screen that signs in may know."""
    left = int((c.expires_at - datetime.now(UTC)).total_seconds())
    return {"status": status_of(c), "number": c.number, "expires_in": max(0, left)}


def waiting(db: Session, user_id: uuid.UUID) -> list[LoginChallenge]:
    return list(db.scalars(select(LoginChallenge).where(
        LoginChallenge.user_id == user_id, LoginChallenge.status == "pending", LoginChallenge.expires_at > datetime.now(UTC))
        .order_by(LoginChallenge.created_at.desc())))


def choices(c: LoginChallenge) -> list[int]:
    """The right number among three, in an order that stays the same for a given request."""
    rng = random.Random(f"{c.id}:{c.token_hash}")  # noqa: S311 - display order, not a secret
    others = rng.sample([n for n in range(10, 100) if n != c.number], 2)
    out = [c.number, *others]
    rng.shuffle(out)
    return out


def decide(db: Session, user: User, device: MobileDevice, challenge_id: uuid.UUID, *, approve: bool, number: int | None,
           ip: str | None) -> str:
    c = db.scalar(select(LoginChallenge).where(LoginChallenge.id == challenge_id, LoginChallenge.user_id == user.id)
                  .with_for_update().execution_options(populate_existing=True))
    if c is None:
        raise NotFound("Sign-in request not found")
    if status_of(c) != "pending":
        raise Conflict("This request is no longer waiting", code="approval_closed", details={"status": status_of(c)})
    wrong = approve and number != c.number
    c.status = "approved" if approve and not wrong else "denied"
    c.decided_at, c.decided_by = datetime.now(UTC), device.id
    audit_service.record(db, action=f"auth.approval_{c.status}", tenant_id=c.tenant_id, actor_user_id=user.id, actor_email=user.email,
                         outcome="success" if c.status == "approved" else "failure", ip_address=ip,
                         details={"kind": c.kind, "device": device.name, "requested_from": c.ip_address,
                                  **({"reason": "wrong_number"} if wrong else {})})
    db.flush()
    return "wrong_number" if wrong else c.status


def consume(db: Session, raw: str | None, kind: str) -> tuple[LoginChallenge, User]:
    """Exchange an approved request for the right to open one session. Atomic: a second call finds it used."""
    c = find(db, raw, kind)
    state = status_of(c)
    if state == "pending":
        raise Conflict("Still waiting for approval", code="approval_pending")
    if state == "denied":
        raise Forbidden("The sign-in was refused from the mobile app", code="approval_denied")
    done = db.execute(update(LoginChallenge).where(LoginChallenge.id == c.id, LoginChallenge.status == "approved",
                                                   LoginChallenge.expires_at > datetime.now(UTC)).values(status="used"))
    if state != "approved" or not done.rowcount:
        raise Forbidden("This sign-in request has expired", code="approval_expired")
    user = db.get(User, c.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("User inactive")
    return c, user


# ------------------------------------------------------------------ push (Expo relays to APNs and FCM)
def send_push(tokens: list[str], title: str, body: str, data: dict, ttl: int) -> None:
    import httpx

    from app.database.session import session_scope

    r = httpx.post(get_settings().expo_push_url, timeout=10, json=[
        {"to": t, "title": title, "body": body, "data": data, "ttl": ttl, "priority": "high", "sound": "default",
         "channelId": "connexions"} for t in tokens])
    r.raise_for_status()
    dead = [t for t, res in zip(tokens, r.json().get("data", []), strict=False)
            if (res.get("details") or {}).get("error") == "DeviceNotRegistered"]
    if dead:
        with session_scope(bypass_rls=True) as db:
            db.execute(update(MobileDevice).where(MobileDevice.push_token.in_(dead)).values(push_token=None))
