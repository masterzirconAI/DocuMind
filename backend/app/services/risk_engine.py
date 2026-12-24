"""Risk engine: tenant configuration, generic detectors, scoring and the evaluation run.

Detectors only read the tenant's own data (documents, metadata, workflow tasks, shares, requests) and return
``Finding`` objects: how many items are concerned, a sample of documents, and the money at stake when the
scenario says how to estimate it. The engine turns findings into risks (one per scenario), keeps the user's
own assessment of impact, and records every change in the risk history.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    Document,
    DocumentMetadataValue,
    DocumentRequest,
    DocumentType,
    ExternalShare,
    MetadataDefinition,
    Risk,
    RiskReview,
    RiskSnapshot,
    TenantSetting,
    WorkflowTask,
)
from app.models.ged import DocumentStatus, StepStatus
from app.models.workflow import TaskStatus
from app.services.risk_catalog import DEFAULT_THRESHOLDS, TEMPLATES, scenario_index

CONFIG_KEY = "risk.config"
SAMPLE = 25


# ----------------------------------------------------------------------------------------------- configuration
def default_config() -> dict[str, Any]:
    return {"enabled": False, "templates": ["ged"], "thresholds": dict(DEFAULT_THRESHOLDS), "scenarios": {}}


def get_config(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == CONFIG_KEY))
    cfg = default_config()
    if row and isinstance(row.value, dict):
        cfg.update({k: v for k, v in row.value.items() if k in cfg})
    cfg["templates"] = [t for t in cfg["templates"] if t in TEMPLATES] or ["ged"]
    return cfg


def save_config(db: Session, tenant_id: uuid.UUID, cfg: dict[str, Any]) -> dict[str, Any]:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == CONFIG_KEY))
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=CONFIG_KEY, value=cfg))
    else:
        row.value = cfg
    return cfg


def active_scenarios(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Scenarios of the chosen templates, with the tenant's overrides (enabled, impact, params) applied."""
    out = []
    for tcode in cfg["templates"]:
        for s in TEMPLATES[tcode]["scenarios"]:
            o = (cfg.get("scenarios") or {}).get(s["code"], {})
            if o.get("enabled", True) is False:
                continue
            out.append({**s, "template": tcode, "impact": int(o.get("impact", s["impact"])),
                        "params": {**s["params"], **(o.get("params") or {})}})
    return out


def level_of(score: int, thresholds: dict[str, int]) -> str:
    if score >= thresholds.get("critical", 15):
        return "critical"
    if score >= thresholds.get("high", 10):
        return "high"
    if score >= thresholds.get("moderate", 5):
        return "moderate"
    return "low"


def probability_from_count(n: int) -> int:
    return 1 if n <= 0 else 2 if n <= 2 else 3 if n <= 5 else 4 if n <= 15 else 5


# ----------------------------------------------------------------------------------------------------- detectors
@dataclass
class Finding:
    count: int = 0
    total: int | None = None  # denominator for ratio detectors
    exposure: float = 0.0
    amount_total: float | None = None  # sum of the amounts carried by the concerned documents
    items: list[dict[str, Any]] = field(default_factory=list)  # {"document_id", "title", "detail"}
    probability: int | None = None  # set by ratio detectors


def _type_ids(db: Session, tenant_id: uuid.UUID, patterns: list[str]) -> list[uuid.UUID] | None:
    if not patterns:
        return None
    conds = [or_(DocumentType.code.ilike(f"%{p}%"), DocumentType.name.ilike(f"%{p}%")) for p in patterns]
    return list(db.scalars(select(DocumentType.id).where(DocumentType.tenant_id == tenant_id, or_(*conds))))


def _live_docs(tenant_id: uuid.UUID) -> Any:
    return and_(Document.tenant_id == tenant_id, Document.deleted_at.is_(None))


def _parse_date(v: Any) -> date | None:
    if isinstance(v, str):
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", v) or None
        if m:
            try:
                return date(int(m[1]), int(m[2]), int(m[3]))
            except ValueError:
                return None
        m = re.match(r"(\d{2})/(\d{2})/(\d{4})", v)
        if m:
            try:
                return date(int(m[3]), int(m[2]), int(m[1]))
            except ValueError:
                return None
    return None


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace("\u202f", "").replace(" ", "").replace(",", ".").replace("€", ""))
        except ValueError:
            return None
    if isinstance(v, dict) and "amount" in v:
        return _num(v["amount"])
    return None


