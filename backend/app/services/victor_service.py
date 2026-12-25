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

from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.models import DocumentStatus, DocumentType, Folder, LinaConversation, LinaMessage, User
from app.models.views import ViewScope
from app.schemas.views import DocumentFilters
from app.security import doc_access
from app.services import ai_service, document_service, view_service

MAX_STEPS = 6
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
    from app.services import victor_tools

    tenant_id = principal.tenant_id
    if name in victor_tools.TOOLS:
        extra = victor_tools.allowed(db, principal).get(name)
        if extra is None:
            raise Forbidden("Outil non autorisé pour votre profil")
        return extra.run(db, principal, args or {})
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
    raise ValidationFailed(f"Outil inconnu ou non autorisé pour votre profil : {name}")


RULES = """Règles d'orchestration (à respecter strictement) :
1. Comprends d'abord la demande ; si un élément est sélectionné (voir « Contexte »), travaille dessus sans le redemander.
2. Choisis l'outil le plus précis (get_document plutôt qu'une recherche quand tu as l'identifiant) ; un seul outil par étape.
3. Orchestration : Lina (ask_documents, summarize_document) pour le contenu des documents ; un agent spécialisé (delegate)
   pour l'expertise métier (projet, qualité, architecture, besoins, gestion documentaire). Résume leur apport.
4. Les outils marqués [ACTION À CONFIRMER] sont seulement proposés : l'utilisateur les confirme. Ne prétends jamais
   qu'une action est faite avant confirmation.
5. Tu n'utilises que les outils listés : ils correspondent exactement aux droits de l'utilisateur. Si la demande dépasse
   ses droits, dis-le simplement et propose ce qui est possible.
6. N'invente aucun document, chiffre ou lien ; cite les titres des documents utilisés.
7. Pose au plus une question courte si une information indispensable manque.
8. Termine dès que la réponse est complète : tool = null, réponse en français, structurée et concise (Markdown autorisé)."""


def _tools_doc(db: Session, principal: Any) -> str:
    from app.services import victor_tools

    base = TOOLS_DOC if "document:read" in principal.permissions else "Aucun outil documentaire (droit de lecture absent)."
    extra = "\n".join(f"- {t.doc}{' [ACTION À CONFIRMER]' if t.mutating else ''}" for t in victor_tools.allowed(db, principal).values())
    return f"{base}\n{extra}" if extra else base


def _context_line(ctx: dict[str, Any] | None) -> str:
    if not ctx:
        return ""
    parts = []
    if ctx.get("module"):
        parts.append(f"Module ouvert : {str(ctx['module'])[:80]}")
    if ctx.get("label"):
        parts.append(f"Élément sélectionné : {ai_service.neutralise(str(ctx['label']), 200)}")
    if ctx.get("entity_type") and ctx.get("entity_id"):
        parts.append(f"{str(ctx['entity_type'])[:30]} id = {str(ctx['entity_id'])[:60]}")
    if ctx.get("entity_ids"):
        parts.append(f"Identifiants sélectionnés : {', '.join(str(i)[:40] for i in list(ctx['entity_ids'])[:30])}")
    return "Contexte (lancé depuis l'application) :\n" + "\n".join(parts) + "\n" if parts else ""


def _summary(result: dict[str, Any]) -> str:
    return ai_service.neutralise(json.dumps(result, ensure_ascii=False, default=str), 6000)


