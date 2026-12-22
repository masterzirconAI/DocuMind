"""Outgoing e-mail (SMTP) settings, editable by the platform team from the Pilot portal.

The Pilot's settings live in ``system_settings`` (key ``email.smtp``, password Fernet-encrypted) and take effect on
the next e-mail, in the API and in the workers alike: they are read at send time, never cached at start-up.
Environment variables (DOCUMIND_SMTP_*) remain the fallback while the Pilot has not enabled its own settings.
"""

from __future__ import annotations

import smtplib
import ssl
import uuid
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.models import SystemSetting
from app.security import secrets as secret_box

KEY = "email.smtp"


@dataclass(frozen=True)
class SmtpConfig:
    host: str | None
    port: int
    username: str | None
    password: str | None
    security: str  # starttls | ssl | none
    from_header: str
    reply_to: str | None
    source: str  # pilot | environment | none

    @property
    def configured(self) -> bool:
        return bool(self.host)


def _row(db: Session) -> SystemSetting | None:
    return db.scalar(select(SystemSetting).where(SystemSetting.key == KEY))


def _stored(db: Session) -> dict:
    row = _row(db)
    return dict(row.value) if row and isinstance(row.value, dict) else {}


def _from_env() -> SmtpConfig:
    s = get_settings()
    return SmtpConfig(host=s.smtp_host, port=s.smtp_port, username=s.smtp_username, password=s.smtp_password,
                      security="starttls" if s.smtp_starttls else "none", from_header=s.smtp_from, reply_to=None,
                      source="environment" if s.smtp_host else "none")


def effective(db: Session | None = None) -> SmtpConfig:
    """Settings used for the next e-mail: the Pilot's when enabled, else the environment's."""
    if db is None:
        from app.database.session import session_scope

        try:
            with session_scope(bypass_rls=True) as own:
                return effective(own)
        except Exception:  # noqa: BLE001 - database unreachable: e-mail falls back to the environment
            return _from_env()
    v = _stored(db)
    if not v.get("enabled") or not v.get("host"):
        return _from_env()
    password = secret_box.decrypt(v["password_encrypted"]) if v.get("password_encrypted") else None
    name, email = v.get("from_name") or "Doctasens AI", v.get("from_email") or ""
    return SmtpConfig(host=v["host"], port=int(v.get("port") or 587), username=v.get("username") or None,
                      password=password, security=v.get("security") or "starttls",
                      from_header=formataddr((name, email)) if email else get_settings().smtp_from,
                      reply_to=v.get("reply_to") or None, source="pilot")


def view(db: Session) -> dict:
    v = _stored(db)
    eff = effective(db)
    return {"enabled": bool(v.get("enabled")), "host": v.get("host"), "port": v.get("port") or 587,
            "username": v.get("username"), "password_hint": v.get("password_hint"), "security": v.get("security") or "starttls",
            "from_name": v.get("from_name") or "Doctasens AI", "from_email": v.get("from_email"), "reply_to": v.get("reply_to"),
            "updated_at": v.get("updated_at"), "last_test": v.get("last_test"),
            "active_source": eff.source, "environment_configured": bool(get_settings().smtp_host)}


def save(db: Session, *, data: dict, actor_id: uuid.UUID) -> dict:
    from datetime import UTC, datetime

    v = _stored(db)
    host = (data.get("host") or "").strip() or None
    if host and (" " in host or "/" in host):
        raise ValidationFailed("Enter a host name such as smtp.example.com", code="invalid_host")
    from_email = (data.get("from_email") or "").strip() or None
    if from_email and "@" not in parseaddr(from_email)[1]:
        raise ValidationFailed("Enter a valid sender address", code="invalid_from")
    if data.get("security") not in ("starttls", "ssl", "none"):
        raise ValidationFailed("Unknown connection security", code="invalid_security")
    if data.get("enabled") and not (host and from_email):
        raise ValidationFailed("Enter the server and the sender address before enabling", code="smtp_incomplete")
    v.update({"enabled": bool(data.get("enabled")), "host": host, "port": int(data.get("port") or 587),
              "username": (data.get("username") or "").strip() or None, "security": data["security"],
              "from_name": (data.get("from_name") or "").strip() or "Doctasens AI", "from_email": from_email,
              "reply_to": (data.get("reply_to") or "").strip() or None,
              "updated_at": datetime.now(UTC).isoformat(), "updated_by": str(actor_id)})
    if data.get("clear_password"):
        v.pop("password_encrypted", None)
        v.pop("password_hint", None)
    elif data.get("password"):
        v["password_encrypted"] = secret_box.encrypt(data["password"])
        v["password_hint"] = secret_box.hint(data["password"])
    row = _row(db)
    if row is None:
        db.add(SystemSetting(key=KEY, value=v, description="Outgoing e-mail (SMTP), managed from the Pilot portal"))
    else:
        row.value = v  # new dict → SQLAlchemy sees the JSONB change
    db.flush()
    return view(db)


def deliver(cfg: SmtpConfig, msg: EmailMessage) -> None:
    if cfg.security == "ssl":
        client: smtplib.SMTP = smtplib.SMTP_SSL(cfg.host or "", cfg.port, timeout=20, context=ssl.create_default_context())
    else:
        client = smtplib.SMTP(cfg.host or "", cfg.port, timeout=20)
    with client as smtp:
        if cfg.security == "starttls":
            smtp.starttls(context=ssl.create_default_context())
        if cfg.username:
            smtp.login(cfg.username, cfg.password or "")
        smtp.send_message(msg)


def send_test(db: Session, to: str) -> dict:
    from datetime import UTC, datetime

    cfg = effective(db)
    if not cfg.configured:
        return {"ok": False, "detail": "Aucun serveur SMTP n'est configuré."}
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg.from_header, to, "Test d'envoi Doctasens AI"
    if cfg.reply_to:
        msg["Reply-To"] = cfg.reply_to
    msg.set_content("Bonjour,\n\nCe message confirme que l'envoi d'e-mails de Doctasens AI fonctionne.\n\n— Doctasens AI")
    try:
        deliver(cfg, msg)
        result = {"ok": True, "detail": f"E-mail de test envoyé à {to} via {cfg.host}:{cfg.port}."}
    except smtplib.SMTPAuthenticationError:
        result = {"ok": False, "detail": "Le serveur a refusé l'identifiant ou le mot de passe."}
    except (smtplib.SMTPException, OSError) as exc:
        result = {"ok": False, "detail": f"Envoi impossible : {type(exc).__name__} — {str(exc)[:160]}"}
    row = _row(db)
    if row is not None and cfg.source == "pilot":
        row.value = {**row.value, "last_test": {"ok": result["ok"], "at": datetime.now(UTC).isoformat(), "to": to}}
        db.flush()
    return {**result, "source": cfg.source}
