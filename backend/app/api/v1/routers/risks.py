"""Risk management module (activated by the tenant administrator).

Business templates (GED, finance, accounting firm, HR, transport) bring categories, impact scales and detection
scenarios. The engine reads the organisation's documents to detect risks; users assess, treat and follow them.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.database.session import get_db
from app.models import Document, Risk, RiskReview, RiskSnapshot, User, UserTenant
from app.models.identity import MembershipStatus
from app.security.context import Principal, require
from app.services import risk_engine as eng
from app.services.knowledge_service import visible_documents
from app.services.risk_catalog import IMPACT_SCALE, PROBABILITY_SCALE, TEMPLATES, public_catalog, scenario_index

router = APIRouter(tags=["Risks"])
NUMERIC_PARAMS = {"days", "window_days", "threshold_pct", "min_days", "unit_amount", "amount_pct"}
Status = Literal["open", "treating", "accepted", "closed"]


def _enabled(db: Session, p: Principal) -> dict[str, Any]:
    cfg = eng.get_config(db, p.tenant_id)
    if not cfg["enabled"]:
        raise Forbidden("Le module de gestion des risques n'est pas activé pour votre organisation", code="risk_module_disabled")
    return cfg


def _categories(cfg: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for t in cfg["templates"]:
        out.update(TEMPLATES[t]["categories"])
    out.setdefault("other", "Autre")
    return out


def _names(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).tuples().all()) if ids else {}


def _out(r: Risk, names: dict[uuid.UUID, str], cats: dict[str, str]) -> dict[str, Any]:
    rp, ri = r.residual_probability, r.residual_impact
    return {"id": str(r.id), "reference": r.reference, "title": r.title, "description": r.description, "template": r.template,
            "template_name": TEMPLATES[r.template]["name"] if r.template in TEMPLATES else None,
            "category": r.category, "category_name": cats.get(r.category, r.category), "scenario_code": r.scenario_code,
            "source": r.source, "probability": r.probability, "impact": r.impact, "score": r.score, "level": r.level,
            "residual_probability": rp, "residual_impact": ri, "residual_score": rp * ri if rp and ri else None,
            "exposure": r.exposure, "count": (r.evidence or {}).get("count"), "status": r.status, "treatment": r.treatment,
            "owner_id": str(r.owner_id) if r.owner_id else None, "owner_name": names.get(r.owner_id) if r.owner_id else None,
            "due_date": r.due_date, "last_detected_at": r.last_detected_at, "closed_at": r.closed_at,
            "created_at": r.created_at, "updated_at": r.updated_at}


# --------------------------------------------------------------------------------------------- configuration
class ScenarioOverride(BaseModel):
    enabled: bool = True
    impact: int | None = Field(default=None, ge=1, le=5)
    params: dict[str, float] = Field(default_factory=dict)

    @field_validator("params")
    @classmethod
    def _numeric(cls, v: dict[str, float]) -> dict[str, float]:
        bad = set(v) - NUMERIC_PARAMS
        if bad:
            raise ValueError(f"Paramètres non modifiables : {', '.join(sorted(bad))}")
        if any(x < 0 or x > 1_000_000 for x in v.values()):
            raise ValueError("Valeur de paramètre hors limites")
        return v


class Thresholds(BaseModel):
    moderate: int = Field(ge=2, le=25)
    high: int = Field(ge=3, le=25)
    critical: int = Field(ge=4, le=25)


class ConfigIn(BaseModel):
    enabled: bool
    templates: list[str] = Field(min_length=1, max_length=10)
    thresholds: Thresholds
    scenarios: dict[str, ScenarioOverride] = Field(default_factory=dict)


@router.get("/risks/catalog")
def catalog(p: Principal = Depends(require())) -> dict[str, Any]:
    return {"templates": public_catalog(), "impact_scale": IMPACT_SCALE, "probability_scale": PROBABILITY_SCALE}


@router.get("/risks/config")
def get_config(p: Principal = Depends(require()), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cfg = eng.get_config(db, p.tenant_id)
    return {**cfg, "can_administer": p.can("risk:administer"), "can_manage": p.can("risk:manage"), "can_read": p.can("risk:read")}


@router.put("/risks/config")
def put_config(body: ConfigIn, p: Principal = Depends(require("risk:administer")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    unknown = [t for t in body.templates if t not in TEMPLATES]
    if unknown:
        raise ValidationFailed("Modèle métier inconnu", code="risk_unknown_template", details={"templates": unknown})
    th = body.thresholds
    if not th.moderate < th.high < th.critical:
        raise ValidationFailed("Les seuils doivent être croissants : modéré < élevé < critique", code="risk_thresholds_order")
    known = scenario_index()
    if any(c not in known for c in body.scenarios):
        raise ValidationFailed("Scénario inconnu", code="risk_unknown_scenario")
    before = eng.get_config(db, p.tenant_id)
    cfg: dict[str, Any] = {"enabled": body.enabled, "templates": list(dict.fromkeys(body.templates)), "thresholds": th.model_dump(),
           "scenarios": {c: o.model_dump(exclude_none=True) for c, o in body.scenarios.items()}}
    eng.save_config(db, p.tenant_id, cfg)
    if before["thresholds"] != cfg["thresholds"]:  # re-level every risk with the new thresholds
        for r in db.scalars(select(Risk).where(Risk.tenant_id == p.tenant_id)):
            eng.rescore(r, cfg["thresholds"])
    p.audit(db, "risk.config", resource_type="tenant", resource_id=p.tenant_id,
            details={"enabled": body.enabled, "templates": cfg["templates"]})
    result = None
    if body.enabled:
        result = eng.evaluate(db, p.tenant_id, p.user.id)
    db.commit()
    return {**eng.get_config(db, p.tenant_id), "evaluation": result}


# ------------------------------------------------------------------------------------------------- register
@router.post("/risks/evaluate")
def evaluate(p: Principal = Depends(require("risk:manage")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    _enabled(db, p)
    out = eng.evaluate(db, p.tenant_id, p.user.id)
    p.audit(db, "risk.evaluate", resource_type="tenant", resource_id=p.tenant_id, details=out)
    db.commit()
    return out


@router.get("/risks/summary")
def summary(p: Principal = Depends(require("risk:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cfg = _enabled(db, p)
    cats = _categories(cfg)
    live = list(db.scalars(select(Risk).where(Risk.tenant_id == p.tenant_id, Risk.status.in_(["open", "treating"]))))
    heat = [[0] * 5 for _ in range(5)]  # [impact-1][probability-1]
    for r in live:
        heat[r.impact - 1][r.probability - 1] += 1
    by_level = {lv: sum(r.level == lv for r in live) for lv in ("critical", "high", "moderate", "low")}
    by_cat: dict[str, dict[str, Any]] = {}
    for r in live:
        c = by_cat.setdefault(r.category, {"category": r.category, "name": cats.get(r.category, r.category), "count": 0, "score": 0, "exposure": 0.0})
        c["count"] += 1
        c["score"] += r.score
        c["exposure"] += r.exposure or 0
    since = date.today() - timedelta(days=90)
    trend = db.execute(select(RiskSnapshot.day, RiskSnapshot.open_count, RiskSnapshot.critical_count, RiskSnapshot.high_count,
                              RiskSnapshot.total_score, RiskSnapshot.exposure)
                       .where(RiskSnapshot.tenant_id == p.tenant_id, RiskSnapshot.day >= since).order_by(RiskSnapshot.day)).all()
    treated = db.scalar(select(func.count(Risk.id)).where(Risk.tenant_id == p.tenant_id, Risk.status.in_(["closed", "accepted"]))) or 0
    last = db.scalar(select(func.max(Risk.last_detected_at)).where(Risk.tenant_id == p.tenant_id))
    overdue = sum(1 for r in live if r.due_date and r.due_date < date.today())
    return {"heatmap": heat, "by_level": by_level, "by_category": sorted(by_cat.values(), key=lambda c: -c["score"]),
            "open": len(live), "treated": treated, "overdue_treatments": overdue,
            "exposure": round(sum(r.exposure or 0 for r in live), 2), "unowned": sum(1 for r in live if not r.owner_id),
            "trend": [{"day": d, "open": o, "critical": c, "high": h, "score": s, "exposure": e} for d, o, c, h, s, e in trend],
            "last_evaluated_at": last, "templates": [{"code": t, "name": TEMPLATES[t]["name"]} for t in cfg["templates"]],
            "thresholds": cfg["thresholds"]}


@router.get("/risks")
def list_risks(status: str | None = None, level: str | None = None, category: str | None = None, q: str | None = Query(None, max_length=100),
               p: Principal = Depends(require("risk:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cfg = _enabled(db, p)
    stmt = select(Risk).where(Risk.tenant_id == p.tenant_id)
    if status == "active":
        stmt = stmt.where(Risk.status.in_(["open", "treating"]))
    elif status:
        stmt = stmt.where(Risk.status == status)
    if level:
        stmt = stmt.where(Risk.level == level)
    if category:
        stmt = stmt.where(Risk.category == category)
    if q:
        stmt = stmt.where(Risk.title.ilike(f"%{q}%") | Risk.reference.ilike(f"%{q}%"))
    items = list(db.scalars(stmt.order_by(Risk.score.desc(), Risk.reference).limit(500)))
    names = _names(db, {r.owner_id for r in items})
    cats = _categories(cfg)
    return {"items": [_out(r, names, cats) for r in items], "categories": cats}


class RiskIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    category: str = Field(min_length=1, max_length=60)
    probability: int = Field(ge=1, le=5)
    impact: int = Field(ge=1, le=5)
    exposure: float | None = Field(default=None, ge=0, le=1e12)
    treatment: str | None = Field(default=None, max_length=5000)
    owner_id: uuid.UUID | None = None
    due_date: date | None = None


class RiskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    category: str | None = Field(default=None, max_length=60)
    probability: int | None = Field(default=None, ge=1, le=5)
    impact: int | None = Field(default=None, ge=1, le=5)
    residual_probability: int | None = Field(default=None, ge=1, le=5)
    residual_impact: int | None = Field(default=None, ge=1, le=5)
    exposure: float | None = Field(default=None, ge=0, le=1e12)
    status: Status | None = None
    treatment: str | None = Field(default=None, max_length=5000)
    owner_id: uuid.UUID | None = None
    due_date: date | None = None
    note: str | None = Field(default=None, max_length=2000)


def _check_owner(db: Session, p: Principal, owner_id: uuid.UUID | None) -> None:
    if owner_id and not db.scalar(select(UserTenant.id).where(UserTenant.tenant_id == p.tenant_id, UserTenant.user_id == owner_id,
                                                                UserTenant.status == MembershipStatus.active)):
        raise ValidationFailed("Le responsable doit être un membre actif de l'organisation", code="risk_owner_invalid")


def _get(db: Session, p: Principal, risk_id: uuid.UUID) -> Risk:
    r = db.get(Risk, risk_id)
    if r is None or r.tenant_id != p.tenant_id:
        raise NotFound("Risque introuvable", code="risk_not_found")
    return r


@router.post("/risks", status_code=201)
def create(body: RiskIn, p: Principal = Depends(require("risk:manage")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cfg = _enabled(db, p)
    cats = _categories(cfg)
    if body.category not in cats:
        raise ValidationFailed("Catégorie inconnue pour vos modèles métier", code="risk_unknown_category")
    _check_owner(db, p, body.owner_id)
    r = Risk(tenant_id=p.tenant_id, reference=eng.next_reference(db, p.tenant_id), title=body.title.strip(), description=body.description,
             category=body.category, template=next((t for t in cfg["templates"] if body.category in TEMPLATES[t]["categories"]), None),
             source="manual", probability=body.probability, impact=body.impact, exposure=body.exposure, treatment=body.treatment,
             owner_id=body.owner_id, due_date=body.due_date, status="open", evidence={}, created_by=p.user.id)
    eng.rescore(r, cfg["thresholds"])
    db.add(r)
    db.flush()
    db.add(RiskReview(tenant_id=p.tenant_id, risk_id=r.id, user_id=p.user.id, action="created", to_score=r.score))
    p.audit(db, "risk.create", resource_type="risk", resource_id=r.id, details={"reference": r.reference, "score": r.score})
    db.flush()
    eng.snapshot(db, p.tenant_id, date.today())
    db.commit()
    return _out(r, _names(db, {r.owner_id}), cats)


@router.get("/risks/{risk_id}")
def detail(risk_id: uuid.UUID, p: Principal = Depends(require("risk:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cfg = _enabled(db, p)
    r = _get(db, p, risk_id)
    reviews = list(db.scalars(select(RiskReview).where(RiskReview.risk_id == r.id).order_by(RiskReview.created_at.desc()).limit(100)))
    names = _names(db, {r.owner_id} | {v.user_id for v in reviews})
    ev = r.evidence or {}
    items = ev.get("items") or []
    # Only show documents the reader may open; counts stay global (aggregated, no content).
    ids = []
    for it in items:
        try:
            ids.append(uuid.UUID(it["document_id"])) if it.get("document_id") else None
        except (ValueError, TypeError):
            continue
    allowed = set(db.scalars(select(Document.id).where(Document.id.in_(ids), visible_documents(db, p.tenant_id)))) if ids else set()
    shown = [{**it, "document_id": it["document_id"] if it.get("document_id") and uuid.UUID(it["document_id"]) in allowed else None,
              "title": it["title"] if not it.get("document_id") or uuid.UUID(it["document_id"]) in allowed else "Document non accessible"}
             for it in items]
    return {**_out(r, names, _categories(cfg)), "scenario": eng.scenario_meta(r.scenario_code),
            "evidence": {"count": ev.get("count"), "total": ev.get("total"), "amount_total": ev.get("amount_total"), "detected_on": ev.get("detected_on"), "items": shown},
            "impact_labels": TEMPLATES[r.template]["impact_labels"] if r.template in TEMPLATES else IMPACT_SCALE,
            "history": [{"action": v.action, "from_score": v.from_score, "to_score": v.to_score, "note": v.note,
                         "user_name": names.get(v.user_id) if v.user_id else None, "created_at": v.created_at} for v in reviews]}


@router.patch("/risks/{risk_id}")
def update(risk_id: uuid.UUID, body: RiskPatch, p: Principal = Depends(require("risk:manage")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    cfg = _enabled(db, p)
    cats = _categories(cfg)
    r = _get(db, p, risk_id)
    data = body.model_dump(exclude_unset=True)
    note = data.pop("note", None)
    if "category" in data and data["category"] not in cats:
        raise ValidationFailed("Catégorie inconnue pour vos modèles métier", code="risk_unknown_category")
    if r.source == "auto":
        for locked in ("title", "probability"):  # derived from the detection: recomputed at every analysis
            if locked in data and data[locked] != getattr(r, locked):
                raise ValidationFailed("Pour un risque détecté, la probabilité et le titre suivent l'analyse ; ajustez l'impact ou le traitement",
                                       code="risk_auto_locked")
            data.pop(locked, None)
    if "owner_id" in data:
        _check_owner(db, p, data["owner_id"])
    if data.get("status") == "accepted" and not (data.get("treatment") or r.treatment or note):
        raise ValidationFailed("Accepter un risque demande une justification (traitement ou note)", code="risk_accept_reason")
    old_score, old_status = r.score, r.status
    for k, v in data.items():
        setattr(r, k, v)
    if "status" in data:
        r.closed_at = datetime.now(UTC) if r.status in ("closed", "accepted") else None
    eng.rescore(r, cfg["thresholds"])
    action = "status" if r.status != old_status else "updated"
    db.add(RiskReview(tenant_id=p.tenant_id, risk_id=r.id, user_id=p.user.id, action=action, from_score=old_score, to_score=r.score,
                      note=note or (f"Statut : {old_status} → {r.status}" if action == "status" else None)))
    p.audit(db, "risk.update", resource_type="risk", resource_id=r.id, details={"fields": sorted(data), "score": r.score, "status": r.status})
    db.flush()
    eng.snapshot(db, p.tenant_id, date.today())
    db.commit()
    return _out(r, _names(db, {r.owner_id}), cats)
