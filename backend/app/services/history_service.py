"""Business history and technical history of a document or a reference (business object).

* Business: what a person would tell — imported, classified, metadata adjusted, viewed by, workflow steps, shares,
  assignments and decisions, signatures, with dates and people.
* Technical: the detailed trail — every processing step (status, attempts, duration, errors, engine), AI calls
  (model, tokens, latency), raw audit entries (IP, user agent, request id, details).
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import AIUsageEvent, Assignment, AuditLog, ProcessingJob, User

LABELS = {
    "document.uploaded": "Document importé", "document.viewed": "Consulté", "document.downloaded": "Téléchargé",
    "document.updated": "Propriétés modifiées", "document.metadata_updated": "Métadonnées ajustées",
    "document.metadata_validated": "Métadonnées validées", "document.validated": "Validé", "document.published": "Publié",
    "document.rejected": "Refusé", "document.on_hold": "Mis en attente", "document.released": "Attente levée",
    "document.checked_out": "Extrait (check-out)", "document.checked_in": "Réintégré (check-in)", "document.version_uploaded": "Nouvelle version",
    "document.trashed": "Mis à la corbeille", "document.restored": "Restauré", "document.copied": "Copié", "document.moved": "Déplacé",
    "document.owner_changed": "Propriétaire changé", "document.legal_hold": "Gel juridique", "document.emailed": "Envoyé par e-mail", "document.mailed": "Envoyé par e-mail",
    "document.reprocess": "Retraitement demandé", "document.split": "Découpé", "document_type.fields_discovered": "Champs ajoutés au type",
    "workflow.started": "Workflow démarré", "workflow.transition": "Étape de workflow", "workflow.task_completed": "Tâche de workflow terminée",
    "workflow.cancelled": "Workflow annulé", "share.created": "Partagé à l'extérieur", "share.revoked": "Partage révoqué",
    "signature.requested": "Signature demandée", "signature.signed": "Signé", "certification.issued": "Certifié",
    "assignment.created": "Assigné", "assignment.decided": "Réponse à une assignation", "assignment.ai_done": "Analyse IA terminée",
    "victor.action": "Action de Victor", "object.created": "Référence créée", "object.updated": "Référence modifiée",
    "object.viewed": "Référence consultée", "object.linked": "Document lié", "object.unlinked": "Document délié",
}
TECHNICAL_ONLY = ("document.preview", "processing.", "webhook.", "connector.", "auth.")


def _users(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _audit(db: Session, tenant_id: uuid.UUID, resource_ids: list[str], limit: int) -> list[AuditLog]:
    return list(db.scalars(select(AuditLog).where(AuditLog.tenant_id == tenant_id, or_(
        AuditLog.resource_id.in_(resource_ids),
        AuditLog.details["document_id"].astext.in_(resource_ids))).order_by(AuditLog.created_at.desc()).limit(limit)))


def document_history(db: Session, tenant_id: uuid.UUID, document_id: uuid.UUID, kind: str = "business", limit: int = 300) -> list[dict[str, Any]]:
    did = str(document_id)
    rows = _audit(db, tenant_id, [did], limit)
    users = _users(db, {r.actor_user_id for r in rows if r.actor_user_id})
    out: list[dict[str, Any]] = []
    if kind == "business":
        for r in rows:
            if r.action.startswith(TECHNICAL_ONLY):
                continue
            d = r.details or {}
            detail = d.get("transition") or d.get("comment") or d.get("reason") or d.get("to") or d.get("decision") or ""
            out.append({"at": r.created_at, "kind": "event", "action": r.action, "label": LABELS.get(r.action, r.action.replace("_", " ")),
                        "who": users.get(r.actor_user_id) or r.actor_email or "Système", "detail": str(detail)[:300]})
        for a in db.scalars(select(Assignment).where(Assignment.tenant_id == tenant_id, Assignment.document_ids.contains([did]))):
            who = a.assignee_agent or "Victor" if a.assignee_kind == "ai" else _users(db, {a.assignee_user_id} if a.assignee_user_id else set()).get(a.assignee_user_id)
            out.append({"at": a.created_at, "kind": "assignment", "action": "assignment", "label": f"Assigné pour {a.purpose}",
                        "who": who or "—", "detail": f"statut : {a.status}" + (f" · {a.decision}" if a.decision else "")})
        jobs = {j.step: j for j in db.scalars(select(ProcessingJob).where(ProcessingJob.document_id == document_id))}
        if (j := jobs.get("text_extraction")) and j.finished_at:
            out.append({"at": j.finished_at, "kind": "processing", "action": "ocr", "label": "Texte extrait (OCR)", "who": "Système",
                        "detail": f"{(j.result or {}).get('pages', '?')} page(s)"})
        if (j := jobs.get("classification")) and j.finished_at and (j.result or {}).get("document_type"):
            out.append({"at": j.finished_at, "kind": "processing", "action": "classification", "label": "Classé automatiquement", "who": "IA",
                        "detail": str((j.result or {}).get("document_type"))})
    else:
        for j in db.scalars(select(ProcessingJob).where(ProcessingJob.document_id == document_id).order_by(ProcessingJob.created_at)):
            res = j.result or {}
            out.append({"at": j.finished_at or j.started_at or j.created_at, "kind": "job", "action": j.step,
                        "label": f"Étape {j.step} (v{j.version_number})", "status": j.status.value, "attempts": j.attempts,
                        "duration_ms": j.duration_ms, "error": j.error,
                        "detail": {k: v for k, v in res.items() if k not in ("fields",) and not isinstance(v, (list, dict))}})
        for e in db.scalars(select(AIUsageEvent).where(AIUsageEvent.tenant_id == tenant_id, AIUsageEvent.document_id == document_id)
                            .order_by(AIUsageEvent.created_at.desc()).limit(100)):
            out.append({"at": e.created_at, "kind": "ai", "action": e.feature, "label": f"Appel IA · {e.feature}", "status": e.status,
                        "detail": {"provider": e.provider_kind, "model": e.model, "input_tokens": e.input_tokens,
                                   "output_tokens": e.output_tokens, "latency_ms": e.latency_ms}, "error": e.error})
        for r in rows:
            out.append({"at": r.created_at, "kind": "audit", "action": r.action, "label": r.action, "status": r.outcome,
                        "who": users.get(r.actor_user_id) or r.actor_email or "system",
                        "detail": {"ip": r.ip_address, "user_agent": (r.user_agent or "")[:120], "request_id": r.request_id, **(r.details or {})}})
    out.sort(key=lambda x: x["at"] or 0, reverse=True)
    for e in out:  # compatibility with the former history format
        e.setdefault("created_at", e["at"])
        e.setdefault("actor", e.get("who"))
    return out[:limit]


def object_history(db: Session, tenant_id: uuid.UUID, object_id: uuid.UUID, kind: str = "business", limit: int = 300) -> list[dict[str, Any]]:
    rows = _audit(db, tenant_id, [str(object_id)], limit)
    users = _users(db, {r.actor_user_id for r in rows if r.actor_user_id})
    out = []
    for r in rows:
        if kind == "business":
            d = r.details or {}
            out.append({"at": r.created_at, "kind": "event", "action": r.action, "label": LABELS.get(r.action, r.action.replace("_", " ")),
                        "who": users.get(r.actor_user_id) or r.actor_email or "Système",
                        "detail": str(d.get("changes") or d.get("document_title") or d.get("name") or "")[:300]})
        else:
            out.append({"at": r.created_at, "kind": "audit", "action": r.action, "label": r.action, "status": r.outcome,
                        "who": users.get(r.actor_user_id) or r.actor_email or "system",
                        "detail": {"ip": r.ip_address, "user_agent": (r.user_agent or "")[:120], "request_id": r.request_id, **(r.details or {})}})
    return out