def _defs(db: Session, tenant_id: uuid.UUID, fragments: list[str]) -> list[uuid.UUID]:
    if not fragments:
        return []
    return list(db.scalars(select(MetadataDefinition.id).where(
        MetadataDefinition.tenant_id == tenant_id, MetadataDefinition.document_type_id.is_not(None),
        or_(*[MetadataDefinition.technical_name.ilike(f"%{f}%") for f in fragments]))))


def detect_date_fields(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    """Documents whose date field (deadline, expiry…) is past, or falls within the next ``window_days``."""
    defs = _defs(db, tenant_id, p.get("fields", []))
    if not defs:
        return Finding()
    stmt = (select(Document.id, Document.title, DocumentMetadataValue.value)
            .join(DocumentMetadataValue, DocumentMetadataValue.document_id == Document.id)
            .where(_live_docs(tenant_id), DocumentMetadataValue.definition_id.in_(defs)))
    types = _type_ids(db, tenant_id, p.get("types", []))
    if types is not None:
        if not types:
            return Finding()
        stmt = stmt.where(Document.document_type_id.in_(types))
    if p.get("exclude_archived"):
        stmt = stmt.where(Document.status != DocumentStatus.archived)
    window = int(p.get("window_days", 0))
    horizon = today + timedelta(days=window)
    hits: dict[uuid.UUID, tuple[str, date]] = {}
    for doc_id, title, value in db.execute(stmt.limit(20000)):
        d = _parse_date(value)
        if d is None or (p.get("past_only") and d >= today) or d > horizon:
            continue
        if doc_id not in hits or d < hits[doc_id][1]:
            hits[doc_id] = (title, d)
    f = Finding(count=len(hits))
    if not hits:
        return f
    amounts: dict[uuid.UUID, float] = {}
    amount_defs = _defs(db, tenant_id, p.get("amount_fields", []))
    if amount_defs:
        for doc_id, value in db.execute(select(DocumentMetadataValue.document_id, DocumentMetadataValue.value)
                                        .where(DocumentMetadataValue.document_id.in_(list(hits)), DocumentMetadataValue.definition_id.in_(amount_defs))):
            n = _num(value)
            if n is not None:
                amounts[doc_id] = max(amounts.get(doc_id, 0.0), n)
    past = [k for k, (_, d) in hits.items() if d < today]
    f.exposure = float(p.get("unit_amount") or 0) * len(past) + sum(amounts.values()) * float(p.get("amount_pct") or 0) / 100
    f.amount_total = round(sum(amounts.values()), 2) if amounts else None
    for doc_id, (title, d) in sorted(hits.items(), key=lambda kv: kv[1][1])[:SAMPLE]:
        delta = (d - today).days
        detail = f"échu depuis {-delta} j ({d:%d/%m/%Y})" if delta < 0 else "échéance aujourd'hui" if delta == 0 else f"échéance dans {delta} j ({d:%d/%m/%Y})"
        if doc_id in amounts:
            detail += f" · {amounts[doc_id]:,.2f} €".replace(",", " ")
        f.items.append({"document_id": str(doc_id), "title": title, "detail": detail})
    return f


def detect_validation_backlog(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    cutoff = datetime.now(UTC) - timedelta(days=int(p.get("days", 7)))
    stmt = select(Document.id, Document.title, Document.created_at).where(
        _live_docs(tenant_id), Document.status == DocumentStatus.pending_validation, Document.created_at < cutoff)
    types = _type_ids(db, tenant_id, p.get("types", []))
    if types is not None:
        if not types:
            return Finding()
        stmt = stmt.where(Document.document_type_id.in_(types))
    rows = db.execute(stmt.order_by(Document.created_at).limit(5000)).all()
    return Finding(count=len(rows), items=[{"document_id": str(i), "title": t, "detail": f"en attente depuis {(datetime.now(UTC) - c).days} j"}
                                           for i, t, c in rows[:SAMPLE]])


def detect_workflow_overdue(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    from app.models import WorkflowInstance

    cutoff = datetime.now(UTC) - timedelta(days=int(p.get("days", 0)))
    rows = db.execute(select(WorkflowTask.step_name, WorkflowTask.due_at, Document.id, Document.title)
                      .join(WorkflowInstance, WorkflowInstance.id == WorkflowTask.instance_id)
                      .outerjoin(Document, Document.id == WorkflowInstance.document_id)
                      .where(WorkflowTask.tenant_id == tenant_id, WorkflowTask.status == TaskStatus.pending,
                             WorkflowTask.due_at.is_not(None), WorkflowTask.due_at < cutoff)
                      .order_by(WorkflowTask.due_at).limit(5000)).all()
    return Finding(count=len(rows), items=[{"document_id": str(d) if d else None, "title": t or step,
                                            "detail": f"« {step} » en retard de {(datetime.now(UTC) - due).days if due else '?'} j"}
                                           for step, due, d, t in rows[:SAMPLE]])


def detect_unclassified_ratio(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    base = select(func.count(Document.id)).where(_live_docs(tenant_id), Document.status.in_([DocumentStatus.published, DocumentStatus.pending_validation]))
    total = db.scalar(base) or 0
    untyped = db.scalar(base.where(Document.document_type_id.is_(None))) or 0
    pct = 100 * untyped / total if total else 0
    threshold = float(p.get("threshold_pct", 15))
    if total < 10 or pct < threshold:
        return Finding(count=0, total=total)
    prob = 3 if pct < 2 * threshold else 4 if pct < 50 else 5
    return Finding(count=untyped, total=total, probability=prob)


def detect_retention_due(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    rows = db.execute(select(Document.id, Document.title, Document.retention_until).where(
        _live_docs(tenant_id), Document.legal_hold.is_(False), Document.retention_until.is_not(None),
        Document.retention_until <= today, Document.retention_status.in_(["due", "pending_destruction"]))
        .order_by(Document.retention_until).limit(5000)).all()
    return Finding(count=len(rows), items=[{"document_id": str(i), "title": t, "detail": f"conservation échue le {d:%d/%m/%Y}"} for i, t, d in rows[:SAMPLE]])


def detect_external_shares(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    now = datetime.now(UTC)
    min_days = int(p.get("min_days", 30))
    rows = db.execute(select(ExternalShare.recipient_email, ExternalShare.expires_at, ExternalShare.document_ids, ExternalShare.created_at)
                      .where(ExternalShare.tenant_id == tenant_id, ExternalShare.revoked_at.is_(None), ExternalShare.expires_at > now,
                             ExternalShare.allow_download.is_(True),
                             ExternalShare.expires_at - ExternalShare.created_at > timedelta(days=min_days))
                      .order_by(ExternalShare.expires_at.desc()).limit(2000)).all()
    items = [{"document_id": (ids[0] if ids else None), "title": f"Lien vers {email}",
              "detail": f"{len(ids) or 'filtre'} document(s), expire le {exp:%d/%m/%Y}"} for email, exp, ids, _ in rows[:SAMPLE]]
    return Finding(count=len(rows), items=items)


def detect_processing_failures(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    since = datetime.now(UTC) - timedelta(days=int(p.get("days", 30)))
    rows = db.execute(select(Document.id, Document.title).where(
        _live_docs(tenant_id), Document.created_at >= since,
        or_(Document.status == DocumentStatus.failed, Document.ocr_status == StepStatus.failed, Document.scan_status == StepStatus.failed))
        .limit(5000)).all()
    return Finding(count=len(rows), items=[{"document_id": str(i), "title": t, "detail": "traitement en échec"} for i, t in rows[:SAMPLE]])


def detect_info_requests_overdue(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    now = datetime.now(UTC)
    rows = db.execute(select(DocumentRequest.document_id, Document.title, DocumentRequest.due_at)
                      .join(Document, Document.id == DocumentRequest.document_id)
                      .where(DocumentRequest.tenant_id == tenant_id, DocumentRequest.status == "open",
                             DocumentRequest.due_at.is_not(None), DocumentRequest.due_at < now).limit(5000)).all()
    return Finding(count=len(rows), items=[{"document_id": str(i), "title": t, "detail": f"réponse attendue le {d:%d/%m/%Y}"} for i, t, d in rows[:SAMPLE]])


def detect_stale_on_hold(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    cutoff = datetime.now(UTC) - timedelta(days=int(p.get("days", 7)))
    rows = db.execute(select(Document.id, Document.title, Document.status_reason, Document.status_reason_at).where(
        _live_docs(tenant_id), or_(Document.on_hold.is_(True), Document.status == DocumentStatus.rejected),
        Document.status_reason_at.is_not(None), Document.status_reason_at < cutoff).order_by(Document.status_reason_at).limit(5000)).all()
    return Finding(count=len(rows), items=[{"document_id": str(i), "title": t, "detail": f"depuis {(datetime.now(UTC) - at).days if at else '?'} j — {(r or '')[:80]}"}
                                           for i, t, r, at in rows[:SAMPLE]])


def detect_duplicates(db: Session, tenant_id: uuid.UUID, p: dict[str, Any], today: date) -> Finding:
    stmt = select(Document.id, Document.title).where(_live_docs(tenant_id), Document.duplicate_of_id.is_not(None),
                                                     Document.status != DocumentStatus.archived)
    types = _type_ids(db, tenant_id, p.get("types", []))
    if types is not None:
        if not types:
            return Finding()
        stmt = stmt.where(Document.document_type_id.in_(types))
    rows = db.execute(stmt.limit(5000)).all()
    f = Finding(count=len(rows))
    amount_defs = _defs(db, tenant_id, p.get("amount_fields", []))
    amounts: dict[uuid.UUID, float] = {}
    if rows and amount_defs:
        for doc_id, value in db.execute(select(DocumentMetadataValue.document_id, DocumentMetadataValue.value).where(
                DocumentMetadataValue.document_id.in_([r[0] for r in rows]), DocumentMetadataValue.definition_id.in_(amount_defs))):
            n = _num(value)
            if n is not None:
                amounts[doc_id] = max(amounts.get(doc_id, 0.0), n)
    f.exposure = sum(amounts.values())
    f.amount_total = round(f.exposure, 2) if amounts else None
    f.items = [{"document_id": str(i), "title": t, "detail": "doublon" + (f" · {amounts[i]:,.2f} €".replace(",", " ") if i in amounts else "")}
               for i, t in rows[:SAMPLE]]
    return f


DETECTORS = {
    "date_fields": detect_date_fields, "validation_backlog": detect_validation_backlog, "workflow_overdue": detect_workflow_overdue,
    "unclassified_ratio": detect_unclassified_ratio, "retention_due": detect_retention_due, "external_shares": detect_external_shares,
    "processing_failures": detect_processing_failures, "info_requests_overdue": detect_info_requests_overdue,
    "stale_on_hold": detect_stale_on_hold, "duplicates": detect_duplicates,
}


# ------------------------------------------------------------------------------------------------- register ops
def next_reference(db: Session, tenant_id: uuid.UUID) -> str:
    n = db.scalar(select(func.count(Risk.id)).where(Risk.tenant_id == tenant_id)) or 0
    while True:
        n += 1
        ref = f"R-{n:04d}"
        if not db.scalar(select(Risk.id).where(Risk.tenant_id == tenant_id, Risk.reference == ref)):
            return ref


def rescore(r: Risk, thresholds: dict[str, int]) -> None:
    r.score = r.probability * r.impact
    r.level = level_of(r.score, thresholds)


def evaluate(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID | None = None, today: date | None = None) -> dict[str, Any]:
    """Run every active scenario; create, update or close the matching automatic risks; take today's snapshot."""
    today = today or date.today()
    cfg = get_config(db, tenant_id)
    now = datetime.now(UTC)
    out = {"scenarios": 0, "detected": 0, "created": 0, "updated": 0, "resolved": 0}
    existing = {r.scenario_code: r for r in db.scalars(select(Risk).where(Risk.tenant_id == tenant_id, Risk.source == "auto"))}
    active = active_scenarios(cfg)
    active_codes = {s["code"] for s in active}
    for s in active:
        out["scenarios"] += 1
        f = DETECTORS[s["rule"]](db, tenant_id, s["params"], today)
        r = existing.get(s["code"])
        if f.count <= 0:
            if r and r.status not in ("closed", "accepted"):
                old = r.score
                r.status, r.closed_at = "closed", now
                r.evidence = {**(r.evidence or {}), "count": 0, "items": []}
                db.add(RiskReview(tenant_id=tenant_id, risk_id=r.id, user_id=user_id, action="resolved", from_score=old, to_score=old,
                                  note="Plus aucun élément détecté : risque clos automatiquement."))
                out["resolved"] += 1
            continue
        out["detected"] += 1
        prob = f.probability or probability_from_count(f.count)
        evidence = {"count": f.count, "total": f.total, "amount_total": f.amount_total, "items": f.items, "detected_on": today.isoformat()}
        exposure = round(f.exposure, 2) if f.exposure else None
        if r is None:
            r = Risk(tenant_id=tenant_id, reference=next_reference(db, tenant_id), title=s["title"], description=s["why"],
                     template=s["template"], category=s["category"], scenario_code=s["code"], source="auto",
                     probability=prob, impact=s["impact"], evidence=evidence, exposure=exposure, treatment=s["action"],
                     status="open", last_detected_at=now, created_by=user_id)
            rescore(r, cfg["thresholds"])
            db.add(r)
            db.flush()
            db.add(RiskReview(tenant_id=tenant_id, risk_id=r.id, user_id=user_id, action="detected", to_score=r.score,
                              note=f"{f.count} élément(s) détecté(s)."))
            out["created"] += 1
            continue
        old, old_count = r.score, (r.evidence or {}).get("count")
        reopened = r.status == "closed"
        r.probability, r.evidence, r.exposure, r.last_detected_at = prob, evidence, exposure, now
        if reopened:
            r.status, r.closed_at = "open", None
        rescore(r, cfg["thresholds"])
        if reopened or r.score != old or old_count != f.count:
            db.add(RiskReview(tenant_id=tenant_id, risk_id=r.id, user_id=user_id, action="reopened" if reopened else "detected",
                              from_score=old, to_score=r.score, note=f"{f.count} élément(s) détecté(s)" + (f" (avant : {old_count})" if old_count is not None else "") + "."))
            out["updated"] += 1
    # scenarios switched off by the administrator: their open risks are closed, history kept
    for code, r in existing.items():
        if code not in active_codes and r.status not in ("closed", "accepted"):
            r.status, r.closed_at = "closed", now
            db.add(RiskReview(tenant_id=tenant_id, risk_id=r.id, user_id=user_id, action="resolved", from_score=r.score, to_score=r.score,
                              note="Scénario désactivé par l'administrateur."))
    db.flush()
    snapshot(db, tenant_id, today)
    return out


def snapshot(db: Session, tenant_id: uuid.UUID, today: date) -> None:
    open_risks = list(db.scalars(select(Risk).where(Risk.tenant_id == tenant_id, Risk.status.in_(["open", "treating"]))))
    snap = db.scalar(select(RiskSnapshot).where(RiskSnapshot.tenant_id == tenant_id, RiskSnapshot.day == today))
    if snap is None:
        snap = RiskSnapshot(tenant_id=tenant_id, day=today)
        db.add(snap)
    snap.open_count = len(open_risks)
    snap.critical_count = sum(r.level == "critical" for r in open_risks)
    snap.high_count = sum(r.level == "high" for r in open_risks)
    snap.total_score = sum(r.score for r in open_risks)
    snap.exposure = float(sum(r.exposure or 0 for r in open_risks))


def sweep() -> dict[str, int]:
    """Daily job: evaluate every tenant that activated the module."""
    from app.database.session import session_scope

    done = 0
    with session_scope(bypass_rls=True) as db:
        tenants = [t for t, v in db.execute(select(TenantSetting.tenant_id, TenantSetting.value).where(TenantSetting.key == CONFIG_KEY))
                   if isinstance(v, dict) and v.get("enabled")]
    for tid in tenants:
        with session_scope(tenant_id=tid) as db:
            evaluate(db, tid)
            done += 1
    return {"tenants": done}


def scenario_meta(code: str | None) -> dict[str, Any] | None:
    if not code:
        return None
    hit = scenario_index().get(code)
    if not hit:
        return None
    tcode, s = hit
    return {"template": tcode, "template_name": TEMPLATES[tcode]["name"], "why": s["why"], "action": s["action"], "rule": s["rule"]}
