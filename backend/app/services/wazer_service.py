"""Wazer — the audit agent: checks the documents and work a person can see and points out anomalies.

Each check runs on the user's own scope (access matrix + active service), so Wazer never reveals a document the person
cannot open. Checks are factual (database rules, no guessing); when an AI provider is available, a short prioritised
summary is written by the AI from the findings only (never from document contents), and says so.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.models import Document, DocumentMetadataValue, DocumentStatus, MetadataDefinition, StepStatus
from app.models import DocumentTag as DocumentTagAlias

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
SAMPLE = 5


def _live(tenant_id: uuid.UUID, access: Any):  # noqa: ANN202
    q = select(Document).where(Document.tenant_id == tenant_id, Document.deleted_at.is_(None))
    return q.where(access) if access is not None else q


def _finding(code: str, severity: str, title: str, advice: str, docs: list[Document], count: int, link: str) -> dict:
    return {"code": code, "severity": severity, "title": title, "advice": advice, "count": count, "link": link,
            "documents": [{"id": str(d.id), "title": d.title} for d in docs[:SAMPLE]]}


def _check(db: Session, q, limit: int = SAMPLE):  # noqa: ANN001, ANN202
    count = db.scalar(select(func.count()).select_from(q.order_by(None).subquery())) or 0
    docs = list(db.scalars(q.limit(limit))) if count else []
    return count, docs


def audit(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, access: Any = None, *, ai: bool = True) -> dict:
    now = datetime.now(UTC)
    base = _live(tenant_id, access)
    out: list[dict] = []

    n, d = _check(db, base.where(or_(Document.status == DocumentStatus.failed, Document.ocr_status == StepStatus.failed,
                                     Document.scan_status == StepStatus.failed)).order_by(Document.updated_at.desc()))
    if n:
        out.append(_finding("processing_failed", "high", f"{n} document(s) en échec de traitement",
                            "Relancez l'océrisation depuis le document, ou ouvrez l'onglet Traitement pour voir l'erreur.", d, n, "/processing"))

    n, d = _check(db, base.where(Document.duplicate_of_id.is_not(None)).order_by(Document.created_at.desc()))
    if n:
        out.append(_finding("duplicates", "medium", f"{n} doublon(s) détecté(s)",
                            "Comparez avec l'original et mettez le doublon à la corbeille s'il n'apporte rien.", d, n, "/documents"))

    n, d = _check(db, base.where(Document.document_type_id.is_(None), Document.created_at < now - timedelta(days=1),
                                 Document.status != DocumentStatus.processing).order_by(Document.created_at))
    if n:
        out.append(_finding("unclassified", "medium", f"{n} document(s) non classé(s) depuis plus d'un jour",
                            "Attribuez un type (ou « Classer par l'IA ») pour que les métadonnées soient extraites.", d, n, "/documents"))

    missing = exists().where(MetadataDefinition.document_type_id == Document.document_type_id, MetadataDefinition.required.is_(True),
                             ~exists().where(and_(DocumentMetadataValue.document_id == Document.id,
                                                  DocumentMetadataValue.definition_id == MetadataDefinition.id,
                                                  DocumentMetadataValue.value.is_not(None))))
    n, d = _check(db, base.where(Document.document_type_id.is_not(None), Document.status == DocumentStatus.published, missing)
                  .order_by(Document.updated_at.desc()))
    if n:
        out.append(_finding("missing_required", "high", f"{n} document(s) publié(s) avec un champ obligatoire vide",
                            "Complétez les métadonnées obligatoires : elles servent aux recherches, rapports et workflows.", d, n, "/documents"))

    n, d = _check(db, base.where(Document.status == DocumentStatus.pending_validation, Document.updated_at < now - timedelta(days=3))
                  .order_by(Document.updated_at))
    if n:
        out.append(_finding("validation_waiting", "medium", f"{n} document(s) attendent une validation depuis plus de 3 jours",
                            "Ouvrez le centre de validation pour confirmer ou corriger les informations extraites.", d, n, "/validation"))

    from app.services import checkout_service

    hours = checkout_service.alert_hours(db, tenant_id)
    n, d = _check(db, base.where(Document.checked_out_by.is_not(None), Document.checked_out_at <= checkout_service.cutoff(hours))
                  .order_by(Document.checked_out_at))
    if n:
        out.append(_finding("checkout_overdue", "high", f"{n} document(s) extrait(s) depuis plus de {hours} h",
                            "Demandez la réintégration (check-in) : le document reste verrouillé pour les autres.", d, n, "/documents?co=overdue"))

    n, d = _check(db, base.where(exists().where(and_(DocumentTagAlias.document_id == Document.id, DocumentTagAlias.tag == "en-retard")))
                  .order_by(Document.updated_at.desc()))
    if n:
        out.append(_finding("due_overdue", "high", f"{n} document(s) dont l'échéance est dépassée",
                            "Traitez ou prolongez l'échéance ; l'étiquette « en-retard » disparaît une fois traité.", d, n, "/documents?tag=en-retard"))

    n, d = _check(db, base.where(or_(Document.on_hold.is_(True), Document.status == DocumentStatus.rejected),
                                 Document.owner_id == user_id, Document.updated_at < now - timedelta(days=7)).order_by(Document.updated_at))
    if n:
        out.append(_finding("blocked_mine", "low", f"{n} de vos documents refusés ou en attente depuis plus de 7 jours",
                            "Relisez le motif, corrigez puis relancez, ou archivez s'il n'est plus utile.", d, n, "/documents?attention=1&mine=1"))

    out += _tasks_overdue(db, tenant_id, user_id, now)
    out += _risky_shares(db, tenant_id, user_id, now)
    out += _trash_soon(db, tenant_id, access, now)

    out.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], -f["count"]))
    total_docs = db.scalar(select(func.count()).select_from(base.order_by(None).subquery())) or 0
    score = max(0, 100 - sum({"high": 12, "medium": 6, "low": 3}[f["severity"]] for f in out))
    result = {"generated_at": now.isoformat(), "documents_checked": total_docs, "score": score, "findings": out,
              "summary": _plain_summary(out), "ai_summary": None}
    if ai and out:
        result["ai_summary"] = _ai_summary(db, tenant_id, user_id, out)
    return result


def _tasks_overdue(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, now: datetime) -> list[dict]:
    from app.models import TaskStatus, WorkflowInstance, WorkflowTask

    rows = db.execute(select(Document).join(WorkflowInstance, WorkflowInstance.document_id == Document.id)
                      .join(WorkflowTask, WorkflowTask.instance_id == WorkflowInstance.id)
                      .where(WorkflowTask.tenant_id == tenant_id, WorkflowTask.assignee_id == user_id,
                             WorkflowTask.status == TaskStatus.pending, WorkflowTask.due_at.is_not(None), WorkflowTask.due_at < now)
                      .limit(50)).scalars().all()
    if not rows:
        return []
    return [_finding("tasks_overdue", "high", f"{len(rows)} tâche(s) de workflow en retard vous sont assignées",
                     "Ouvrez « Mes tâches » : approuvez, refusez avec motif ou demandez un complément.", list(rows), len(rows), "/tasks")]


def _risky_shares(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, now: datetime) -> list[dict]:
    from app.models import ExternalShare

    shares = db.scalars(select(ExternalShare).where(ExternalShare.tenant_id == tenant_id, ExternalShare.created_by == user_id,
                                                    ExternalShare.revoked_at.is_(None), ExternalShare.expires_at > now,
                                                    or_(and_(ExternalShare.password_hash.is_(None), ExternalShare.allow_download.is_(True)),
                                                        ExternalShare.expires_at > now + timedelta(days=90)))).all()
    if not shares:
        return []
    f = _finding("risky_shares", "medium", f"{len(shares)} partage(s) externe(s) peu protégé(s)",
                 "Ajoutez un mot de passe, réduisez la durée ou passez en lecture seule depuis « Partages externes ».", [], len(shares), "/shares")
    f["documents"] = [{"id": None, "title": f"Partage avec {s.recipient_name or s.recipient_email}"} for s in shares[:SAMPLE]]
    return [f]


def _trash_soon(db: Session, tenant_id: uuid.UUID, access: Any, now: datetime) -> list[dict]:
    from app.services.document_service import trash_retention_days

    days = trash_retention_days(db, tenant_id)
    if days <= 0:
        return []
    q = select(Document).where(Document.tenant_id == tenant_id, Document.deleted_at.is_not(None),
                               Document.deleted_at < now - timedelta(days=days - 7))
    if access is not None:
        q = q.where(access)
    n, d = _check(db, q.order_by(Document.deleted_at))
    if not n:
        return []
    return [_finding("trash_purge_soon", "low", f"{n} document(s) de la corbeille seront effacés dans moins de 7 jours",
                     "Restaurez ceux dont vous avez encore besoin.", d, n, "/trash")]


def _plain_summary(findings: list[dict]) -> str:
    if not findings:
        return "Aucune anomalie détectée sur les documents et le travail que vous voyez."
    high = [f for f in findings if f["severity"] == "high"]
    head = f"{len(findings)} point(s) à vérifier"
    if high:
        head += f", dont {len(high)} prioritaire(s) : " + " ; ".join(f["title"] for f in high[:3])
    return head + "."


def _ai_summary(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, findings: list[dict]) -> str | None:
    """Prioritised advice written by the AI from the findings only (titles and counts, no document content)."""
    from app.services import ai_service

    if ai_service.active_provider(db, tenant_id, feature="victor") is None:
        return None
    from app.models import AIPrompt, AIPromptVersion, PromptStatus

    version = AIPromptVersion(tenant_id=None, version=1, status=PromptStatus.published,
                              system_prompt=("Tu es Wazer, l'agent d'audit documentaire de Filewit AI. À partir de la liste d'anomalies "
                                             "fournie (rien d'autre), rédige en français 3 à 5 phrases courtes : ce qu'il faut traiter "
                                             "d'abord et pourquoi. N'invente aucun chiffre. Réponds en JSON {\"summary\": \"...\"}."),
                              user_template="Anomalies :\n{{findings}}", variables=["findings"], output_format="json")
    version.prompt = AIPrompt(tenant_id=None, code="wazer_audit", name="Wazer", category="Audit")
    lines = "\n".join(f"- [{f['severity']}] {f['title']}" for f in findings)
    try:
        res = ai_service.run_prompt(db, tenant_id, prompt_version=version, feature="victor", user_id=user_id,
                                    idempotency_key=f"wazer:{uuid.uuid4().hex}", variables={"findings": lines})
    except Exception:  # noqa: BLE001 — the factual audit stands on its own
        return None
    data = res.data if isinstance(res.data, dict) else {}
    text = data.get("summary") if isinstance(data.get("summary"), str) else None
    return text[:1500] if text else None

