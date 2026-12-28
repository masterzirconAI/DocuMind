"""E-mail domains an organisation controls ("domaines autorisés").

Once a domain is verified for an organisation:
- its people can only be added to that organisation (another organisation's admin is refused; the Pilot is not);
- its admin manages them fully (identity, password) even if the account also exists elsewhere;
- a self-service demo cannot be opened with an address of that domain;
- the admin sees every account of the domain and can attach those not yet in the organisation.

The Pilot adds domains already verified. A tenant admin's domain stays pending until a DNS TXT record proves
ownership, or until the Pilot approves it. Public mailbox domains can never be claimed.
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.logging import get_logger
from app.models import Tenant, TenantDomain, User, UserTenant

log = get_logger(__name__)

DOMAIN_RE = re.compile(r"^(?=.{4,253}$)(?!-)(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}$")
TXT_PREFIX = "filewit-verification="
LEGACY_TXT_PREFIXES = ("doctasens-verification=",)  # records published before the product was renamed
PUBLIC_DOMAINS = frozenset({
    "gmail.com", "googlemail.com", "outlook.com", "outlook.fr", "hotmail.com", "hotmail.fr", "live.com", "live.fr",
    "msn.com", "yahoo.com", "yahoo.fr", "ymail.com", "icloud.com", "me.com", "mac.com", "aol.com", "proton.me",
    "protonmail.com", "gmx.com", "gmx.fr", "gmx.de", "web.de", "mail.com", "orange.fr", "wanadoo.fr", "free.fr",
    "sfr.fr", "neuf.fr", "laposte.net", "bbox.fr", "numericable.fr", "yandex.com", "yandex.ru", "zoho.com",
    "tutanota.com", "fastmail.com", "qq.com", "163.com", "example.com", "documind.internal",
})


def normalize(domain: str) -> str:
    d = domain.strip().lower().lstrip("@").rstrip(".")
    if d.startswith("http://") or d.startswith("https://"):
        d = d.split("://", 1)[1]
    d = d.split("/", 1)[0]
    if not DOMAIN_RE.match(d):
        raise ValidationFailed("Enter a domain such as entreprise.fr", code="invalid_domain")
    if d in PUBLIC_DOMAINS:
        raise ValidationFailed("Public mailbox domains cannot be claimed", code="public_domain")
    return d


def domain_of(email: str) -> str:
    return email.strip().lower().rsplit("@", 1)[-1]


def owner_of(email: str) -> uuid.UUID | None:
    """Tenant that has verified the domain of this address (looked up across tenants, returns an id only)."""
    from app.database.session import session_scope

    with session_scope(bypass_rls=True) as other:
        return other.scalar(select(TenantDomain.tenant_id).where(
            TenantDomain.domain == domain_of(email), TenantDomain.status == "verified"))


def assert_not_foreign(tenant_id: uuid.UUID, email: str) -> None:
    owner = owner_of(email)
    if owner is not None and owner != tenant_id:
        raise Forbidden("This address belongs to a domain managed by another organisation", code="domain_claimed")


def list_domains(db: Session, tenant_id: uuid.UUID) -> list[dict]:
    rows = db.scalars(select(TenantDomain).where(TenantDomain.tenant_id == tenant_id)
                      .order_by(TenantDomain.created_at)).all()
    out = []
    for d in rows:
        users = int(db.scalar(select(func.count()).select_from(User).where(User.email.like(f"%@{d.domain}"))) or 0)
        members = int(db.scalar(select(func.count()).select_from(UserTenant).join(User, User.id == UserTenant.user_id)
                                .where(UserTenant.tenant_id == tenant_id, User.email.like(f"%@{d.domain}"))) or 0)
        out.append({"id": d.id, "domain": d.domain, "status": d.status, "verified_at": d.verified_at,
                    "verified_by": d.verified_by, "created_at": d.created_at, "accounts": users, "members": members,
                    "txt_name": d.domain, "txt_value": f"{TXT_PREFIX}{d.verification_token}"})
    return out


def add(db: Session, tenant_id: uuid.UUID, domain: str, *, actor_id: uuid.UUID | None, by_platform: bool) -> TenantDomain:
    d = normalize(domain)
    from app.database.session import session_scope

    with session_scope(bypass_rls=True) as other:  # the domain is unique across organisations
        taken = other.scalar(select(TenantDomain.tenant_id).where(TenantDomain.domain == d))
    if taken is not None:
        raise Conflict("This domain is already registered" + (" for this organisation" if taken == tenant_id else
                                                             " by another organisation"), code="domain_taken")
    row = TenantDomain(tenant_id=tenant_id, domain=d, verification_token=secrets.token_hex(16), added_by=actor_id,
                       status="verified" if by_platform else "pending",
                       verified_at=datetime.now(UTC) if by_platform else None,
                       verified_by="platform" if by_platform else None)
    db.add(row)
    db.flush()
    return row


def _get(db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID) -> TenantDomain:
    row = db.get(TenantDomain, domain_id)
    if row is None or row.tenant_id != tenant_id:
        raise NotFound("Domain not found")
    return row


def _txt_records(name: str) -> list[str]:
    import dns.resolver

    try:
        answer = dns.resolver.resolve(name, "TXT", lifetime=5)
    except Exception as exc:  # noqa: BLE001 - NXDOMAIN, timeout, no answer: all mean "not found yet"
        log.info("domain_txt_lookup_failed", extra={"domain": name, "error": type(exc).__name__})
        return []
    return [b"".join(r.strings).decode("utf-8", "ignore") for r in answer]


def verify(db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID) -> TenantDomain:
    row = _get(db, tenant_id, domain_id)
    if row.status == "verified":
        return row
    records = set(_txt_records(row.domain))
    if not any(f"{prefix}{row.verification_token}" in records for prefix in (TXT_PREFIX, *LEGACY_TXT_PREFIXES)):
        raise ValidationFailed("The TXT record was not found yet (DNS changes can take a while)", code="txt_not_found")
    row.status, row.verified_at, row.verified_by = "verified", datetime.now(UTC), "dns"
    db.flush()
    return row


def approve(db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID) -> TenantDomain:
    row = _get(db, tenant_id, domain_id)
    row.status, row.verified_at, row.verified_by = "verified", datetime.now(UTC), "platform"
    db.flush()
    return row


def remove(db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID) -> str:
    row = _get(db, tenant_id, domain_id)
    name = row.domain
    db.delete(row)
    db.flush()
    return name


def domain_people(db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID) -> list[dict]:
    """Every account of a verified domain, with whether it is already in this organisation."""
    row = _get(db, tenant_id, domain_id)
    users = db.scalars(select(User).where(User.email.like(f"%@{row.domain}")).order_by(User.full_name)).all()
    member = {m.user_id: m for m in db.scalars(select(UserTenant).where(
        UserTenant.tenant_id == tenant_id, UserTenant.user_id.in_([u.id for u in users])))}
    return [{"id": u.id, "email": u.email, "full_name": u.full_name, "is_active": u.is_active,
             "last_login_at": u.last_login_at, "member": u.id in member,
             "status": member[u.id].status.value if u.id in member else None} for u in users]


def attach(db: Session, tenant_id: uuid.UUID, domain_id: uuid.UUID, user_id: uuid.UUID) -> UserTenant:
    """Bring an existing account of the domain into the organisation as a standard user."""
    from app.services import user_service

    row = _get(db, tenant_id, domain_id)
    if row.status != "verified":
        raise ValidationFailed("Verify the domain first", code="domain_pending")
    user = db.get(User, user_id)
    if user is None or domain_of(user.email) != row.domain:
        raise NotFound("No account of this domain")
    return user_service.add_member(db, tenant_id, email=user.email, full_name=user.full_name, password=None,
                                   department=None, job_title=None, role_codes=["standard_user"])


def tenant_name(db: Session, tenant_id: uuid.UUID) -> str:
    t = db.get(Tenant, tenant_id)
    return t.name if t else ""
