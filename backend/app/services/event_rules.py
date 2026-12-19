"""Event handlers configured by tenant administrators: « when <event> on a document matching <conditions>, do <actions> ».

Actions run in the same transaction as the event, with system rights, and never trigger other rules
(no cascades, no loops). Every execution is logged in ``event_rule_runs``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import DomainError, ValidationFailed
from app.core.logging import get_logger
from app.models import (
    Document,
    DocumentMetadataValue,
    DocumentTag,
    DocumentType,
    EventRule,
    EventRuleRun,
    Folder,
    MetadataDefinition,
    WorkflowDefinition,
)
from app.repositories.base import get_owned

log = get_logger(__name__)

EVENTS = {
    "document.created": "À la création (dépôt, connecteur)",
    "document.updated": "À la modification (titre, dossier, type, tags)",
    "document.metadata_changed": "Au changement de métadonnées",
    "document.published": "À la publication",
    "document.opened": "À l'ouverture",
    "document.downloaded": "Au téléchargement",
    "document.deleted": "À la suppression (corbeille)",
    "document.signed": "À la signature complète (tous les signataires)",
    "object.created": "Fiche de référentiel : création",
    "object.updated": "Fiche de référentiel : modification",
    "object.opened": "Fiche de référentiel : ouverture",
    "object.deleted": "Fiche de référentiel : suppression / archivage",
}
OBJECT_ACTIONS = {"notify", "set_metadata"}  # actions that make sense on a reference record
ACTIONS = {
    "add_tag": "Ajouter un tag", "remove_tag": "Retirer un tag", "move_to_folder": "Déplacer dans un dossier",
    "set_metadata": "Renseigner une métadonnée", "notify": "Notifier", "start_workflow": "Lancer un circuit",
}
_GUARD = "event_rules_running"


def validate(db: Session, tenant_id: uuid.UUID, event: str, conditions: dict[str, Any],
             actions: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from app.services.workflow_service import OPS, _check_assignee

    if event not in EVENTS:
        raise ValidationFailed("Unknown event", code="invalid_rule")
    cond: dict[str, Any] = {}
    if conditions.get("document_type_id"):
        cond["document_type_id"] = str(get_owned(db, DocumentType, tenant_id, uuid.UUID(str(conditions["document_type_id"])),
                                                 label="Document type").id)
    if conditions.get("folder_id"):
        cond["folder_id"] = str(get_owned(db, Folder, tenant_id, uuid.UUID(str(conditions["folder_id"])), label="Folder").id)
    if conditions.get("tag"):
        cond["tag"] = str(conditions["tag"]).strip().lower()[:80]
    if conditions.get("object_type_id"):
        from app.models import ObjectType

        cond["object_type_id"] = str(get_owned(db, ObjectType, tenant_id, uuid.UUID(str(conditions["object_type_id"])),
                                               label="Object type").id)
    cond["conditions"] = []
    for c in conditions.get("conditions") or []:
        if not isinstance(c, dict) or c.get("op") not in OPS or not c.get("field"):
            raise ValidationFailed("Invalid metadata condition", code="invalid_rule")
        cond["conditions"].append({"field": str(c["field"])[:80], "op": c["op"], "value": c.get("value")})
    if not actions:
        raise ValidationFailed("A rule needs at least one action", code="invalid_rule")
    out = []
    for a in actions:
        kind = a.get("type")
        if kind not in ACTIONS:
            raise ValidationFailed(f"Unknown action '{kind}'", code="invalid_rule")
        if event.startswith("object.") and kind not in OBJECT_ACTIONS:
            raise ValidationFailed("On reference records, only « Notifier » and « Renseigner un attribut » are possible",
                                   code="invalid_rule")
        if kind in ("add_tag", "remove_tag"):
            if not a.get("tag"):
                raise ValidationFailed("The tag is required", code="invalid_rule")
            out.append({"type": kind, "tag": str(a["tag"]).strip().lower()[:80]})
        elif kind == "move_to_folder":
            folder = get_owned(db, Folder, tenant_id, uuid.UUID(str(a.get("folder_id"))), label="Folder")
            out.append({"type": kind, "folder_id": str(folder.id)})
        elif kind == "set_metadata":
            if not a.get("field"):
                raise ValidationFailed("The field is required", code="invalid_rule")
            out.append({"type": kind, "field": str(a["field"])[:80], "value": a.get("value"),
                        "only_if_empty": bool(a.get("only_if_empty", True))})
        elif kind == "notify":
            out.append({"type": kind, "to": _check_assignee(db, tenant_id, a.get("to"), "Notification"),
                        "message": str(a.get("message") or "")[:500]})
        elif kind == "start_workflow":
            wf = get_owned(db, WorkflowDefinition, tenant_id, uuid.UUID(str(a.get("definition_id"))), label="Workflow")
            out.append({"type": kind, "definition_id": str(wf.id)})
    return cond, out


def _matches(db: Session, rule: EventRule, doc: Document) -> bool:
    from app.services.workflow_service import condition_holds

    c = rule.conditions or {}
    if c.get("document_type_id") and str(doc.document_type_id) != c["document_type_id"]:
        return False
    if c.get("folder_id") and str(doc.folder_id) != c["folder_id"]:
        return False
    if c.get("tag") and c["tag"] not in {t.tag for t in doc.tags}:
        return False
    if c.get("conditions"):
        values = dict(db.execute(select(MetadataDefinition.technical_name, DocumentMetadataValue.value)
                                 .join(MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id)
                                 .where(DocumentMetadataValue.document_id == doc.id)).all())
        return all(condition_holds(values.get(x["field"]), x["op"], x.get("value")) for x in c["conditions"])
    return True


def _run_action(db: Session, doc: Document, a: dict[str, Any]) -> str:
    from app.services import metadata_service, workflow_service
    from app.services.notification_service import notify

    kind = a["type"]
    if kind == "add_tag":
        if a["tag"] not in {t.tag for t in doc.tags}:
            doc.tags.append(DocumentTag(tenant_id=doc.tenant_id, tag=a["tag"]))
        return f"tag +{a['tag']}"
    if kind == "remove_tag":
        for t in list(doc.tags):
            if t.tag == a["tag"]:
                doc.tags.remove(t)
        return f"tag -{a['tag']}"
    if kind == "move_to_folder":
        doc.folder_id = uuid.UUID(a["folder_id"])
        return "moved"
    if kind == "set_metadata":
        field = next((f for f in (doc.document_type.fields if doc.document_type else []) if f.technical_name == a["field"]), None)
        if field is None:
            return "field not in this document type"
        row = db.scalar(select(DocumentMetadataValue).where(DocumentMetadataValue.document_id == doc.id,
                                                            DocumentMetadataValue.definition_id == field.id))
        if row is not None and a.get("only_if_empty") and row.value not in (None, "", []):
            return "kept existing value"
        value = metadata_service.coerce_value(field, a.get("value"))
        if row is None:
            row = DocumentMetadataValue(tenant_id=doc.tenant_id, document_id=doc.id, definition_id=field.id)
            db.add(row)
        row.value, row.source = value, "rule"
        return f"{a['field']} set"
    if kind == "notify":
        users = workflow_service.resolve_assignees(db, doc.tenant_id, a["to"])
        notify(db, doc.tenant_id, users, kind="event_rule", title=a.get("message") or f"Document : {doc.title}",
               body=doc.title, link=f"/documents/{doc.id}")
        return f"notified {len(users)}"
    if kind == "start_workflow":
        try:
            wf = get_owned(db, WorkflowDefinition, doc.tenant_id, uuid.UUID(a["definition_id"]), label="Workflow")
        except Exception as exc:
            from app.core.errors import NotFound

            if isinstance(exc, NotFound):
                return "workflow unavailable in this service"
            raise
        workflow_service.start(db, doc, wf, user_id=None, trigger="automatic")
        return "workflow started"
    return "unknown"


def dispatch(db: Session, tenant_id: uuid.UUID, event: str, doc: Document | None) -> int:
    """Run the active rules of ``event`` for ``doc``. Re-entrant calls (from an action) are ignored."""
    if doc is None or db.info.get(_GUARD):
        return 0
    service_scope = (EventRule.service_id.is_(None) if doc.service_id is None else
                     or_(EventRule.service_id.is_(None), EventRule.service_id == doc.service_id))
    rules = db.scalars(select(EventRule).where(EventRule.tenant_id == tenant_id, EventRule.event == event,
                                               EventRule.is_active.is_(True), service_scope)
                       .order_by(EventRule.position)).all()
    if not rules:
        return 0
    db.info[_GUARD] = True
    ran = 0
    try:
        for rule in rules:
            if not _matches(db, rule, doc):
                continue
            results, status = [], "done"
            try:
                with db.begin_nested():
                    for a in rule.actions:
                        results.append(_run_action(db, doc, a))
            except (DomainError, ValueError) as exc:
                status = "error"
                results.append(getattr(exc, "message", str(exc)))
            rule.run_count += 1
            rule.last_run_at = datetime.now(UTC)
            db.add(EventRuleRun(tenant_id=tenant_id, rule_id=rule.id, document_id=doc.id, event=event, status=status,
                                detail={"results": results}))
            ran += 1
        db.flush()
    finally:
        db.info.pop(_GUARD, None)
    return ran


# ------------------------------------------------------------------ reference records (business objects)
def dispatch_object(db: Session, tenant_id: uuid.UUID, event: str, obj: Any) -> int:
    """Run the rules of an ``object.*`` event. Conditions: object type and attribute values."""
    from app.services import workflow_service
    from app.services.notification_service import notify
    from app.services.workflow_service import condition_holds

    if obj is None or db.info.get(_GUARD):
        return 0
    service_id = getattr(obj, "service_id", None)
    service_scope = (EventRule.service_id.is_(None) if service_id is None else
                     or_(EventRule.service_id.is_(None), EventRule.service_id == service_id))
    rules = db.scalars(select(EventRule).where(EventRule.tenant_id == tenant_id, EventRule.event == event,
                                               EventRule.is_active.is_(True), service_scope)
                       .order_by(EventRule.position)).all()
    if not rules:
        return 0
    db.info[_GUARD] = True
    ran = 0
    try:
        for rule in rules:
            c = rule.conditions or {}
            if c.get("object_type_id") and str(obj.object_type_id) != c["object_type_id"]:
                continue
            attrs = obj.attributes or {}
            if not all(condition_holds(attrs.get(x["field"]), x["op"], x.get("value")) for x in c.get("conditions") or []):
                continue
            results, status = [], "done"
            try:
                with db.begin_nested():
                    for a in rule.actions:
                        if a["type"] == "notify":
                            users = workflow_service.resolve_assignees(db, tenant_id, a["to"])
                            notify(db, tenant_id, users, kind="event_rule", title=a.get("message") or f"Fiche : {obj.name}",
                                   body=f"{obj.code} — {obj.name}", link=f"/objects/{obj.id}")
                            results.append(f"notified {len(users)}")
                        elif a["type"] == "set_metadata":
                            if a.get("only_if_empty") and attrs.get(a["field"]) not in (None, "", []):
                                results.append("kept existing value")
                            else:
                                obj.attributes = {**attrs, a["field"]: a.get("value")}
                                results.append(f"{a['field']} set")
            except (DomainError, ValueError) as exc:
                status = "error"
                results.append(getattr(exc, "message", str(exc)))
            rule.run_count += 1
            rule.last_run_at = datetime.now(UTC)
            db.add(EventRuleRun(tenant_id=tenant_id, rule_id=rule.id, document_id=None, event=event, status=status,
                                detail={"object_id": str(obj.id), "object": f"{obj.code} — {obj.name}", "results": results}))
            ran += 1
        db.flush()
    finally:
        db.info.pop(_GUARD, None)
    return ran
