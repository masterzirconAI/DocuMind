"""Victor: AI orchestrator that acts on the GED for the connected user — search, filters (views), reports.

The model only *plans* (JSON tool calls); every tool runs server-side with the caller's permissions and the
document-type access matrix (``doc_access``), so Victor can never show a document the user could not open.
The tool results sent back to the model are limited to what the user may see.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, ValidationFailed
from app.models import DocumentStatus, DocumentType, Folder, LinaConversation, LinaMessage, User
from app.models.views import ViewScope
from app.schemas.views import DocumentFilters
from app.security import doc_access
from app.services import ai_service, document_service, view_service

MAX_STEPS = 4
STATUS = {s.value for s in DocumentStatus}
TOOLS_DOC = """Outils disponibles :
- search_documents(q?, document_type?, status?, folder?, tag?, created_from?, created_to?, metadata?, limit?) : cherche des documents.
- count_documents(mêmes filtres) : compte les documents.
- report(group_by: document_type|status|month|folder, mêmes filtres) : tableau de synthèse (nombre et volume).
- create_view(name, mêmes filtres) : enregistre un filtre personnel réutilisable dans la liste des documents.
- save_report(name, group_by: document_type|status|month|week|year|folder|owner|binder|tag, split_by?, metric: count|size,
  chart: bar|line|pie|table, mêmes filtres) : enregistre un rapport personnel dans le module Reporting.
