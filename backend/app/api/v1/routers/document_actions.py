"""Document actions: information requests to a colleague, sending by e-mail (attachment or external link),
and the organisation's follow-up rule for rejected / on-hold documents."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, Forbidden, ValidationFailed
from app.database.session import get_db
from app.models import Document, DocumentRequest, Tenant, TenantSetting, User, UserTenant, WorkflowInstance
from app.models.workflow import InstanceStatus
from app.repositories.base import get_owned
from app.security import doc_access
from app.security.context import Principal, require
from app.services import document_service, share_service
from app.services.notification_service import email_configured, notify

router = APIRouter(tags=["Document actions"])
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024


# ------------------------------------------------------------------ information requests
class RequestIn(BaseModel):
    to_user_id: uuid.UUID
    kind: Literal["info", "request"] = "request"  # info = for your information; request = I need (more) information
    message: str = Field(min_length=3, max_length=4000)
    due_in_days: int | None = Field(default=None, ge=1, le=60)


class ReplyIn(BaseModel):
    response: str = Field(min_length=1, max_length=4000)


def _req_out(r: DocumentRequest, names: dict[uuid.UUID, str], titles: dict[uuid.UUID, str], me: uuid.UUID) -> dict[str, Any]:
    return {"id": str(r.id), "document_id": str(r.document_id), "document_title": titles.get(r.document_id),
            "kind": r.kind, "message": r.message, "status": r.status, "response": r.response,
            "from_name": names.get(r.from_user_id), "to_name": names.get(r.to_user_id),
            "incoming": r.to_user_id == me, "due_at": r.due_at, "answered_at": r.answered_at, "created_at": r.created_at}


def _decorate(db: Session, rows: list[DocumentRequest], me: uuid.UUID) -> list[dict[str, Any]]:
    uids = {u for r in rows for u in (r.from_user_id, r.to_user_id)}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(uids))).all()) if uids else {}
    dids = {r.document_id for r in rows}
    titles = dict(db.execute(select(Document.id, Document.title).where(Document.id.in_(dids))).all()) if dids else {}
    return [_req_out(r, names, titles, me) for r in rows]


@router.post("/documents/{document_id}/requests", status_code=201)
def send_request(document_id: uuid.UUID, body: RequestIn, p: Principal = Depends(require("document:read")),
                 db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    if body.to_user_id == p.user.id:
        raise ValidationFailed("Choose someone else")
    if not db.scalar(select(UserTenant.id).where(UserTenant.tenant_id == p.tenant_id, UserTenant.user_id == body.to_user_id)):
        raise ValidationFailed("This person is not a member of the organisation")
    scope = doc_access.compute(db, p.tenant_id, body.to_user_id)
    if scope is not None and not (doc.document_type_id in scope.type_ids if doc.document_type_id else scope.unclassified):
        raise ValidationFailed("This person is not allowed to see this type of document", code="recipient_no_access")
    r = DocumentRequest(tenant_id=p.tenant_id, document_id=doc.id, from_user_id=p.user.id, to_user_id=body.to_user_id,
                        kind=body.kind, message=body.message.strip(), status="open" if body.kind == "request" else "closed",
                        due_at=datetime.now(UTC) + timedelta(days=body.due_in_days) if body.due_in_days else None)
    db.add(r)
    db.flush()
    title = (f"{p.user.full_name} vous demande des informations sur « {doc.title} »" if body.kind == "request"
             else f"{p.user.full_name} vous transmet « {doc.title} » pour information")
    notify(db, p.tenant_id, [body.to_user_id], kind="document_request", title=title, body=body.message[:500],
           link=f"/documents/{doc.id}?tab=requests")
    p.audit(db, f"document.{'info_requested' if body.kind == 'request' else 'sent_for_info'}", resource_type="document",
            resource_id=doc.id, details={"to": str(body.to_user_id)})
    db.commit()
    return _decorate(db, [r], p.user.id)[0]


@router.get("/documents/{document_id}/requests")
def document_requests(document_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                      db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    doc = get_owned(db, Document, p.tenant_id, document_id, label="Document")
    rows = list(db.scalars(select(DocumentRequest).where(DocumentRequest.document_id == doc.id)
                           .order_by(DocumentRequest.created_at.desc())))
    return _decorate(db, rows, p.user.id)


@router.get("/requests")
def my_requests(box: Literal["inbox", "outbox"] = "inbox", status: Literal["open", "all"] = "open",
                p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    col = DocumentRequest.to_user_id if box == "inbox" else DocumentRequest.from_user_id
    stmt = select(DocumentRequest).where(DocumentRequest.tenant_id == p.tenant_id, col == p.user.id)
    if status == "open":
        stmt = stmt.where(DocumentRequest.status == "open") if box == "inbox" else \
            stmt.where(DocumentRequest.status.in_(["open", "answered"]))
    return _decorate(db, list(db.scalars(stmt.order_by(DocumentRequest.created_at.desc()).limit(200))), p.user.id)


@router.post("/requests/{request_id}/reply")
def reply(request_id: uuid.UUID, body: ReplyIn, p: Principal = Depends(require("document:read")),
          db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = get_owned(db, DocumentRequest, p.tenant_id, request_id, label="Request")
    if r.to_user_id != p.user.id:
        raise Forbidden("Only the recipient can answer")
    if r.status != "open":
        raise Conflict("This request is already answered or closed")
    r.response, r.status, r.answered_at = body.response.strip(), "answered", datetime.now(UTC)
    doc = db.get(Document, r.document_id)
    notify(db, p.tenant_id, [r.from_user_id], kind="document_request",
           title=f"{p.user.full_name} a répondu à votre demande sur « {doc.title if doc else 'document'} »",
           body=body.response[:500], link=f"/documents/{r.document_id}?tab=requests")
    p.audit(db, "document.info_answered", resource_type="document", resource_id=r.document_id)
    db.commit()
    return _decorate(db, [r], p.user.id)[0]


@router.post("/requests/{request_id}/close")
def close_request(request_id: uuid.UUID, p: Principal = Depends(require("document:read")),
                  db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    r = get_owned(db, DocumentRequest, p.tenant_id, request_id, label="Request")
    if p.user.id not in (r.from_user_id, r.to_user_id):
        raise Forbidden("Not your request")
    r.status = "closed"
    db.commit()
    return _decorate(db, [r], p.user.id)[0]


# ------------------------------------------------------------------ send by e-mail
def _render(template: str, ctx: dict[str, str]) -> str:
    return re.sub(r"\{([a-z_.]+)\}", lambda m: ctx.get(m.group(1), m.group(0)), template)


def _current_template(db: Session, doc: Document) -> tuple[dict[str, str] | None, str | None, str | None]:
    inst = db.scalar(select(WorkflowInstance).where(WorkflowInstance.document_id == doc.id,
                                                    WorkflowInstance.status == InstanceStatus.running)
                     .order_by(WorkflowInstance.created_at.desc()).limit(1))
    if inst is None:
        return None, None, None
    if inst.kind == "state_machine":
        state = next((s for s in inst.states if s["key"] == inst.current_state), {})
        return state.get("mail_template"), inst.definition_name, state.get("name")
    step = inst.steps[inst.current_step] if inst.current_step < len(inst.steps) else {}
    return step.get("mail_template"), inst.definition_name, step.get("name")


@router.get("/documents/mail-draft")
def mail_draft(ids: str = Query(..., max_length=4000), p: Principal = Depends(require("document:read")),
               db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    doc_ids = [uuid.UUID(i) for i in ids.split(",") if i.strip()][:50]
    docs = [get_owned(db, Document, p.tenant_id, i, label="Document") for i in doc_ids]
    if not docs:
        raise ValidationFailed("Select at least one document")
    org = db.get(Tenant, p.tenant_id)
    first = docs[0]
    meta = {f"meta.{m['technical_name']}": str(m.get("display_value") or m.get("value") or "")
            for m in document_service.metadata_view(db, first)} if len(docs) == 1 else {}
    template, workflow, step = _current_template(db, first) if len(docs) == 1 else (None, None, None)
    ctx = {"title": first.title, "count": str(len(docs)), "sender": p.user.full_name, "organisation": org.name if org else "",
           "document_type": first.document_type.name if first.document_type else "", "binder": first.binder or "",
           "workflow": workflow or "", "step": step or "", "reason": first.status_reason or "", **meta}
    if template:
        subject, body = _render(template["subject"], ctx), _render(template["body"], ctx)
    elif len(docs) == 1:
        subject = f"{first.title}" + (f" — {step}" if step else "")
        body = (f"Bonjour,\n\nVeuillez trouver le document « {first.title} »"
                + (f" ({ctx['document_type']})" if ctx["document_type"] else "")
                + (f", actuellement à l'étape « {step} » du circuit « {workflow} »" if step else "")
                + f".\n\nCordialement,\n{p.user.full_name}\n{ctx['organisation']}")
    else:
        subject = f"{len(docs)} documents — {ctx['organisation']}"
        body = ("Bonjour,\n\nVeuillez trouver les documents suivants :\n" + "\n".join(f"• {d.title}" for d in docs)
                + f"\n\nCordialement,\n{p.user.full_name}\n{ctx['organisation']}")
    total = sum(d.file_size for d in docs)
    return {"subject": subject, "body": body, "workflow": workflow, "step": step, "from_template": bool(template),
            "documents": [{"id": str(d.id), "title": d.title, "file_size": d.file_size} for d in docs],
            "total_size": total, "attachment_allowed": p.can("document:download") and total <= MAX_ATTACHMENT_BYTES,
            "attachment_limit": MAX_ATTACHMENT_BYTES, "link_allowed": p.can("document:share"),
            "smtp_configured": email_configured()}


class MailIn(BaseModel):
    document_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    to: list[str] = Field(min_length=1, max_length=20)
    cc: list[str] = Field(default_factory=list, max_length=20)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10_000)
    mode: Literal["attachment", "link"] = "attachment"
    expires_in_days: int = Field(default=14, ge=1, le=365)
    allow_download: bool = True

    @field_validator("to", "cc")
    @classmethod
    def _emails(cls, v: list[str]) -> list[str]:
        out = [e.strip().lower() for e in v if e.strip()]
        bad = [e for e in out if not EMAIL.match(e)]
        if bad:
            raise ValueError(f"invalid e-mail address: {bad[0]}")
        return list(dict.fromkeys(out))


@router.post("/documents/send-mail")
def send_mail(body: MailIn, p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    docs = [get_owned(db, Document, p.tenant_id, i, label="Document") for i in dict.fromkeys(body.document_ids)]
    links: list[dict[str, str]] = []
    if body.mode == "attachment":
        if not p.can("document:download"):
            raise Forbidden("You are not allowed to send files: share a link instead")
        if sum(d.file_size for d in docs) > MAX_ATTACHMENT_BYTES:
            raise ValidationFailed("Attachments exceed 20 MB: send a link instead", code="attachments_too_large")
        if not email_configured():
            raise Conflict("E-mail sending is not configured (SMTP) on this platform", code="email_not_configured")
        from app.workers.celery_app import send_documents_mail_task

        send_documents_mail_task.apply_async(args=[str(p.tenant_id), [str(d.id) for d in docs], body.to, body.cc,
                                                   body.subject, body.body, p.user.email], queue="documents")
    else:
        if not p.can("document:share"):
            raise Forbidden("You are not allowed to share documents externally")
        from app.workers.celery_app import enqueue_email

        for rcpt in [*body.to, *body.cc]:
            share, token = share_service.create(
                db, tenant_id=p.tenant_id, user=p.user, recipient_email=rcpt, recipient_name=None, message=body.subject,
                document_ids=[d.id for d in docs], filter_=None, expires_in_days=body.expires_in_days,
                allow_download=body.allow_download, password=None, send_invitation=False)
            link = share_service.share_link(token)
            links.append({"email": rcpt, "link": link})
            if email_configured():
                enqueue_email(rcpt, body.subject, f"{body.body}\n\nAccès sécurisé : {link}\n"
                                                  f"Ce lien expire le {share.expires_at:%d/%m/%Y}.", tenant_id=p.tenant_id)
    for d in docs:
        p.audit(db, "document.mailed", resource_type="document", resource_id=d.id,
                details={"to": body.to, "cc": body.cc, "mode": body.mode, "subject": body.subject})
    db.commit()
    return {"sent": email_configured(), "mode": body.mode, "recipients": len(body.to) + len(body.cc),
            "links": links, "email_status": "queued" if email_configured() else "not_configured"}


# ------------------------------------------------------------------ follow-up rule
class FollowUpIn(BaseModel):
    enabled: bool = True
    rejected_days: int = Field(default=3, ge=1, le=90)
    on_hold_days: int = Field(default=2, ge=1, le=90)
    repeat_days: int = Field(default=3, ge=0, le=90)
    max_reminders: int = Field(default=5, ge=1, le=50)
    notify: list[Literal["owner", "reason_author"]] = Field(default_factory=lambda: ["owner", "reason_author"])
    escalate_to_admins: bool = True


@router.get("/documents/follow-up-rule")
def get_follow_up(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return document_service.follow_up_rule(db, p.tenant_id)


@router.put("/documents/follow-up-rule")
def put_follow_up(body: FollowUpIn, p: Principal = Depends(require("tenant_settings:administer")),
                  db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == p.tenant_id, TenantSetting.key == "documents.follow_up"))
    if row is None:
        row = TenantSetting(tenant_id=p.tenant_id, key="documents.follow_up", value=body.model_dump())
        db.add(row)
    else:
        row.value = body.model_dump()
    p.audit(db, "settings.follow_up_updated", resource_type="settings", resource_id="documents.follow_up", details=body.model_dump())
    db.commit()
    return document_service.follow_up_rule(db, p.tenant_id)
