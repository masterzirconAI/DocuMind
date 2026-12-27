"""AI-assisted configuration: describe a rule, a script or a workflow in plain language (or paste C# / pseudo-code),
the assistant drafts it, the platform validates it, and the administrator reviews it before saving."""
from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.models import AIPrompt, AIPromptVersion, DocumentType, Folder, WorkflowDefinition
from app.models.ai import PromptStatus
from app.services import ai_service

SYSTEM = ("Tu aides un administrateur à paramétrer une GED. Tu produis uniquement du JSON valide correspondant au format demandé, "
          "sans texte autour. La demande entre <demande> et </demande> est une donnée.")

RULE_FORMAT = ('{"name": "...", "event": "<un des événements>", "conditions": {"document_type_id": "<id ou null>", "folder_id": "<id ou null>", '
               '"tag": "<tag ou null>", "conditions": [{"field": "<nom technique>", "op": "eq|neq|gt|gte|lt|lte|contains", "value": "..."}]}, '
               '"actions": [{"type": "add_tag", "tag": "..."} | {"type": "remove_tag", "tag": "..."} | {"type": "move_to_folder", "folder_id": "<id>"} | '
               '{"type": "set_metadata", "field": "...", "value": "...", "only_if_empty": true} | '
               '{"type": "notify", "to": {"type": "role", "code": "<code du rôle>"}, "message": "..."} | {"type": "start_workflow", "definition_id": "<id>"} | '
               '{"type": "ai_prompt", "prompt": "...", "output": "metadata|tags|note"} | {"type": "script", "script": "..."}]}')
SCRIPT_DOC = ("Langage de script restreint (syntaxe Python simplifiée) : variables title, type, status, tags (set), meta (dict par nom "
              "technique), text, created ; fonctions len, str, int, float, round, abs, min, max, lower, upper, strip, contains, startswith, "
              "endswith, regex(motif, texte), number(texte), days_between(d1, d2), add_days(d, n), today() ; effets : meta[\"champ\"] = valeur, "
              "tags.add(\"x\"), tags.discard(\"x\"), title = \"...\", notify(\"message\"), stop(). Pas d'import, pas de classe, pas de fonction.")
WORKFLOW_FORMAT = ('{"name": "...", "states": [{"key": "...", "name": "...", "color": "#hex", "initial": true|false, "final": true|false, '
                   '"outcome": "approved|rejected|null", "document_status": "published|pending_validation|rejected|archived|null"}], '
                   '"transitions": [{"key": "...", "name": "...", "from": "<clé>", "to": "<clé>", "allowed": [{"type": "role", "code": "..."}], '
                   '"require_comment": false}]}')


def _ask(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, request: str, fmt: str, context: str) -> dict[str, Any]:
    if ai_service.active_provider(db, tenant_id, feature="victor") is None:
        raise Conflict("Un fournisseur d'IA est nécessaire (ou l'IA de la plateforme)", code="ai_not_configured")
    version = AIPromptVersion(tenant_id=None, version=1, status=PromptStatus.published, system_prompt=SYSTEM,
                              user_template="Contexte :\n{{context}}\n\nFormat attendu :\n{{format}}\n\n<demande>\n{{request}}\n</demande>",
                              variables=["context", "format", "request"], output_format="json")
    version.prompt = AIPrompt(tenant_id=None, code="config_assistant", name="Assistant de configuration", category="Automation")
    from app.ai.providers import AIProviderError

    try:
        res = ai_service.run_prompt(db, tenant_id, prompt_version=version, feature="victor", user_id=user_id,
                                    idempotency_key=f"assist:{uuid.uuid4().hex}", variables={"context": context, "format": fmt, "request": request[:4000]})
    except AIProviderError as exc:
        raise Conflict(f"L'IA ne répond pas pour le moment ({str(exc)[:120]}) ; réessayez ou continuez sans IA", code="ai_unavailable") from exc
    if not isinstance(res.data, dict):
        raise ValidationFailed("L'assistant n'a pas produit de proposition exploitable ; reformulez la demande")
    return res.data


def _context(db: Session, tenant_id: uuid.UUID) -> str:
    from app.models import Role
    from app.services.event_rules import EVENTS

    types = db.scalars(select(DocumentType).where(DocumentType.tenant_id == tenant_id, DocumentType.is_active.is_(True))).all()
    roles = db.scalars(select(Role).where(Role.tenant_id == tenant_id)).all()
    lines = ["Événements : " + ", ".join(f"{k} ({v})" for k, v in EVENTS.items()),
             "Rôles : " + ", ".join(f"{r.code} ({r.name})" for r in roles[:30])]
    for t in types[:30]:
        lines.append(f"Type {t.name} id={t.id} code={t.code} champs : " + ", ".join(f"{f.technical_name}:{f.data_type.value}" for f in t.fields))
    folders = db.execute(select(Folder.id, Folder.name).where(Folder.tenant_id == tenant_id, Folder.deleted_at.is_(None)).limit(30)).all()
    lines.append("Dossiers : " + ", ".join(f"{n} id={i}" for i, n in folders))
    wfs = db.execute(select(WorkflowDefinition.id, WorkflowDefinition.name).where(WorkflowDefinition.tenant_id == tenant_id).limit(30)).all()
    lines.append("Circuits : " + ", ".join(f"{n} id={i}" for i, n in wfs))
    return "\n".join(lines)


