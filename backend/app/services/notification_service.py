"""In-app notifications (always) and e-mail (only when SMTP is configured — never pretended)."""

from __future__ import annotations

import smtplib
import ssl
import uuid
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import Notification, User

log = get_logger(__name__)


def email_configured() -> bool:
    return bool(get_settings().smtp_host)


def notify(db: Session, tenant_id: uuid.UUID, user_ids: list[uuid.UUID], *, kind: str, title: str,
           body: str | None = None, link: str | None = None, data: dict | None = None, email: bool = True) -> int:
    ids = list(dict.fromkeys(u for u in user_ids if u))
    for uid in ids:
        db.add(Notification(tenant_id=tenant_id, user_id=uid, kind=kind, title=title[:300],
                            body=(body or None) and body[:2000], link=link, data=data or {}))
    db.flush()
    if email and ids and email_configured():
        from app.workers.celery_app import enqueue_email

        for addr in db.scalars(select(User.email).where(User.id.in_(ids))):
            enqueue_email(addr, title, (body or "") + (f"\n\n{get_settings().public_app_url}{link}" if link else ""))
    return len(ids)


def send_email(to: str, subject: str, text: str, *, cc: list[str] | None = None,
               attachments: list[tuple[str, str, bytes]] | None = None, reply_to: str | None = None) -> None:
    s = get_settings()
    if not s.smtp_host:
        log.info("email_not_configured", extra={"to_domain": to.split("@")[-1]})
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject[:200]
    if cc:
        msg["Cc"] = ", ".join(cc)
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(text)
    for name, mime, data in attachments or []:
        maintype, _, subtype = (mime or "application/octet-stream").partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=name)
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
        if s.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if s.smtp_username:
            smtp.login(s.smtp_username, s.smtp_password or "")
        smtp.send_message(msg)
