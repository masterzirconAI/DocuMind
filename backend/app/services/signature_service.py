"""Electronic signature workflow (simple electronic signature, eIDAS "SES" level).

Lifecycle: a member with ``document:update`` sends the current PDF version to one or more signers
(members or external people), in parallel or in order. Each signer receives a personal link; the raw
token is never stored (SHA-256 only) and is re-issued for every invitation or reminder, so only the most
recent link works. When the last signer signs, the signed PDF (original pages stamped with a reference +
a certificate page with the evidence) becomes a new version of the document.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import re
import secrets
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, DomainError, Forbidden, NotFound, ValidationFailed
from app.core.logging import get_logger
from app.models import Document, MembershipStatus, User, UserTenant
from app.models.signature import SignatureRequest, SignatureSigner
from app.services import document_service
from app.storage.providers import get_storage

log = get_logger(__name__)

MAX_SIGNERS = 20
# The signed version holds the same content plus the certificate page: refresh text and index, but do not
# re-split (the certificate would look like a second document) nor re-classify.
SIGNED_VERSION_STEPS = ["antivirus", "text_extraction", "language", "indexing", "publication"]
MAX_IMAGE_BYTES = 200_000
CONSENT_TEXT = ("Je reconnais avoir pris connaissance du document présenté et j'accepte de le signer "
                "électroniquement. Je consens à ce que ma signature, mon nom, la date, mon adresse IP et "
                "l'empreinte du document soient conservés comme preuve.")


class SignatureGone(DomainError):
    status_code = 410
    code = "signature_closed"


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _new_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    return raw, _hash(raw)


def sign_link(raw: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}/sign/{raw}"


def _now() -> datetime:
    return datetime.now(UTC)


# ----------------------------------------------------------------------------- queries
def signers_of(db: Session, req: SignatureRequest) -> list[SignatureSigner]:
    return list(db.scalars(select(SignatureSigner).where(SignatureSigner.request_id == req.id)
                           .order_by(SignatureSigner.position, SignatureSigner.created_at)))


def _turn(signers: list[SignatureSigner], req: SignatureRequest) -> list[SignatureSigner]:
    """The signers who may sign now: everyone pending (parallel) or the first pending position (sequential)."""
    pending = [s for s in signers if s.status == "pending"]
    if not req.sequential or not pending:
        return pending
    first = min(s.position for s in pending)
    return [s for s in pending if s.position == first]


def request_out(db: Session, req: SignatureRequest, *, viewer_id: uuid.UUID | None = None) -> dict[str, Any]:
    signers = signers_of(db, req)
    turn = {s.id for s in _turn(signers, req)} if req.status == "pending" else set()
    doc = db.get(Document, req.document_id)
    creator = db.get(User, req.created_by)
    return {
        "id": str(req.id), "document_id": str(req.document_id), "document_title": doc.title if doc else None,
        "version_number": req.version_number, "document_sha256": req.document_sha256,
        "title": req.title, "message": req.message, "sequential": req.sequential, "status": req.status,
        "provider": req.provider, "provider_status": req.provider_status,
        "created_by": str(req.created_by), "created_by_name": creator.full_name if creator else None,
        "created_at": req.created_at.isoformat(), "expires_at": req.expires_at.isoformat(),
        "reminder_days": req.reminder_days,
        "completed_at": req.completed_at.isoformat() if req.completed_at else None,
        "signed_version_number": req.signed_version_number, "signed_sha256": req.signed_sha256,
        "cancelled_reason": req.cancelled_reason,
        "signed_count": sum(1 for s in signers if s.status == "signed"), "signer_count": len(signers),
        "can_manage": viewer_id == req.created_by,
        "signers": [{
            "id": str(s.id), "position": s.position, "full_name": s.full_name, "email": s.email,
            "internal": s.user_id is not None, "is_me": viewer_id is not None and s.user_id == viewer_id,
            "status": s.status, "awaiting": s.id in turn,
            "notified_at": s.notified_at.isoformat() if s.notified_at else None,
            "viewed_at": s.viewed_at.isoformat() if s.viewed_at else None,
            "signed_at": s.signed_at.isoformat() if s.signed_at else None,
            "declined_at": s.declined_at.isoformat() if s.declined_at else None,
            "decline_reason": s.decline_reason, "ip_address": s.ip_address if s.status != "pending" else None,
        } for s in signers],
    }


# ----------------------------------------------------------------------------- invitations
def _invite(db: Session, req: SignatureRequest, signer: SignatureSigner, *, reminder: bool = False) -> str:
    """Issue a fresh link for ``signer`` (older links stop working), e-mail it if SMTP is set, notify members."""
    from app.services.notification_service import email_configured, notify

    raw, digest = _new_token()
    signer.token_hash = digest
    now = _now()
    if reminder:
        signer.last_reminder_at = now
    else:
        signer.notified_at = signer.notified_at or now
    url = sign_link(raw)
    creator = db.get(User, req.created_by)
    who = creator.full_name if creator else "Un utilisateur"
    if email_configured():
        from app.workers.celery_app import enqueue_email

        subject = f"{'Rappel : ' if reminder else ''}{who} vous demande de signer « {req.title} »"
        body = (f"Bonjour {signer.full_name},\n\n{who} vous demande de signer électroniquement le document "
                f"« {req.title} ».\n" + (f"\nMessage : {req.message}\n" if req.message else "")
                + f"\nConsulter et signer (lien personnel, valable jusqu'au {req.expires_at:%d/%m/%Y}) :\n{url}\n")
        enqueue_email(signer.email, subject, body, tenant_id=req.tenant_id)
    if signer.user_id:
        notify(db, req.tenant_id, [signer.user_id], kind="signature_requested",
               title=f"Signature demandée : {req.title}", body=f"{who} vous demande de signer ce document.",
               link="/signatures", data={"request_id": str(req.id)}, email=False)
    db.flush()
    return url


def create_request(db: Session, *, tenant_id: uuid.UUID, user: User, document_id: uuid.UUID, title: str | None,
                   message: str | None, signers: list[dict[str, Any]], sequential: bool, expires_in_days: int,
                   reminder_days: int, provider: str = "native") -> tuple[SignatureRequest, dict[str, str]]:
    from app.repositories.base import get_owned

    doc = get_owned(db, Document, tenant_id, document_id, label="Document")
    if doc.mime_type != "application/pdf":
        raise ValidationFailed("Only PDF documents can be sent for signature (convert the file to PDF first)",
                               code="signature_pdf_only")
    if db.scalar(select(SignatureRequest.id).where(SignatureRequest.tenant_id == tenant_id,
                                                   SignatureRequest.document_id == doc.id,
                                                   SignatureRequest.status == "pending")):
        raise Conflict("A signature request is already in progress for this document", code="signature_in_progress")
    if not signers:
        raise ValidationFailed("Add at least one signer", code="no_signer")
    if len(signers) > MAX_SIGNERS:
        raise ValidationFailed(f"At most {MAX_SIGNERS} signers", code="too_many_signers")

    resolved: list[tuple[uuid.UUID | None, str, str]] = []
    for item in signers:
        if item.get("user_id"):
            member = db.scalar(select(User).join(UserTenant, UserTenant.user_id == User.id).where(
                User.id == item["user_id"], UserTenant.tenant_id == tenant_id,
                UserTenant.status == MembershipStatus.active, User.is_active.is_(True)))
            if member is None:
                raise ValidationFailed("Unknown member", code="unknown_signer")
            resolved.append((member.id, member.email.lower(), member.full_name))
        else:
            email = (item.get("email") or "").strip().lower()
            name = (item.get("full_name") or "").strip()
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or not name:
                raise ValidationFailed("Each external signer needs a name and a valid e-mail", code="invalid_signer")
            resolved.append((None, email, name[:200]))
    emails = [e for _, e, _ in resolved]
    if len(set(emails)) != len(emails):
        raise ValidationFailed("The same signer appears twice", code="duplicate_signer")

    version = document_service.get_version(db, tenant_id, doc.id, doc.current_version)
    req = SignatureRequest(tenant_id=tenant_id, document_id=doc.id, version_number=version.version_number,
                           document_sha256=version.sha256, title=(title or doc.title)[:300],
                           message=(message or None) and message[:4000], sequential=sequential,
                           created_by=user.id, expires_at=_now() + timedelta(days=expires_in_days),
                           reminder_days=reminder_days)
    db.add(req)
    db.flush()
    rows = []
    for idx, (uid, email, name) in enumerate(resolved, start=1):
        row = SignatureSigner(tenant_id=tenant_id, request_id=req.id, position=idx if sequential else 1,
                              user_id=uid, email=email, full_name=name, token_hash=_new_token()[1])
        db.add(row)
        rows.append(row)
    db.flush()
    if provider == "docusign":
        from app.services import esign_docusign

        req.provider = "docusign"
        pdf = b"".join(get_storage(doc.storage_provider).iter_chunks(version.storage_path))
        req.provider_ref = esign_docusign.send_envelope(db, req, rows, pdf, file_name=version.file_name, page_count=doc.page_count)
        req.provider_status = "sent"
        db.flush()
        return req, {}  # DocuSign e-mails the signers itself
    links = {s.email: _invite(db, req, s) for s in _turn(rows, req)}
    return req, links


# ----------------------------------------------------------------------------- management
def _managed(db: Session, tenant_id: uuid.UUID, request_id: uuid.UUID, user_id: uuid.UUID,
             is_admin: bool) -> SignatureRequest:
    req = db.scalar(select(SignatureRequest).where(SignatureRequest.id == request_id,
                                                   SignatureRequest.tenant_id == tenant_id))
    if req is None:
        raise NotFound("Signature request not found")
    if req.created_by != user_id and not is_admin:
        raise Forbidden("Only the sender can manage this request")
    return req


def cancel(db: Session, tenant_id: uuid.UUID, request_id: uuid.UUID, user_id: uuid.UUID, is_admin: bool,
           reason: str | None) -> SignatureRequest:
    req = _managed(db, tenant_id, request_id, user_id, is_admin)
    if req.status != "pending":
        raise Conflict("This request is no longer in progress", code="signature_closed")
    if req.provider == "docusign" and req.provider_ref:
        from app.services import esign_docusign

        esign_docusign.void(db, req, reason)
    req.status = "cancelled"
    req.cancelled_reason = (reason or None) and reason[:2000]
    for s in signers_of(db, req):
        if s.status == "pending":
            s.token_hash = _new_token()[1]  # kill outstanding links
    db.flush()
    return req


def remind(db: Session, tenant_id: uuid.UUID, request_id: uuid.UUID, user_id: uuid.UUID,
           is_admin: bool) -> dict[str, str]:
    req = _managed(db, tenant_id, request_id, user_id, is_admin)
    if req.status != "pending":
        raise Conflict("This request is no longer in progress", code="signature_closed")
    return {s.email: _invite(db, req, s, reminder=True) for s in _turn(signers_of(db, req), req)}


def signer_link(db: Session, tenant_id: uuid.UUID, request_id: uuid.UUID, signer_id: uuid.UUID,
                user_id: uuid.UUID, is_admin: bool) -> str:
    """A fresh personal link — for the sender (to pass it on) or for a member signing from the app."""
    req = db.scalar(select(SignatureRequest).where(SignatureRequest.id == request_id,
                                                   SignatureRequest.tenant_id == tenant_id))
    signer = db.get(SignatureSigner, signer_id)
    if req is None or signer is None or signer.request_id != req.id:
        raise NotFound("Signer not found")
    if user_id not in (req.created_by, signer.user_id) and not is_admin:
        raise Forbidden("Not allowed")
    if req.status != "pending" or signer.status != "pending":
        raise Conflict("Nothing left to sign", code="signature_closed")
    if signer not in _turn(signers_of(db, req), req):
        raise Conflict("Waiting for the previous signers", code="signature_not_your_turn")
    raw, digest = _new_token()
    signer.token_hash = digest
    signer.notified_at = signer.notified_at or _now()
    db.flush()
    return sign_link(raw)


# ----------------------------------------------------------------------------- signer side (public)
def resolve(db: Session, raw: str) -> tuple[SignatureRequest, SignatureSigner]:
    """Platform session: find the signer by token. Raises for unknown, closed or expired links."""
    signer = db.scalar(select(SignatureSigner).where(SignatureSigner.token_hash == _hash(raw)))
    if signer is None:
        raise NotFound("This signature link is invalid or has been replaced by a newer one")
    req = db.get(SignatureRequest, signer.request_id)
    return req, signer


def check_open(db: Session, req: SignatureRequest, signer: SignatureSigner, *, for_action: bool) -> None:
    if req.status == "pending" and req.expires_at <= _now():
        req.status = "expired"
        db.flush()
    if not for_action:
        return
    if req.status != "pending":
        raise SignatureGone(f"This signature request is {req.status}")
    if signer.status != "pending":
        raise SignatureGone("You have already answered this request")
    if signer not in _turn(signers_of(db, req), req):
        raise Conflict("Waiting for the previous signers", code="signature_not_your_turn")


def public_view(db: Session, req: SignatureRequest, signer: SignatureSigner) -> dict[str, Any]:
    check_open(db, req, signer, for_action=False)
    if signer.viewed_at is None and req.status == "pending":
        signer.viewed_at = _now()
        db.flush()
    signers = signers_of(db, req)
    turn = _turn(signers, req) if req.status == "pending" else []
    doc = db.get(Document, req.document_id)
    creator = db.get(User, req.created_by)
    return {
        "title": req.title, "message": req.message, "status": req.status,
        "document_title": doc.title if doc else req.title, "file_name": f"{(doc.title if doc else 'document')}.pdf",
        "requested_by": creator.full_name if creator else None, "expires_at": req.expires_at.isoformat(),
        "document_sha256": req.document_sha256, "consent_text": CONSENT_TEXT,
        "signer": {"full_name": signer.full_name, "email": signer.email, "status": signer.status,
                   "signed_at": signer.signed_at.isoformat() if signer.signed_at else None},
        "my_turn": signer in turn,
        "progress": [{"full_name": s.full_name, "status": s.status, "is_me": s.id == signer.id} for s in signers],
    }


def _decode_image(data_url: str | None) -> str | None:
    if not data_url:
        return None
    m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", data_url.strip())
    if not m:
        raise ValidationFailed("The drawn signature must be a PNG image", code="invalid_signature_image")
    try:
        raw = base64.b64decode(m.group(1), validate=True)
    except binascii.Error as exc:
        raise ValidationFailed("Invalid signature image", code="invalid_signature_image") from exc
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValidationFailed("The drawn signature is too large", code="invalid_signature_image")
    from PIL import Image

    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.verify()
            if im.format != "PNG" or im.width > 2000 or im.height > 1000:
                raise ValueError("bad png")
    except Exception as exc:  # noqa: BLE001
        raise ValidationFailed("Invalid signature image", code="invalid_signature_image") from exc
    return f"data:image/png;base64,{base64.b64encode(raw).decode()}"


def _stored_sha256(doc: Document, version: Any) -> str:
    digest = hashlib.sha256()
    for chunk in get_storage(doc.storage_provider).iter_chunks(version.storage_path):
        digest.update(chunk)
    return digest.hexdigest()


def sign(db: Session, req: SignatureRequest, signer: SignatureSigner, *, typed_name: str, consent: bool,
         image: str | None, ip: str | None, user_agent: str | None) -> dict[str, Any]:
    check_open(db, req, signer, for_action=True)
    if not consent:
        raise ValidationFailed("You must accept the consent statement", code="consent_required")
    typed = re.sub(r"\s+", " ", typed_name or "").strip()
    if len(typed) < 2:
        raise ValidationFailed("Type your full name to sign", code="name_required")
    picture = _decode_image(image)
    doc = db.get(Document, req.document_id)
    version = document_service.get_version(db, req.tenant_id, req.document_id, req.version_number)
    actual = _stored_sha256(doc, version)
    if actual != req.document_sha256:  # storage tampering: never sign something else than what was sent
        raise Conflict("The document no longer matches the version sent for signature", code="signature_integrity")
    now = _now()
    signer.status = "signed"
    signer.signed_at = now
    signer.typed_name = typed[:200]
    signer.signature_image = picture
    signer.consent_text = CONSENT_TEXT
    signer.signed_document_sha256 = actual
    signer.ip_address = (ip or "")[:64] or None
    signer.user_agent = (user_agent or "")[:300] or None
    signer.token_hash = _new_token()[1]  # single use
    db.flush()
    _after_answer(db, req, signer, "signed")
    return {"status": req.status}


def decline(db: Session, req: SignatureRequest, signer: SignatureSigner, *, reason: str, ip: str | None,
            user_agent: str | None) -> dict[str, Any]:
    check_open(db, req, signer, for_action=True)
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ValidationFailed("Please give a reason", code="reason_required")
    signer.status = "declined"
    signer.declined_at = _now()
    signer.decline_reason = reason[:2000]
    signer.ip_address = (ip or "")[:64] or None
    signer.user_agent = (user_agent or "")[:300] or None
    signer.token_hash = _new_token()[1]
    req.status = "declined"
    db.flush()
    _after_answer(db, req, signer, "declined")
    return {"status": req.status}


def _after_answer(db: Session, req: SignatureRequest, signer: SignatureSigner, outcome: str) -> None:
    from app.services.audit_service import record
    from app.services.notification_service import notify

    record(db, tenant_id=req.tenant_id, actor_user_id=signer.user_id, actor_email=signer.email,
           action=f"signature.{outcome}",
           resource_type="document", resource_id=req.document_id,
           details={"request_id": str(req.id), "signer": signer.email, "ip": signer.ip_address},
           ip_address=signer.ip_address, user_agent=signer.user_agent)
    if outcome == "declined":
        notify(db, req.tenant_id, [req.created_by], kind="signature_declined",
               title=f"Signature refusée : {req.title}", body=f"{signer.full_name} a refusé de signer : {signer.decline_reason}",
               link=f"/documents/{req.document_id}")
        return
    signers = signers_of(db, req)
    if all(s.status == "signed" for s in signers):
        finalize(db, req, signers)
        notify(db, req.tenant_id, [req.created_by, *[s.user_id for s in signers if s.user_id]],
               kind="signature_completed", title=f"Document signé : {req.title}",
               body="Tous les signataires ont signé. La version signée avec son certificat a été ajoutée au document.",
               link=f"/documents/{req.document_id}")
        return
    notify(db, req.tenant_id, [req.created_by], kind="signature_progress",
           title=f"{signer.full_name} a signé « {req.title} »",
           body=f"{sum(1 for s in signers if s.status == 'signed')}/{len(signers)} signatures.",
           link=f"/documents/{req.document_id}", email=False)
    if req.sequential:
        for nxt in _turn(signers, req):
            if nxt.notified_at is None:
                _invite(db, req, nxt)


# ----------------------------------------------------------------------------- signed PDF
def _fmt(dt: datetime | None) -> str:
    return dt.astimezone(UTC).strftime("%d/%m/%Y %H:%M:%S UTC") if dt else "—"


def build_signed_pdf(source: bytes, req: SignatureRequest, signers: list[SignatureSigner], *, doc_title: str,
                     sender: str) -> bytes:
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    ref = str(req.id).split("-")[0].upper()
    reader = PdfReader(io.BytesIO(source))
    writer = PdfWriter()
    total = len(reader.pages)
    for idx, page in enumerate(reader.pages, start=1):
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(w, h))
        c.setFont("Helvetica", 6.5)
        c.setFillColor(colors.HexColor("#475569"))
        c.drawString(8 * mm, 5 * mm, f"Signé électroniquement via Doctasens AI · Réf. {ref} · "
                                     f"Empreinte SHA-256 de l'original : {req.document_sha256[:16]}… · Page {idx}/{total}")
        c.save()
        page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])
        writer.add_page(page)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    y = H - 22 * mm

    def line(text: str, size: float = 9, bold: bool = False, color: str = "#0f172a", dy: float = 5.2) -> None:
        nonlocal y
        if y < 25 * mm:
            c.showPage()
            y = H - 22 * mm
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.setFillColor(colors.HexColor(color))
        c.drawString(18 * mm, y, text[: 120 if size >= 8 else 170])
        y -= dy * mm

    c.setFillColor(colors.HexColor("#1d4ed8"))
    c.rect(0, H - 8 * mm, W, 8 * mm, stroke=0, fill=1)
    line("Certificat de signature électronique", 16, True, dy=8)
    line(f"Document : {doc_title}", 10, True)
    line(f"Demande : {req.title}  ·  Référence {req.id}")
    line(f"Envoyée par {sender} le {_fmt(req.created_at)}  ·  Terminée le {_fmt(req.completed_at)}")
    line(f"Version présentée : v{req.version_number}  ·  Mode : {'séquentiel' if req.sequential else 'parallèle'}")
    line(f"Empreinte SHA-256 du fichier présenté : {req.document_sha256}", 8, color="#334155", dy=8)

    for s in signers:
        if y < 70 * mm:
            c.showPage()
            y = H - 22 * mm
        top = y + 4 * mm
        c.setStrokeColor(colors.HexColor("#cbd5e1"))
        c.roundRect(15 * mm, top - 44 * mm, W - 30 * mm, 44 * mm, 3 * mm, stroke=1, fill=0)
        line(f"{s.full_name}  <{s.email}>  —  {'membre' if s.user_id else 'externe'}", 10, True)
        line(f"Signé le {_fmt(s.signed_at)}  ·  Nom saisi : {s.typed_name or '—'}")
        line(f"Adresse IP : {s.ip_address or '—'}  ·  Lien e-mail envoyé le {_fmt(s.notified_at)}  ·  Consulté le {_fmt(s.viewed_at)}", 8)
        line(f"Navigateur : {(s.user_agent or '—')[:105]}", 7, color="#475569")
        line(f"Empreinte vérifiée au moment de la signature : {s.signed_document_sha256 or '—'}", 7, color="#475569")
        if s.signature_image:
            try:
                img = ImageReader(io.BytesIO(base64.b64decode(s.signature_image.split(",", 1)[1])))
                iw, ih = img.getSize()
                bw, bh = 60 * mm, 16 * mm
                scale = min(bw / iw, bh / ih)
                c.drawImage(img, W - 20 * mm - iw * scale, top - 42 * mm, iw * scale, ih * scale, mask="auto")
            except Exception:  # noqa: BLE001 — a broken picture must not block the certificate
                log.warning("signature.image_unreadable", request_id=str(req.id))
        else:
            c.setFont("Helvetica-Oblique", 14)
            c.setFillColor(colors.HexColor("#1e3a8a"))
            c.drawRightString(W - 22 * mm, top - 36 * mm, s.typed_name or s.full_name)
        y = top - 50 * mm

    line("Déclaration acceptée par chaque signataire :", 8, True, dy=4.5)
    for chunk in re.findall(r".{1,115}(?:\s|$)", CONSENT_TEXT):
        line(chunk.strip(), 7.5, color="#334155", dy=4)
    y -= 3 * mm
    for note in ("Niveau : signature électronique simple (règlement eIDAS, art. 3.10). Chaque signataire a été identifié par un lien",
                 "personnel envoyé à son adresse e-mail. L'original et ce fichier signé sont conservés dans Doctasens AI avec leur empreinte.",
                 "Pour vérifier l'intégrité : comparez l'empreinte SHA-256 ci-dessus avec celle de la version présentée dans Doctasens AI."):
        line(note, 7, color="#64748b", dy=3.8)
    c.save()
    for page in PdfReader(io.BytesIO(buf.getvalue())).pages:
        writer.add_page(page)
    writer.add_metadata({"/Title": doc_title, "/Producer": "Doctasens AI", "/DocuMindSignatureRequest": str(req.id)})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def finalize(db: Session, req: SignatureRequest, signers: list[SignatureSigner]) -> None:
    from app.services.event_rules import dispatch

    doc = db.get(Document, req.document_id)
    version = document_service.get_version(db, req.tenant_id, doc.id, req.version_number)
    source = b"".join(get_storage(doc.storage_provider).iter_chunks(version.storage_path))
    req.completed_at = _now()
    sender = db.get(User, req.created_by)
    data = build_signed_pdf(source, req, signers, doc_title=doc.title, sender=sender.full_name if sender else "—")
    base = re.sub(r"\.pdf$", "", version.file_name, flags=re.I)
    with tempfile.TemporaryDirectory(prefix="documind-sign-") as tmp:
        path = Path(tmp) / "signed.pdf"
        path.write_bytes(data)
        author = doc.checked_out_by or req.created_by  # a check-out must not block the signed version
        with path.open("rb") as fh:
            document_service.add_version(db, tenant_id=req.tenant_id, user_id=author, document_id=doc.id, stream=fh,
                                         filename=f"{base} - signé.pdf",
                                         comment=f"Version signée électroniquement ({len(signers)} signataire(s))",
                                         change_reason="signature")
    db.refresh(doc)
    req.status = "completed"
    req.signed_version_number = doc.current_version
    req.signed_sha256 = hashlib.sha256(data).hexdigest()
    db.flush()
    dispatch(db, req.tenant_id, "document.signed", doc)
    # The caller queues text extraction / indexing of the signed version once this transaction is committed.


def finalize_external(db: Session, req: SignatureRequest, signers: list[SignatureSigner], data: bytes, *, provider: str) -> None:
    """The provider returned the signed PDF (with its own certificate): store it as the new version."""
    from app.services.event_rules import dispatch

    doc = db.get(Document, req.document_id)
    version = document_service.get_version(db, req.tenant_id, doc.id, req.version_number)
    base = re.sub(r"\.pdf$", "", version.file_name, flags=re.I)
    req.completed_at = _now()
    with tempfile.TemporaryDirectory(prefix="documind-sign-") as tmp:
        path = Path(tmp) / "signed.pdf"
        path.write_bytes(data)
        with path.open("rb") as fh:
            document_service.add_version(db, tenant_id=req.tenant_id, user_id=doc.checked_out_by or req.created_by, document_id=doc.id,
                                         stream=fh, filename=f"{base} - signé.pdf", change_reason="signature",
                                         comment=f"Version signée via {provider} ({len(signers)} signataire(s))")
    db.refresh(doc)
    req.status = "completed"
    req.signed_version_number = doc.current_version
    req.signed_sha256 = hashlib.sha256(data).hexdigest()
    db.flush()
    dispatch(db, req.tenant_id, "document.signed", doc)


# ----------------------------------------------------------------------------- periodic sweep
def sweep(db: Session) -> dict[str, int]:
    """Expire overdue requests and send automatic reminders (platform session, all tenants)."""
    from app.services.notification_service import email_configured

    now = _now()
    expired = reminded = 0
    synced = 0
    for req in db.scalars(select(SignatureRequest).where(SignatureRequest.status == "pending")):
        if req.provider == "docusign":  # DocuSign handles reminders and expiry: read the envelope's progress
            from app.services import esign_docusign

            try:
                with db.begin_nested():
                    if esign_docusign.sync(db, req):
                        synced += 1
            except Exception as exc:  # noqa: BLE001 — one unreachable envelope must not stop the sweep
                log.warning("docusign_sync_failed", request_id=str(req.id), error=str(exc)[:200])
            continue
        if req.expires_at <= now:
            req.status = "expired"
            expired += 1
            continue
        if not req.reminder_days or not email_configured():
            continue
        for s in _turn(signers_of(db, req), req):
            last = s.last_reminder_at or s.notified_at
            if last and last <= now - timedelta(days=req.reminder_days):
                _invite(db, req, s, reminder=True)
                reminded += 1
    db.flush()
    return {"expired": expired, "reminded": reminded, "docusign_updated": synced}