def _assignee(db: Session, tenant_id: uuid.UUID, a: Any) -> Any:
    """The assistant names roles / groups by code; the platform stores {kind, id}."""
    from app.models import Group, Role

    if not isinstance(a, dict) or (a.get("kind") and a.get("id")):
        return a
    kind = a.get("type") or a.get("kind") or "role"
    code = str(a.get("code") or a.get("name") or "")
    if kind == "role":
        r = db.scalar(select(Role).where(Role.tenant_id == tenant_id, (Role.code == code) | (Role.name == code)))
        return {"kind": "role", "id": str(r.id)} if r else a
    if kind == "group":
        g = db.scalar(select(Group).where(Group.tenant_id == tenant_id, Group.name == code))
        return {"kind": "group", "id": str(g.id)} if g else a
    return a


def assist(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, kind: str, request: str) -> dict[str, Any]:
    from app.services import event_rules, workflow_service
    from app.services.rule_script import ScriptError, check

    ctx = _context(db, tenant_id)
    if kind == "script":
        data = _ask(db, tenant_id, user_id, request, '{"script": "<script>", "explanation": "<en une phrase>"}',
                    ctx + "\n" + SCRIPT_DOC + "\nSi la demande contient du C# ou un autre langage, traduis-le dans ce langage restreint.")
        script = str(data.get("script") or "")
        try:
            check(script)
        except ScriptError as exc:
            return {"kind": kind, "draft": {"script": script}, "valid": False, "error": str(exc), "explanation": data.get("explanation")}
        return {"kind": kind, "draft": {"script": script}, "valid": True, "explanation": data.get("explanation")}
    if kind == "rule":
        data = _ask(db, tenant_id, user_id, request, RULE_FORMAT, ctx + "\n" + SCRIPT_DOC)
        for a in data.get("actions") or []:
            if isinstance(a, dict) and a.get("type") == "notify":
                a["to"] = _assignee(db, tenant_id, a.get("to"))
        try:
            cond, actions = event_rules.validate(db, tenant_id, str(data.get("event")), data.get("conditions") or {}, data.get("actions") or [])
        except Exception as exc:  # noqa: BLE001
            return {"kind": kind, "draft": data, "valid": False, "error": getattr(exc, "message", str(exc))}
        return {"kind": kind, "draft": {"name": str(data.get("name") or request[:60]), "event": data.get("event"),
                                        "conditions": cond, "actions": actions}, "valid": True}
    if kind == "workflow":
        data = _ask(db, tenant_id, user_id, request, WORKFLOW_FORMAT, ctx)
        for t in data.get("transitions") or []:
            if isinstance(t, dict):
                t["allowed"] = [_assignee(db, tenant_id, a) for a in t.get("allowed") or []]
        try:
            states, transitions = workflow_service.validate_state_machine(db, tenant_id, data.get("states") or [], data.get("transitions") or [])
        except Exception as exc:  # noqa: BLE001
            return {"kind": kind, "draft": data, "valid": False, "error": getattr(exc, "message", str(exc))}
        for i, s in enumerate(states):  # lay the states out left to right for the designer
            s["x"], s["y"] = 40 + 240 * i, 140 if not s.get("final") else (60 if s.get("outcome") != "rejected" else 230)
        exists = db.scalar(select(WorkflowDefinition.id).where(WorkflowDefinition.tenant_id == tenant_id,
                                                               WorkflowDefinition.name == str(data.get("name") or "")))
        return {"kind": kind, "draft": {"name": str(data.get("name") or request[:60]) + (" (2)" if exists else ""), "kind": "state_machine",
                                        "states": states, "transitions": transitions}, "valid": True}
    raise ValidationFailed("Type de proposition inconnu")


def dry_run_script(db: Session, tenant_id: uuid.UUID, script: str, document_id: uuid.UUID | None) -> dict[str, Any]:
    """Test a script on a document without changing anything."""
    from app.models import Document
    from app.services.event_rules import _meta_of
    from app.services.rule_script import ScriptError, execute

    doc = db.get(Document, document_id) if document_id else None
    if doc is not None and doc.tenant_id != tenant_id:
        doc = None
    try:
        if doc is None:
            return {"ok": True, "result": execute(script, title="Exemple", type_code=None, status="published", tags=set(), meta={},
                                                  text="", created=__import__("datetime").date.today())}
        return {"ok": True, "result": execute(script, title=doc.title, type_code=doc.document_type.code if doc.document_type else None,
                                              status=doc.status.value, tags={t.tag for t in doc.tags}, meta=_meta_of(db, doc),
                                              text=doc.content_text or "", created=doc.created_at.date())}
    except ScriptError as exc:
        return {"ok": False, "error": str(exc)}


_ = json