def ask_iter(db: Session, principal: Any, conv: LinaConversation, text: str,
             context: dict[str, Any] | None = None) -> Iterator[tuple[str, Any]]:
    """Plan → act loop. Yields ("thinking", step), ("step", action) as they happen, then ("done", reply)."""
    tenant_id = principal.tenant_id
    from app.services import victor_tools

    db.add(LinaMessage(tenant_id=tenant_id, conversation_id=conv.id, role="user", content=text, citations=[],
                       meta={"context": context} if context else {}))
    db.flush()
    types = ", ".join(f"{t.code} ({t.name})" for t in _visible_types(db, tenant_id)) or "aucun"
    folders = ", ".join(db.scalars(select(Folder.name).where(Folder.tenant_id == tenant_id, Folder.deleted_at.is_(None)).limit(40)))
    history = "\n".join(f"{'Utilisateur' if m.role == 'user' else 'Victor'} : {m.content[:400]}" for m in conv.messages[-8:])
    context_block = (f"{RULES}\n\nOutils disponibles :\n{_tools_doc(db, principal)}\n\n{_context_line(context)}"
                     f"Types autorisés pour cet utilisateur : {types}\nDossiers : {folders or 'aucun'}\n"
                     f"Date du jour : {date.today().isoformat()}\n\nConversation :\n{history}\n")
    allowed_extra = victor_tools.allowed(db, principal)
    pending: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    observations = ""
    message = ""
    credits = 0
    n_messages = len(conv.messages)
    for step in range(MAX_STEPS):
        yield "thinking", step
        user_block = (f"{context_block}\n<resultats>\n{observations or '(aucun)'}\n</resultats>\n\n"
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
        vt = allowed_extra.get(str(tool))
        if vt is not None and vt.mutating:
            if not any(p["tool"] == vt.name and p["args"] == (data.get("args") or {}) for p in pending):
                pending.append({"id": uuid.uuid4().hex[:12], "tool": vt.name, "label": vt.label, "args": data.get("args") or {}, "status": "pending"})
                yield "pending", pending[-1]
            observations += f"\n[{tool}] Action proposée à l'utilisateur, en attente de sa confirmation."
            continue
        if isinstance(tool, str) and tool in victor_tools.TOOLS and tool not in allowed_extra:
            observations += f"\n[{tool}] ERREUR : outil non autorisé pour ce profil"
            actions.append({"tool": tool, "args": data.get("args") or {}, "error": "Outil non autorisé pour votre profil"})
            continue
        try:
            output = run_tool(db, principal, str(tool), data.get("args") or {})
            action = {"tool": tool, "args": data.get("args") or {}, "result": output}
            observations += f"\n[{tool}] {_summary(output)}"
        except (ValidationFailed, Forbidden, NotFound, ValueError) as exc:
            err = getattr(exc, "message", str(exc))
            action = {"tool": tool, "args": data.get("args") or {}, "error": err}
            observations += f"\n[{tool}] ERREUR : {err}"
        actions.append(action)
        yield "step", action
    reply = LinaMessage(tenant_id=tenant_id, conversation_id=conv.id, role="assistant",
                        content=message or "Je n'ai pas pu traiter la demande.", citations=[],
                        meta={"assistant": "victor", "actions": actions, "pending_actions": pending, "credits": credits})
    db.add(reply)
    if conv.title == "Nouvelle conversation":
        conv.title = text[:120]
    db.flush()
    yield "done", reply


def ask(db: Session, principal: Any, conv: LinaConversation, text: str, context: dict[str, Any] | None = None) -> LinaMessage:
    reply = None
    for kind, payload in ask_iter(db, principal, conv, text, context):
        if kind == "done":
            reply = payload
    assert reply is not None
    return reply


def resolve_action(db: Session, principal: Any, message: LinaMessage, action_id: str, approve: bool) -> dict[str, Any]:
    """Run (or reject) an action Victor proposed — with the user's permissions at confirmation time."""
    import copy

    from app.services import victor_tools

    pending = copy.deepcopy(list(message.meta.get("pending_actions") or []))
    action = next((a for a in pending if a["id"] == action_id), None)
    if action is None:
        raise NotFound("Action introuvable")
    if action["status"] != "pending":
        raise ValidationFailed("Cette action a déjà été traitée", code="action_handled")
    if approve:
        tool = victor_tools.allowed(db, principal).get(action["tool"])
        if tool is None:
            raise Forbidden("Cette action n'est plus autorisée pour votre profil")
        try:
            action["result"] = tool.run(db, principal, action["args"])
            action["status"] = "done"
        except (ValidationFailed, Forbidden, NotFound, ValueError, KeyError) as exc:
            action["status"], action["error"] = "failed", getattr(exc, "message", str(exc))
    else:
        action["status"] = "rejected"
    action["handled_at"] = datetime.now().isoformat()
    message.meta = {**message.meta, "pending_actions": pending}
    db.flush()
    return action


def user_name(db: Session, user_id: uuid.UUID) -> str | None:
    return db.scalar(select(User.full_name).where(User.id == user_id))
