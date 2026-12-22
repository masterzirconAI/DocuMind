"""In-app notifications (always) and e-mail (only when SMTP is configured — never pretended)."""

from __future__ import annotations

import uuid
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import Notification, User

log = get_logger(__name__)


def email_configured() -> bool:
    """SMTP settings from the Pilot portal (read at call time) or, failing that, from the environment."""
    from app.services import smtp_service

    return smtp_service.effective().configured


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
            enqueue_email(addr, title, (body or "") + (f"\n\n{get_settings().public_app_url}{link}" if link else ""),
                          tenant_id=tenant_id)
    return len(ids)


def send_email(to: str, subject: str, text: str, *, cc: list[str] | None = None,
               attachments: list[tuple[str, str, bytes]] | None = None, reply_to: str | None = None,
               tenant_id: object | None = None) -> None:
    """Text + HTML e-mail. With a tenant: its display name, reply-to and logo; always the Doctasens AI QR code."""
    from email.utils import formataddr, parseaddr

    from app.services import email_branding, smtp_service

    cfg = smtp_service.effective()
    if not cfg.configured:
        log.info("email_not_configured", extra={"to_domain": to.split("@")[-1]})
        return
    brand = email_branding.load_any(tenant_id)
    sender = formataddr((brand.display_name, parseaddr(cfg.from_header)[1])) if brand else cfg.from_header
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject[:200]
    if cc:
        msg["Cc"] = ", ".join(cc)
    reply = reply_to or (brand.reply_to if brand else None) or cfg.reply_to
    if reply:
        msg["Reply-To"] = reply
    msg.set_content(f"{text}\n\n--\n{brand.display_name if brand else 'Doctasens AI'}\n"
                    f"Envoyé avec Doctasens AI : {email_branding.ABOUT_URL}")
    cids = {"qr": "qr-doctasens@doctasens"}
    if brand and brand.logo_png:
        cids["logo"] = "logo-organisation@doctasens"
    msg.add_alternative(email_branding.render(subject, text, brand, inline_src={k: f"cid:{v}" for k, v in cids.items()}),
                        subtype="html")
    html_part = msg.get_payload()[1]
    html_part.add_related(email_branding.about_qr_png(), maintype="image", subtype="png", cid=f"<{cids['qr']}>", filename="doctasens-qr.png")
    if "logo" in cids and brand and brand.logo_png:
        html_part.add_related(brand.logo_png, maintype="image", subtype="png", cid=f"<{cids['logo']}>", filename="logo.png")
    for name, mime, data in attachments or []:
        maintype, _, subtype = (mime or "application/octet-stream").partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream", filename=name)
    smtp_service.deliver(cfg, msg)
