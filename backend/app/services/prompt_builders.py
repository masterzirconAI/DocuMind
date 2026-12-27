"""Filters and reports described in plain French by any user.

The AI only translates the request into the explorer's own criteria; the platform validates them with the user's
rights (a type the user cannot see is refused without being named), counts the matching documents or computes the
report, and returns a *proposal*. Nothing is saved until the user saves it as a personal view or a personal report —
which they may then share through the usual flows.
"""
from __future__ import annotations

import json
import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.models import Folder

FILTER_FORMAT = json.dumps({"name": "nom court du filtre", "filters": {
    "q": "mots à chercher dans le texte ou null", "document_type": "code ou nom d'un type, ou null",
    "status": "uploaded|processing|pending_validation|published|rejected|archived ou null", "attention": "true pour « refusés ou en attente »",
    "mine": "true pour « mes documents »", "folder": "nom de dossier ou null", "tag": "étiquette ou null",
    "created_from": "AAAA-MM-JJ ou null", "created_to": "AAAA-MM-JJ ou null", "metadata": {"nom_technique": "valeur contenue"}},
    "explanation": "ce que fait ce filtre, en une phrase"}, ensure_ascii=False)
REPORT_FORMAT = json.dumps({"name": "titre du rapport", "source": "documents|workflows",
                            "group_by": "document_type|status|month|week|year|folder|owner|binder|tag|meta:<nom_technique> (workflows : definition|status|state|month|document_type|starter)",
                            "split_by": "seconde dimension ou null", "metric": "count|size|sum|avg|duration", "metric_field": "nom technique numérique pour sum/avg, sinon null",
                            "chart": "bar|line|pie|table|kpi", "filters": "mêmes filtres que pour un filtre de documents",
                            "explanation": "ce que montre ce rapport, en une phrase"}, ensure_ascii=False)


def _context(db: Session, principal: Any) -> str:
    from app.services.victor_service import _visible_types

    types = _visible_types(db, principal.tenant_id)
    folders = db.scalars(select(Folder.name).where(Folder.tenant_id == principal.tenant_id, Folder.deleted_at.is_(None)).limit(60)).all()
    lines = [f"Date du jour : {date.today().isoformat()}",
             "Types de documents autorisés pour cet utilisateur : " + "; ".join(
                 f"{t.code} ({t.name}) champs : " + ", ".join(f"{f.technical_name}:{f.data_type.value}" for f in t.fields[:25]) for t in types[:40]),
             "Dossiers : " + ", ".join(folders)]
    return "\n".join(lines)


def _ask(db: Session, principal: Any, request: str, fmt: str, ctx: str) -> dict[str, Any]:
    from app.services import ai_service
    from app.services.config_assistant import _ask as ask

    if ai_service.active_provider(db, principal.tenant_id, feature="victor") is None:
        raise Conflict("Un fournisseur d'IA est nécessaire (ou l'IA de la plateforme)", code="ai_not_configured")
    return ask(db, principal.tenant_id, principal.user.id, request, fmt,
               "Tu traduis la demande d'un utilisateur en critères de recherche d'une GED. N'utilise que les types et champs listés.\n" + ctx)


def _filters(db: Session, principal: Any, raw: Any) -> Any:
    from app.schemas.views import DocumentFilters
    from app.services.victor_service import _filters as to_filters

    raw = raw if isinstance(raw, dict) else {}
    clean = {k: v for k, v in raw.items() if v not in (None, "", "null", {}, [])}
    f = to_filters(db, principal.tenant_id, clean)
    extra = {"attention": str(clean.get("attention")).lower() == "true", "mine": str(clean.get("mine")).lower() == "true"}
    return DocumentFilters(**{**f.model_dump(), **extra})


def filter_from_prompt(db: Session, principal: Any, request: str) -> dict[str, Any]:
    from app.services import document_service
    from app.services.victor_service import _search_kwargs

    if not request.strip():
        raise ValidationFailed("Décrivez les documents à retrouver")
    data = _ask(db, principal, request, FILTER_FORMAT, _context(db, principal))
    f = _filters(db, principal, data.get("filters"))
    kwargs = _search_kwargs(f)
    kwargs["owner_id"] = principal.user.id if f.mine else None
    items, total = document_service.search_documents(db, principal.tenant_id, 1, 5, attention=f.attention, **kwargs)
    return {"name": str(data.get("name") or request[:60])[:120], "filters": f.model_dump(mode="json"), "total": total,
            "sample": [{"id": str(d.id), "title": d.title} for d in items], "explanation": str(data.get("explanation") or "")[:400]}


def report_from_prompt(db: Session, principal: Any, request: str) -> dict[str, Any]:
    from app.services import report_service

    if not request.strip():
        raise ValidationFailed("Décrivez le rapport souhaité")
    data = _ask(db, principal, request, REPORT_FORMAT, _context(db, principal))
    f = _filters(db, principal, data.get("filters"))
    try:
        definition = report_service.ReportDefinition.model_validate({
            "source": data.get("source") if data.get("source") in ("documents", "workflows") else "documents",
            "filters": f.model_dump(mode="json"), "group_by": data.get("group_by") or "document_type",
            "split_by": data.get("split_by") or None, "metric": data.get("metric") or "count",
            "metric_field": data.get("metric_field") or None, "chart": data.get("chart") or "bar"})
        definition.check()
    except ValidationFailed:
        raise
    except Exception as exc:  # noqa: BLE001 — pydantic message for an unknown dimension or metric
        raise ValidationFailed(f"La proposition de l'IA n'est pas un rapport valide ({str(exc)[:160]}) ; reformulez") from exc
    result = report_service.run(db, principal.tenant_id, principal.user.id, definition)
    return {"name": str(data.get("name") or request[:60])[:160], "definition": definition.model_dump(mode="json"), "result": result,
            "explanation": str(data.get("explanation") or "")[:400]}


_ = uuid
