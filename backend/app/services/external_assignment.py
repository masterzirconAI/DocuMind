"""Assigning documents to someone outside the platform.

A member sends one or more documents to an external person (client, supplier, auditor…) for validation, review or
information. The person receives a personal link valid for a limited time: they read the documents (protected copy when
the type is protected), add comments, and give their answer. When the assignment is tied to a step of a running
workflow, the answer passes the transition chosen by the sender (« si validé » / « si refusé ») in the sender's name,
with the external person's name and comment in the history.

External assignments follow the same keys as external sharing: the module enabled by the Pilot, a seat for the user when
the module is sold per user, and the administrator's switch. The details live in ``Assignment.ai_result["external"]``
(no schema change): name, e-mail, token hash, expiry, chosen transitions, comments and access log.
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import get_settings
from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.models import Assignment, Document, WorkflowInstance
from app.models.workflow import InstanceStatus

MAX_COMMENTS = 200


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def link(token: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}/a/{token}"


def _instance(db: Session, tenant_id: uuid.UUID, document_id: str) -> WorkflowInstance | None:
    return db.scalar(select(WorkflowInstance).where(WorkflowInstance.tenant_id == tenant_id,
                                                    WorkflowInstance.document_id == uuid.UUID(document_id),
                                                    WorkflowInstance.status == InstanceStatus.running,
                                                    WorkflowInstance.kind == "state_machine"))


def prepare(db: Session, principal: Any, a: Assignment, body: dict[str, Any]) -> str:
    """Fill an external assignment being created; returns the link token (shown once)."""
    from app.services import share_service
    from app.services.license_service import check_module
    from app.services.user_admin_service import holds_licence
    from app.services.workflow_service import available_transitions

    check_module(db, principal.tenant_id, "sharing")
    if not holds_licence(db, principal.tenant_id, principal.user.id, "sharing"):
        raise Forbidden("Vous n'avez pas de licence pour le partage externe", code="no_licence")
    if not share_service.external_enabled(db, principal.tenant_id):
        raise ValidationFailed("Le partage externe n'est pas activé par l'administrateur de l'organisation", code="sharing_disabled")
    if "document:share" not in principal.permissions:
        raise Forbidden("Vous n'avez pas le droit de partager des documents à l'extérieur")
    email = str(body.get("external_email") or "").strip().lower()
    name = str(body.get("external_name") or "").strip()[:200]
    if "@" not in email or not name:
        raise ValidationFailed("Indiquez le nom et l'adresse e-mail de la personne externe")
    days = max(1, min(int(body.get("expires_in_days") or 14), 90))
    ext: dict[str, Any] = {"email": email[:254], "name": name, "expires_at": (datetime.now(UTC) + timedelta(days=days)).isoformat(),
                           "comments": [], "log": [], "approve_transition": None, "reject_transition": None, "instance_id": None}
    if body.get("approve_transition") or body.get("reject_transition"):
        if len(a.document_ids) != 1:
            raise ValidationFailed("Une étape de workflow se confie pour un seul document")
        inst = _instance(db, principal.tenant_id, a.document_ids[0])
        if inst is None:
            raise ValidationFailed("Ce document n'a pas de workflow à états en cours")
        mine = {t["key"]: t for t in available_transitions(db, inst, principal.user.id)}
        for k in ("approve_transition", "reject_transition"):
            key = body.get(k)
            if key and key not in mine:
                raise ValidationFailed("Vous ne pouvez confier que des transitions que vous avez le droit de passer")
            ext[k] = key or None
        ext["instance_id"] = str(inst.id)
        ext["state"] = inst.current_state
        if a.purpose != "validation":
            raise ValidationFailed("Une étape de workflow se confie avec l'objet « validation »")
    token = secrets.token_urlsafe(32)
    ext["token_hash"] = token_hash(token)
    a.ai_result = {"external": ext}
    a.assignee_agent = None
    return token


def send_invitation(a: Assignment, token: str, sender_name: str, organisation: str | None) -> bool:
    from app.services.notification_service import email_configured

    if not email_configured():
        return False
    from app.workers.celery_app import enqueue_email

    ext = a.ai_result["external"]
    body = (f"Bonjour {ext['name']},\n\n{sender_name}{f' ({organisation})' if organisation else ''} vous confie "
            f"{len(a.document_ids)} document(s) pour {'validation' if a.purpose == 'validation' else 'revue' if a.purpose == 'review' else 'information'}."
            + (f"\n\nMessage : {a.instructions}" if a.instructions else "")
            + f"\n\nOuvrir : {link(token)}\nCe lien personnel expire le {ext['expires_at'][:10]}.")
    enqueue_email(ext["email"], f"{sender_name} vous confie des documents", body, tenant_id=a.tenant_id)
    return True


# ------------------------------------------------------------------------------------------------ public side
def resolve(db: Session, token: str) -> Assignment:
    """Platform session (bypass RLS): the tenant is not known yet."""
    from app.services import share_service
    from app.services.license_service import module_enabled

    h = token_hash(token)
    a = db.scalar(select(Assignment).where(Assignment.assignee_kind == "external",
                                           Assignment.ai_result["external"]["token_hash"].astext == h))
    if a is None:
        raise NotFound("Ce lien n'est pas valable")
    ext = a.ai_result["external"]
    if datetime.fromisoformat(ext["expires_at"]) <= datetime.now(UTC) or a.status == "cancelled":
        raise NotFound("Ce lien a expiré")
    if not module_enabled(db, a.tenant_id, "sharing") or not share_service.external_enabled(db, a.tenant_id):
        raise Forbidden("Le partage externe est suspendu par l'organisation", code="share_paused")
    return a


def _log(a: Assignment, action: str, ip: str | None, extra: dict[str, Any] | None = None) -> None:
    ext = a.ai_result["external"]
    ext["log"] = (ext.get("log") or [])[-200:] + [{"at": datetime.now(UTC).isoformat(timespec="seconds"), "action": action, "ip": ip, **(extra or {})}]
    flag_modified(a, "ai_result")


def view(db: Session, a: Assignment, ip: str | None) -> dict[str, Any]:
    from app.models import Tenant, User
    from app.services.workflow_service import _state

    ext = a.ai_result["external"]
    org = db.get(Tenant, a.tenant_id)
    sender = db.get(User, a.created_by) if a.created_by else None
    docs = db.scalars(select(Document).where(Document.id.in_([uuid.UUID(x) for x in a.document_ids]), Document.deleted_at.is_(None))).all()
    step = None
    if ext.get("instance_id"):
        inst = db.get(WorkflowInstance, uuid.UUID(ext["instance_id"]))
        if inst is not None:
            step = {"state": _state(inst, inst.current_state)["name"], "still_current": inst.status == InstanceStatus.running and inst.current_state == ext.get("state"),
                    "approve": next((t["name"] for t in inst.transitions if t["key"] == ext.get("approve_transition")), None),
                    "reject": next((t["name"] for t in inst.transitions if t["key"] == ext.get("reject_transition")), None)}
    _log(a, "open", ip)
    from app.services.assignment_service import DECISIONS, PURPOSES

    return {"organisation": org.name if org else None, "sender": sender.full_name if sender else None, "recipient_name": ext["name"],
            "purpose": a.purpose, "purpose_label": PURPOSES.get(a.purpose, a.purpose), "instructions": a.instructions, "due_at": a.due_at,
            "status": a.status, "decision": a.decision, "comment": a.comment, "decisions": sorted(DECISIONS.get(a.purpose, [])),
            "expires_at": ext["expires_at"], "workflow_step": step, "comments": ext.get("comments") or [],
            "documents": [{"id": str(d.id), "title": d.title, "file_name": d.file_name, "mime_type": d.mime_type, "page_count": d.page_count,
                           "document_type": d.document_type.name if d.document_type else None} for d in docs]}


def comment(db: Session, a: Assignment, text: str, ip: str | None) -> dict[str, Any]:
    from app.services import notification_service

    text = (text or "").strip()
    if not text:
        raise ValidationFailed("Écrivez votre commentaire")
    ext = a.ai_result["external"]
    if len(ext.get("comments") or []) >= MAX_COMMENTS:
        raise ValidationFailed("Nombre maximal de commentaires atteint")
    item = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "author": ext["name"], "external": True, "text": text[:4000]}
    ext["comments"] = (ext.get("comments") or []) + [item]
    _log(a, "comment", ip)
    if a.created_by:
        try:
            notification_service.notify(db, a.tenant_id, [a.created_by], kind="assignment", title=f"Commentaire de {ext['name']} (externe)",
                                        body=text[:300], link=f"/documents/{a.document_ids[0]}" if a.document_ids else "/tasks")
        except Exception:  # noqa: BLE001, S110 — a notification failure must not lose the comment
            pass
    return item


def decide(db: Session, a: Assignment, decision: str, text: str | None, ip: str | None) -> dict[str, Any]:
    from app.models import User
    from app.services import notification_service, workflow_service
    from app.services.assignment_service import DECISIONS

    if a.status != "open":
        raise ValidationFailed("Vous avez déjà répondu", code="assignment_handled")
    if decision not in DECISIONS.get(a.purpose, []):
        raise ValidationFailed("Réponse non valable")
    if decision == "rejected" and not (text or "").strip():
        raise ValidationFailed("Un motif est obligatoire pour refuser")
    ext = a.ai_result["external"]
    fired = None
    key = ext.get("approve_transition") if decision == "approved" else ext.get("reject_transition") if decision == "rejected" else None
    if key and ext.get("instance_id") and a.created_by:
        inst = db.get(WorkflowInstance, uuid.UUID(ext["instance_id"]))
        if inst is None or inst.status != InstanceStatus.running or inst.current_state != ext.get("state"):
            raise ValidationFailed("Le document a changé d'étape depuis l'envoi : votre réponse est enregistrée mais n'est plus appliquée au circuit",
                                   code="step_changed")
        sender = db.get(User, a.created_by)
        note = f"[{ext['name']}, externe] " + ((text or "").strip() or ("Validé" if decision == "approved" else "Refusé"))
        workflow_service.fire(db, inst, key, user_id=sender.id, comment=note[:2000])
        fired = key
    a.decision, a.comment = decision, (text or None) and text[:4000]
    a.status = "rejected" if decision == "rejected" else "done"
    a.completed_at = datetime.now(UTC)
    _log(a, "decision", ip, {"decision": decision, "transition": fired})
    if a.created_by:
        try:
            notification_service.notify(db, a.tenant_id, [a.created_by], kind="assignment",
                                        title=f"{ext['name']} (externe) a répondu : {decision}", body=(text or "")[:300],
                                        link=f"/documents/{a.document_ids[0]}" if a.document_ids else "/tasks")
        except Exception:  # noqa: BLE001, S110
            pass
    return {"status": a.status, "decision": a.decision, "transition": fired}


def document_for(db: Session, a: Assignment, document_id: uuid.UUID) -> Document:
    if str(document_id) not in a.document_ids:
        raise NotFound("Document introuvable")
    doc = db.get(Document, document_id)
    if doc is None or doc.deleted_at is not None or doc.tenant_id != a.tenant_id:
        raise NotFound("Document introuvable")
    return doc