Filtres : document_type = code ou nom d'un type autorisé ; status parmi uploaded, processing, pending_validation,
published, rejected, archived ; folder = nom de dossier ; dates AAAA-MM-JJ ; metadata = {nom_technique: valeur contenue}."""


def _visible_types(db: Session, tenant_id: uuid.UUID) -> list[DocumentType]:
    types = db.scalars(select(DocumentType).where(DocumentType.tenant_id == tenant_id, DocumentType.is_active.is_(True)))
    return [t for t in types if doc_access.allows(db, t.id)]


def _filters(db: Session, tenant_id: uuid.UUID, args: dict[str, Any]) -> DocumentFilters:
    f: dict[str, Any] = {}
    if args.get("q"):
        f["q"] = str(args["q"])[:300]
    if args.get("document_type"):
        wanted = str(args["document_type"]).strip().lower()
        match = next((t for t in _visible_types(db, tenant_id) if wanted in (t.code.lower(), t.name.lower())), None)
        if match is None:
            # never echo the requested name: it could reveal a type the user is not allowed to know about
            raise ValidationFailed("Type de document inconnu ou non autorisé pour cet utilisateur")
        f["document_type_id"] = match.id
    if args.get("status"):
        if args["status"] not in STATUS:
            raise ValidationFailed(f"Statut inconnu : {args['status']}")
        f["status"] = args["status"]
    if args.get("folder"):
        folder = db.scalar(select(Folder).where(Folder.tenant_id == tenant_id, Folder.deleted_at.is_(None),
                                                func.lower(Folder.name) == str(args["folder"]).strip().lower()))
        if folder is None:
            raise ValidationFailed(f"Dossier introuvable : {args['folder']}")
        f["folder_id"] = folder.id
    if args.get("tag"):
        f["tag"] = str(args["tag"]).lower()[:80]
    for key in ("created_from", "created_to"):
        if args.get(key):
            f[key] = date.fromisoformat(str(args[key])[:10])
    if isinstance(args.get("metadata"), dict):
        f["meta"] = {str(k)[:80]: str(v)[:200] for k, v in args["metadata"].items()}
    return DocumentFilters(**f)


def _search_kwargs(f: DocumentFilters) -> dict[str, Any]:
    return {"q": f.q, "folder_id": f.folder_id, "recursive": bool(f.folder_id), "document_type_id": f.document_type_id,
            "status": f.status, "tag": f.tag, "owner_id": None,
            "created_from": datetime.combine(f.created_from, datetime.min.time()) if f.created_from else None,
            "created_to": datetime.combine(f.created_to, datetime.max.time()) if f.created_to else None,
            "trashed": False, "sort": "created_at", "order": "desc", "metadata_filters": f.meta or None, "object_id": None}


def run_tool(db: Session, principal: Any, name: str, args: dict[str, Any]) -> dict[str, Any]:
    tenant_id = principal.tenant_id
    if "document:read" not in principal.permissions:
        raise Forbidden("Vous n'avez pas accès aux documents")
    f = _filters(db, tenant_id, args or {})
    if name in ("search_documents", "count_documents"):
        limit = max(1, min(int(args.get("limit") or 10), 25))
        items, total = document_service.search_documents(db, tenant_id, 1, limit, **_search_kwargs(f))
        out: dict[str, Any] = {"total": total}
        if name == "search_documents":
            out["documents"] = [{"id": str(d.id), "title": d.title, "type": d.document_type.name if d.document_type else None,
                                 "status": d.status.value, "created_at": d.created_at.date().isoformat()} for d in items]
        return out
    if name == "report":
        group = args.get("group_by", "document_type")
        base = document_service.build_search(tenant_id, recursive_folder_ids=None, access=doc_access.condition(db), **{
            k: v for k, v in _search_kwargs(f).items() if k not in ("recursive",)}).order_by(None).subquery()
        if group == "document_type":
            key = func.coalesce(DocumentType.name, "Non classé")
            stmt = select(key, func.count(), func.coalesce(func.sum(base.c.file_size), 0)).select_from(base) \
                .outerjoin(DocumentType, DocumentType.id == base.c.document_type_id).group_by(key)
        elif group == "status":
            stmt = select(base.c.status, func.count(), func.coalesce(func.sum(base.c.file_size), 0)).group_by(base.c.status)
        elif group == "month":
            key = func.to_char(base.c.created_at, "YYYY-MM")
            stmt = select(key, func.count(), func.coalesce(func.sum(base.c.file_size), 0)).group_by(key).order_by(key)
        elif group == "folder":
            key = func.coalesce(Folder.name, "Racine")
            stmt = select(key, func.count(), func.coalesce(func.sum(base.c.file_size), 0)).select_from(base) \
                .outerjoin(Folder, Folder.id == base.c.folder_id).group_by(key)
        else:
            raise ValidationFailed("group_by doit être document_type, status, month ou folder")
        rows = [{"key": str(k.value if hasattr(k, "value") else k), "count": int(c), "size_bytes": int(s)}
                for k, c, s in db.execute(stmt)]
        return {"group_by": group, "rows": sorted(rows, key=lambda r: (-r["count"], r["key"])) if group != "month" else rows,
                "total": sum(r["count"] for r in rows)}
    if name == "create_view":
        title = str(args.get("name") or "Filtre Victor")[:120]
        view = view_service.create_view(db, tenant_id, principal.user.id, False, name=title, description="Créé par Victor",
                                        icon="sparkles", scope=ViewScope.personal, filters=f, is_default=False, position=0)
        return {"view_id": str(view.id), "name": view.name, "link": f"/documents?view={view.id}"}
    if name == "save_report":
        from app.models import Report
        from app.services.license_service import check_module
        from app.services.report_service import ReportDefinition

        check_module(db, tenant_id, "reporting")
        if "report:create" not in principal.permissions:
            raise Forbidden("Vous n'avez pas le droit de créer des rapports")
        definition = ReportDefinition.model_validate({
            "source": "documents", "filters": f.model_dump(mode="json"), "group_by": args.get("group_by") or "document_type",
            "split_by": args.get("split_by") or None, "metric": args.get("metric") if args.get("metric") in ("count", "size") else "count",
            "chart": args.get("chart") if args.get("chart") in ("bar", "line", "pie", "table") else "bar"})
        definition.check()
        report = Report(tenant_id=tenant_id, owner_id=principal.user.id, name=str(args.get("name") or "Rapport Victor")[:160],
                        description="Créé par Victor", scope="personal", definition=definition.model_dump(mode="json"),
                        share_status="none")
        db.add(report)
        db.flush()
        return {"report_id": str(report.id), "name": report.name, "link": f"/reports?id={report.id}"}
    raise ValidationFailed(f"Outil inconnu : {name}")


def _summary(result: dict[str, Any]) -> str:
    return ai_service.neutralise(json.dumps(result, ensure_ascii=False, default=str), 6000)


def ask_iter(db: Session, principal: Any, conv: LinaConversation, text: str) -> Iterator[tuple[str, Any]]:
    """Plan → act loop. Yields ("thinking", step), ("step", action) as they happen, then ("done", reply)."""
    tenant_id = principal.tenant_id
    db.add(LinaMessage(tenant_id=tenant_id, conversation_id=conv.id, role="user", content=text, citations=[], meta={}))
    db.flush()
    types = ", ".join(f"{t.code} ({t.name})" for t in _visible_types(db, tenant_id)) or "aucun"
    folders = ", ".join(db.scalars(select(Folder.name).where(Folder.tenant_id == tenant_id, Folder.deleted_at.is_(None)).limit(40)))
    history = "\n".join(f"{'Utilisateur' if m.role == 'user' else 'Victor'} : {m.content[:400]}" for m in conv.messages[-8:])
    context = (f"{TOOLS_DOC}\n\nTypes autorisés pour cet utilisateur : {types}\nDossiers : {folders or 'aucun'}\n"
               f"Date du jour : {date.today().isoformat()}\n\nConversation :\n{history}\n")
    actions: list[dict[str, Any]] = []
    observations = ""
    message = ""
    credits = 0
    n_messages = len(conv.messages)
    for step in range(MAX_STEPS):
        yield "thinking", step
        user_block = (f"{context}\n<resultats>\n{observations or '(aucun)'}\n</resultats>\n\n"
                      f"Demande : {ai_service.neutralise(text, 2000)}")
        result = ai_service.run_prompt(db, tenant_id, prompt_code="victor_planner", feature="victor", user_id=principal.user.id,
                                       idempotency_key=f"victor:{conv.id}:{n_messages}:{step}",
                                       variables={"context": user_block})
        credits += result.credits or 0
        data = result.data or {}
        message = str(data.get("message") or result.text or "").strip()
        tool = data.get("tool")
        if not tool:
            break
        try:
            output = run_tool(db, principal, str(tool), data.get("args") or {})
            action = {"tool": tool, "args": data.get("args") or {}, "result": output}
            observations += f"\n[{tool}] {_summary(output)}"
        except (ValidationFailed, Forbidden, ValueError) as exc:
            err = getattr(exc, "message", str(exc))
            action = {"tool": tool, "args": data.get("args") or {}, "error": err}
            observations += f"\n[{tool}] ERREUR : {err}"
        actions.append(action)
        yield "step", action
    reply = LinaMessage(tenant_id=tenant_id, conversation_id=conv.id, role="assistant",
                        content=message or "Je n'ai pas pu traiter la demande.", citations=[],
                        meta={"assistant": "victor", "actions": actions, "credits": credits})
    db.add(reply)
    if conv.title == "Nouvelle conversation":
        conv.title = text[:120]
    db.flush()
    yield "done", reply


def ask(db: Session, principal: Any, conv: LinaConversation, text: str) -> LinaMessage:
    reply = None
    for kind, payload in ask_iter(db, principal, conv, text):
        if kind == "done":
            reply = payload
    assert reply is not None
    return reply


def user_name(db: Session, user_id: uuid.UUID) -> str | None:
    return db.scalar(select(User.full_name).where(User.id == user_id))
