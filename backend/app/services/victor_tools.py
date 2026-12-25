"""Victor's extended toolset: reading a document, asking Lina, summarising, workflow, processing, delegating to the
specialised agents — each tool gated by the user's permissions and the organisation's modules.

Tools that change data are **never run directly**: Victor proposes them and the user confirms (same rule as agents).
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.models import Document, OcrPage
from app.models.ged import DocumentStatus
from app.security import doc_access
from app.services import ai_service


@dataclass
class VTool:
    name: str
    label: str
    doc: str
    run: Callable[[Session, Any, dict[str, Any]], dict[str, Any]]
    permission: str | None = "document:read"
    module: str | None = None
    mutating: bool = False


def _doc(db: Session, principal: Any, ref: Any) -> Document:
    try:
        doc_id = uuid.UUID(str(ref))
    except (TypeError, ValueError) as exc:
        raise ValidationFailed("document_id invalide") from exc
    doc = db.scalar(select(Document).where(Document.id == doc_id, Document.tenant_id == principal.tenant_id,
                                           Document.deleted_at.is_(None), doc_access.condition(db)))
    if doc is None:
        raise Forbidden("Document introuvable ou hors de votre périmètre")
    return doc


def _ids(args: dict[str, Any]) -> list[str]:
    raw = args.get("document_ids") or ([args["document_id"]] if args.get("document_id") else [])
    return [str(x) for x in raw][:50]


# ------------------------------------------------------------------ read tools
def t_get_document(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    from app.models import DocumentMetadataValue, MetadataDefinition, WorkflowInstance
    from app.models.workflow import InstanceStatus
    from app.services import workflow_service

    doc = _doc(db, principal, args.get("document_id"))
    meta = {d.display_name: v.value for v, d in db.execute(
        select(DocumentMetadataValue, MetadataDefinition).join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
        .where(DocumentMetadataValue.document_id == doc.id)) if v.value not in (None, "")}
    wf = []
    for inst in db.scalars(select(WorkflowInstance).where(WorkflowInstance.document_id == doc.id, WorkflowInstance.status == InstanceStatus.running)):
        state = inst.current_state if inst.kind == "state_machine" else f"étape {inst.current_step}"
        wf.append({"workflow": inst.definition_name, "state": state, "instance_id": str(inst.id),
                   "transitions": [{"key": t["key"], "name": t["name"]} for t in workflow_service.available_transitions(db, inst, principal.user.id)]})
    return {"id": str(doc.id), "title": doc.title, "type": doc.document_type.name if doc.document_type else None,
            "status": doc.status.value, "tags": [t.tag for t in doc.tags][:20], "pages": doc.page_count,
            "created_at": doc.created_at.date().isoformat(), "metadata": meta, "workflows": wf, "link": f"/documents/{doc.id}"}


def t_read_document(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    doc = _doc(db, principal, args.get("document_id"))
    pages = db.execute(select(OcrPage.page_number, OcrPage.text).where(
        OcrPage.document_id == doc.id, OcrPage.version_number == doc.current_version).order_by(OcrPage.page_number)).all()
    return {"id": str(doc.id), "title": doc.title, "text": ai_service.build_document_content([(n, t) for n, t in pages], 6000)}


def t_ask_documents(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    """Delegates to Lina's retrieval (semantic + keyword search) within the user's rights."""
    from app.services import knowledge_service

    question = str(args.get("question") or "")[:500]
    if not question:
        raise ValidationFailed("question manquante")
    ids = _ids(args)
    scope = {"document_ids": [str(_doc(db, principal, i).id) for i in ids]} if ids else None
    hits = knowledge_service.retrieve(db, principal.tenant_id, question, limit=6, scope=scope, user_id=principal.user.id,
                                      key=f"victor:lina:{uuid.uuid4()}")
    return {"by": "Lina", "passages": [{"document_id": str(h.document.id), "title": h.document.title, "page": h.chunk.page_from,
                                        "text": ai_service.neutralise(h.chunk.text, 800)} for h in hits.hits]}


def t_summarize_document(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    """Delegates to the document-summary AI (free tier: it is a processing task)."""
    doc = _doc(db, principal, args.get("document_id"))
    pages = db.execute(select(OcrPage.page_number, OcrPage.text).where(
        OcrPage.document_id == doc.id, OcrPage.version_number == doc.current_version).order_by(OcrPage.page_number)).all()
    if not pages:
        return {"id": str(doc.id), "title": doc.title, "summary": None, "note": "Aucun texte extrait pour ce document."}
    res = ai_service.run_prompt(db, principal.tenant_id, prompt_code="document_summary", feature="document_summary",
                                user_id=principal.user.id, document_id=doc.id, idempotency_key=f"victor:sum:{doc.id}:{uuid.uuid4()}",
                                variables={"document_content": ai_service.build_document_content([(n, t) for n, t in pages], 12000),
                                           "document_type": doc.document_type.name if doc.document_type else "inconnu", "language": "fr"})
    data = res.data or {}
    return {"by": "Lina", "id": str(doc.id), "title": doc.title, "summary": data.get("summary") or res.text[:1500],
            "key_points": data.get("key_points") or [], "missing_information": data.get("missing_information") or []}


def t_my_tasks(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    from app.services import workflow_service

    tasks = workflow_service.open_tasks_for(db, principal.tenant_id, principal.user.id)
    out = []
    for task in tasks[:25]:
        inst = task.instance
        doc = db.scalar(select(Document).where(Document.id == inst.document_id, doc_access.condition(db)))
        if doc is None:
            continue
        out.append({"task_id": str(task.id), "workflow": inst.definition_name, "step": task.step_name, "document_id": str(doc.id),
                    "title": doc.title, "due_at": task.due_at.isoformat() if task.due_at else None})
    return {"total": len(out), "tasks": out, "link": "/tasks"}


def t_pending_processing(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    from app.services import auto_processing

    if not auto_processing.config(db, principal.tenant_id)["enabled"]:
        return {"enabled": False, "total": 0}
    docs = db.scalars(auto_processing.held_query(principal.tenant_id).where(doc_access.condition(db)).limit(25)).all()
    return {"enabled": True, "total": len(docs), "documents": [{"id": str(d.id), "title": d.title, "type": None, "status": d.status.value,
                                                                  "created_at": d.created_at.date().isoformat()} for d in docs],
            "link": "/workspace"}


def t_list_agents(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    from app.models import AIAgent
    from app.services import agent_service

    agent_service.ensure_agents(db, principal.tenant_id)
    agents = db.scalars(select(AIAgent).where(AIAgent.tenant_id == principal.tenant_id, AIAgent.status == "active"))
    return {"agents": [{"code": a.code, "name": a.name, "role": a.role, "description": a.description}
                       for a in agents if agent_service.usable(db, principal, a)[0]]}


def t_delegate(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    """Hand a sub-task to a specialised agent (project manager, document expert, business analyst…)."""
    from app.models import AIAgent, LinaConversation
    from app.services import agent_service

    code = str(args.get("agent") or "").strip()
    task = str(args.get("task") or "").strip()[:2000]
    if not code or not task:
        raise ValidationFailed("agent et task sont obligatoires")
    agent_service.ensure_agents(db, principal.tenant_id)
    agent = db.scalar(select(AIAgent).where(AIAgent.tenant_id == principal.tenant_id, AIAgent.code == code, AIAgent.status == "active"))
    if agent is None:
        raise NotFound("Agent inconnu — appelez list_agents")
    conv = LinaConversation(tenant_id=principal.tenant_id, user_id=principal.user.id, title=f"Victor → {agent.name}: {task[:80]}",
                            scope={"assistant": agent.code, "delegated_by": "victor"})
    db.add(conv)
    db.flush()
    reply = agent_service.ask(db, principal, agent, conv, task)
    return {"by": agent.name, "agent": agent.code, "answer": reply.content[:3000],
            "proposed_actions": [{"tool": a["tool"], "label": a["label"], "args": a["args"]} for a in reply.meta.get("pending_actions") or []],
            "conversation_link": f"/agents?c={conv.id}"}


# ------------------------------------------------------------------ actions (confirmation required)
def t_process_documents(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    from app.services import auto_processing
    from app.workers.celery_app import enqueue_processing

    queued, rerun = [], []
    for ref in _ids(args):
        doc = _doc(db, principal, ref)
        if auto_processing.release(db, doc, by=principal.user.id, mode="auto"):
            queued.append(doc.id)
        elif doc.status in (DocumentStatus.failed, DocumentStatus.uploaded):
            rerun.append(doc.id)
    db.commit()
    for did in queued:
        enqueue_processing(principal.tenant_id, did, priority=True)
    for did in rerun:
        enqueue_processing(principal.tenant_id, did, force=True, priority=True)
    return {"processed": len(queued) + len(rerun)}


def t_start_workflow(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    from app.models import WorkflowDefinition
    from app.services import workflow_service

    doc = _doc(db, principal, args.get("document_id"))
    name = str(args.get("workflow") or "").strip().lower()
    defs = db.scalars(select(WorkflowDefinition).where(WorkflowDefinition.tenant_id == principal.tenant_id,
                                                        WorkflowDefinition.is_active.is_(True))).all()
    d = next((x for x in defs if name and name in (str(x.id), x.name.lower())), None)
    if d is None:
        raise ValidationFailed("Workflow inconnu. Disponibles : " + ", ".join(x.name for x in defs[:15]))
    inst = workflow_service.start(db, doc, d, user_id=principal.user.id)
    return {"workflow": d.name, "instance_id": str(inst.id), "link": f"/documents/{doc.id}"}


def t_apply_transition(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    from app.models import WorkflowInstance
    from app.models.workflow import InstanceStatus
    from app.services import workflow_service

    doc = _doc(db, principal, args.get("document_id"))
    wanted = str(args.get("transition") or "").strip().lower()
    for inst in db.scalars(select(WorkflowInstance).where(WorkflowInstance.document_id == doc.id, WorkflowInstance.status == InstanceStatus.running)):
        for t in workflow_service.available_transitions(db, inst, principal.user.id):
            if wanted in (t["key"].lower(), t["name"].lower()):
                workflow_service.fire(db, inst, t["key"], user_id=principal.user.id, comment=str(args.get("comment") or "")[:1000] or None)
                return {"workflow": inst.definition_name, "transition": t["name"], "link": f"/documents/{doc.id}"}
    raise ValidationFailed("Transition indisponible pour ce document ou pour vous")


def t_add_tags(db: Session, principal: Any, args: dict[str, Any]) -> dict[str, Any]:
    from app.models import DocumentTag

    tags = [str(t).strip().lower()[:60] for t in (args.get("tags") or []) if str(t).strip()][:10]
    if not tags:
        raise ValidationFailed("tags manquants")
    n = 0
    for ref in _ids(args):
        doc = _doc(db, principal, ref)
        have = {t.tag for t in doc.tags}
        for tag in tags:
            if tag not in have:
                doc.tags.append(DocumentTag(tenant_id=doc.tenant_id, tag=tag))
                n += 1
    db.flush()
    return {"added": n, "tags": tags}


TOOLS: dict[str, VTool] = {t.name: t for t in [
    VTool("get_document", "Fiche du document", "get_document(document_id) : propriétés, métadonnées, état du workflow et transitions possibles.", t_get_document),
    VTool("read_document", "Lecture du document", "read_document(document_id) : texte extrait (6 000 caractères max).", t_read_document),
    VTool("ask_documents", "Question à Lina", "ask_documents(question, document_ids?) : Lina cherche les passages pertinents (avec sources), éventuellement dans des documents précis.", t_ask_documents, module="ai"),
    VTool("summarize_document", "Résumé par Lina", "summarize_document(document_id) : résumé, points clés et informations manquantes.", t_summarize_document, module="ai"),
    VTool("my_tasks", "Mes tâches", "my_tasks() : tâches de workflow qui attendent l'utilisateur.", t_my_tasks, permission="workflow:read", module="workflows"),
    VTool("pending_processing", "Documents en attente", "pending_processing() : documents en attente de traitement (traitement automatique).", t_pending_processing),
    VTool("list_agents", "Agents disponibles", "list_agents() : agents IA spécialisés que l'utilisateur peut solliciter.", t_list_agents, permission="ai_assistant:read", module="agents"),
    VTool("delegate", "Délégation à un agent", "delegate(agent: code, task) : confie une sous-tâche à un agent spécialisé et renvoie sa réponse.", t_delegate, permission="ai_assistant:read", module="agents"),
    VTool("process_documents", "Traiter des documents", "process_documents(document_ids) : classement automatique, OCR et extraction des métadonnées.", t_process_documents, permission="document:update", mutating=True),
    VTool("start_workflow", "Démarrer un workflow", "start_workflow(document_id, workflow: nom) : lance un circuit sur le document.", t_start_workflow, permission="document:update", module="workflows", mutating=True),
    VTool("apply_transition", "Faire avancer le workflow", "apply_transition(document_id, transition: nom ou clé, comment?) : applique une transition autorisée.", t_apply_transition, permission="workflow:read", module="workflows", mutating=True),
    VTool("add_tags", "Ajouter des tags", "add_tags(document_ids, tags) : ajoute des mots-clés aux documents.", t_add_tags, permission="document:update", mutating=True),
]}


def allowed(db: Session, principal: Any) -> dict[str, VTool]:
    from app.services.license_service import module_enabled

    out = {}
    for t in TOOLS.values():
        if t.permission and t.permission not in principal.permissions:
            continue
        if t.module and not module_enabled(db, principal.tenant_id, t.module):
            continue
        out[t.name] = t
    return out
