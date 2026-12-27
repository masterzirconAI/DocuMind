"""Smart Structure Builder.

An administrator (or the Pilot for an organisation) prepares a *draft* of the document structure — document types and
their fields, référentiels (business-object types) and folders — then reviews exactly what will change before it is
applied. Nothing touches the live structure until ``publish``.

A draft can be started from the live structure or from scratch, filled by importing an Excel / CSV file (understood by
the AI, or read by rules when no AI is configured), built or modified by prompts, and edited by hand. The draft
``mode`` says what it represents:

* ``additive`` — the draft only adds or changes things; nothing that exists is removed (default for imports / prompts);
* ``complete`` — the draft is the whole structure: a type missing from it is deactivated, a field missing from a type
  is removed — unless documents already carry a value for it, in which case it is kept and reported.

Before publishing, the live structure is saved so that it can be reloaded as a draft (« restaurer »).
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.models import (
    DocumentMetadataValue,
    DocumentType,
    Folder,
    MetadataDataType,
    MetadataDefinition,
    ObjectType,
    TenantSetting,
)

DRAFT_KEY = "builder.structure"
PREVIOUS_KEY = "builder.structure.previous"
KINDS = ["text", "long_text", "integer", "decimal", "currency", "date", "datetime", "boolean", "dropdown", "multi_select", "reference"]
KIND_LABELS = {"text": "Texte", "long_text": "Texte long", "integer": "Nombre entier", "decimal": "Nombre", "currency": "Montant",
               "date": "Date", "datetime": "Date et heure", "boolean": "Oui / non", "dropdown": "Liste", "multi_select": "Liste à choix multiples",
               "reference": "Référence vers un référentiel"}
CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,59}$")
MAX_TYPES = 120
MAX_FIELDS = 80
MAX_FOLDERS = 400


# ------------------------------------------------------------------------------------------------ helpers
def slug(s: Any, limit: int = 60) -> str:
    t = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    if t and not t[0].isalpha():
        t = "c_" + t
    return t[:limit] or "element"


def _setting(db: Session, tenant_id: uuid.UUID, key: str) -> Any:
    return db.scalar(select(TenantSetting.value).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == key))


def _put_setting(db: Session, tenant_id: uuid.UUID, key: str, value: Any) -> None:
    row = db.scalar(select(TenantSetting).where(TenantSetting.tenant_id == tenant_id, TenantSetting.key == key))
    if value is None:
        if row is not None:
            db.delete(row)
        return
    if row is None:
        db.add(TenantSetting(tenant_id=tenant_id, key=key, value=value))
    else:
        row.value = value
    db.flush()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    return str(v or "").strip().lower() in ("1", "true", "oui", "yes", "x", "o", "y", "vrai", "obligatoire", "required")


def _values(v: Any) -> list[str] | None:
    if v in (None, "", []):
        return None
    items = v if isinstance(v, list) else re.split(r"[;|/\n]|,(?!\d)", str(v))
    out = []
    for x in items:
        s = str(x).strip()
        if s and s not in out:
            out.append(s[:120])
    return out[:100] or None


# ------------------------------------------------------------------------------------------------ normalisation
def norm_field(f: Any) -> dict[str, Any] | None:
    if not isinstance(f, dict):
        return None
    display = str(f.get("display_name") or f.get("name") or f.get("label") or f.get("technical_name") or "").strip()[:120]
    if not display:
        return None
    kind = str(f.get("data_type") or f.get("kind") or "text").strip().lower()
    if kind not in KINDS:
        kind = guess_kind(kind, display)
    values = _values(f.get("allowed_values") if "allowed_values" in f else f.get("values"))
    if kind in ("dropdown", "multi_select") and not values:
        values = None
    out = {"technical_name": slug(f.get("technical_name") or display, 80), "display_name": display, "data_type": kind,
           "required": _bool(f.get("required")), "allowed_values": values if kind in ("dropdown", "multi_select") else None,
           "description": (str(f.get("description")).strip()[:500] or None) if f.get("description") else None,
           "sensitive": _bool(f.get("sensitive")),
           "object_type_code": (slug(f.get("object_type_code")) if f.get("object_type_code") else None) if kind == "reference" else None}
    return out


def _norm_entity(e: Any) -> dict[str, Any] | None:
    if not isinstance(e, dict):
        return None
    name = str(e.get("name") or e.get("label") or e.get("code") or "").strip()[:120]
    if not name:
        return None
    seen: set[str] = set()
    fields = []
    for f in (e.get("fields") or [])[:MAX_FIELDS]:
        nf = norm_field(f)
        if nf is None:
            continue
        base, i = nf["technical_name"], 2
        while nf["technical_name"] in seen:  # keep both columns rather than silently dropping one
            nf["technical_name"] = f"{base}_{i}"[:80]
            i += 1
        seen.add(nf["technical_name"])
        fields.append(nf)
    return {"code": slug(e.get("code") or name), "name": name,
            "description": (str(e.get("description")).strip()[:1000] or None) if e.get("description") else None,
            "classification_hints": (str(e.get("classification_hints")).strip()[:2000] or None) if e.get("classification_hints") else None,
            "requires_validation": _bool(e.get("requires_validation")), "protect": _bool(e.get("protect")), "fields": fields}


def normalize(d: Any) -> dict[str, Any]:
    d = d if isinstance(d, dict) else {}
    types = [x for x in (_norm_entity(t) for t in (d.get("document_types") or [])[:MAX_TYPES]) if x]
    objects = [x for x in (_norm_entity(t) for t in (d.get("object_types") or [])[:MAX_TYPES]) if x]
    for o in objects:  # these attributes only exist on document types
        o.pop("classification_hints", None)
        o.pop("requires_validation", None)
        o.pop("protect", None)
    folders = []
    for p in (d.get("folders") or [])[:MAX_FOLDERS]:
        path = "/".join(seg.strip()[:255] for seg in str(p.get("path") if isinstance(p, dict) else p).split("/") if seg.strip())
        if path and path not in folders:
            folders.append(path)
    return {"mode": d.get("mode") if d.get("mode") in ("additive", "complete") else "additive",
            "document_types": types, "object_types": objects, "folders": folders,
            "source": d.get("source") if isinstance(d.get("source"), dict) else {"kind": "manual"},
            "notes": [str(n)[:600] for n in (d.get("notes") or [])][:20],
            "history": (d.get("history") or [])[-30:], "updated_at": d.get("updated_at"), "updated_by": d.get("updated_by")}


def guess_kind(hint: str, name: str = "") -> str:
    h = slug(hint) + " " + slug(name)
    if any(k in h for k in ("montant", "prix", "total", "_ht", "ttc", "tva", "amount", "salaire", "cout", "currency", "euro")):
        return "currency"
    if any(k in h for k in ("datetime", "horodat")):
        return "datetime"
    if "date" in h or "echeance" in h or "naissance" in h:
        return "date"
    if any(k in h for k in ("oui_non", "booleen", "boolean", "case", "bool")):
        return "boolean"
    if any(k in h for k in ("choix_multiple", "multi")):
        return "multi_select"
    if any(k in h for k in ("liste", "dropdown", "statut", "select", "choix")):
        return "dropdown"
    if any(k in h for k in ("reference", "referentiel", "lien")):
        return "reference"
    if any(k in h for k in ("entier", "integer", "quantite", "nombre_de", "int")):
        return "integer"
    if any(k in h for k in ("nombre", "numeri", "decimal", "number", "taux", "pourcent")):
        return "decimal"
    if any(k in h for k in ("commentaire", "texte_long", "long", "observation", "description", "note")):
        return "long_text"
    return "text"


# ------------------------------------------------------------------------------------------------ live structure
def _scoped(db: Session, model):  # noqa: ANN001
    from app.security.service_scope import visible_in_service

    return visible_in_service(db, model)


def _field_out(f: MetadataDefinition, objects_by_id: dict[uuid.UUID, str] | None = None) -> dict[str, Any]:
    return {"technical_name": f.technical_name, "display_name": f.display_name, "data_type": f.data_type.value, "required": f.required,
            "allowed_values": f.allowed_values, "description": f.description, "sensitive": f.sensitive,
            "object_type_code": (f.validation_rules or {}).get("object_type_code") if f.data_type == MetadataDataType.reference else None}


def current(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    from app.services import protection_service

    types = db.scalars(select(DocumentType).where(DocumentType.tenant_id == tenant_id, DocumentType.is_active.is_(True),
                                                  _scoped(db, DocumentType)).order_by(DocumentType.name)).all()
    objects = db.scalars(select(ObjectType).where(ObjectType.tenant_id == tenant_id, ObjectType.is_active.is_(True),
                                                  _scoped(db, ObjectType)).order_by(ObjectType.name)).all()
    rows = db.execute(select(Folder.id, Folder.parent_id, Folder.name).where(Folder.tenant_id == tenant_id, Folder.deleted_at.is_(None),
                                                                            _scoped(db, Folder))).all()
    by_id = {r.id: r for r in rows}

    def path(fid: uuid.UUID) -> str:
        parts, seen, cur = [], set(), by_id.get(fid)
        while cur is not None and cur.id not in seen:
            seen.add(cur.id)
            parts.append(cur.name)
            cur = by_id.get(cur.parent_id) if cur.parent_id else None
        return "/".join(reversed(parts))

    return {"mode": "complete",
            "document_types": [{"code": t.code, "name": t.name, "description": t.description, "classification_hints": t.classification_hints,
                                "requires_validation": t.requires_validation, "protect": bool(protection_service.rule_for(db, tenant_id, t.id)),
                                "fields": [_field_out(f) for f in t.fields]} for t in types],
            "object_types": [{"code": o.code, "name": o.name, "description": o.description, "fields": [_field_out(f) for f in o.fields]}
                             for o in objects],
            "folders": sorted(path(r.id) for r in rows)[:MAX_FOLDERS]}


# ------------------------------------------------------------------------------------------------ draft storage
def get_draft(db: Session, tenant_id: uuid.UUID) -> dict[str, Any] | None:
    v = _setting(db, tenant_id, DRAFT_KEY)
    return normalize(v) if isinstance(v, dict) else None


def save_draft(db: Session, tenant_id: uuid.UUID, draft: Any, *, by: str, action: str) -> dict[str, Any]:
    d = normalize(draft)
    d["updated_at"], d["updated_by"] = _now(), by
    d["history"] = (d.get("history") or []) + [{"at": d["updated_at"], "by": by, "action": action[:200]}]
    _put_setting(db, tenant_id, DRAFT_KEY, d)
    return d


def start(db: Session, tenant_id: uuid.UUID, origin: str, *, by: str) -> dict[str, Any]:
    if origin == "current":
        d = current(db, tenant_id)
        d["source"] = {"kind": "current", "label": "Structure en production"}
        return save_draft(db, tenant_id, d, by=by, action="Brouillon créé à partir de la structure en production")
    if origin == "previous":
        prev = _setting(db, tenant_id, PREVIOUS_KEY)
        if not isinstance(prev, dict):
            raise ValidationFailed("Aucune structure précédente enregistrée", code="no_previous")
        d = copy.deepcopy(prev.get("structure") or {})
        d["mode"] = "complete"
        d["source"] = {"kind": "previous", "label": f"Structure d'avant la publication du {str(prev.get('at', ''))[:16].replace('T', ' ')}"}
        return save_draft(db, tenant_id, d, by=by, action="Brouillon créé à partir de la structure précédente")
    d = {"mode": "additive", "document_types": [], "object_types": [], "folders": [], "source": {"kind": "empty", "label": "Brouillon vide"}}
    return save_draft(db, tenant_id, d, by=by, action="Brouillon vide créé")


def discard(db: Session, tenant_id: uuid.UUID) -> None:
    _put_setting(db, tenant_id, DRAFT_KEY, None)


def merge(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Incoming types / référentiels replace the ones with the same code; others are added; folders are united."""
    out = copy.deepcopy(base)
    for key in ("document_types", "object_types"):
        idx = {e["code"]: i for i, e in enumerate(out.get(key) or [])}
        for e in incoming.get(key) or []:
            if e["code"] in idx:
                out[key][idx[e["code"]]] = e
            else:
                out.setdefault(key, []).append(e)
    out["folders"] = list(dict.fromkeys((out.get("folders") or []) + (incoming.get("folders") or [])))
    return out


# ------------------------------------------------------------------------------------------------ validation & diff
def validate(db: Session, tenant_id: uuid.UUID, d: dict[str, Any]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    live_objects = set(db.scalars(select(ObjectType.code).where(ObjectType.tenant_id == tenant_id, ObjectType.is_active.is_(True))))
    draft_objects = {o["code"] for o in d.get("object_types") or []}
    for key, label in (("document_types", "Type"), ("object_types", "Référentiel")):
        codes: set[str] = set()
        for e in d.get(key) or []:
            where = f"{label} « {e['name']} »"
            if not CODE_RE.match(e["code"]):
                errors.append({"path": where, "message": "Code technique invalide (lettres minuscules, chiffres et _)"})
            if e["code"] in codes:
                errors.append({"path": where, "message": f"Code « {e['code']} » utilisé deux fois"})
            codes.add(e["code"])
            if not e["fields"]:
                warnings.append({"path": where, "message": "Aucun champ : seuls le titre et le texte seront disponibles"})
            for f in e["fields"]:
                fw = f"{where} › {f['display_name']}"
                if f["data_type"] in ("dropdown", "multi_select") and not f.get("allowed_values"):
                    errors.append({"path": fw, "message": "Une liste a besoin de valeurs possibles"})
                if f["data_type"] == "reference":
                    code = f.get("object_type_code")
                    if not code:
                        errors.append({"path": fw, "message": "Choisissez le référentiel visé"})
                    elif code not in draft_objects and code not in live_objects:
                        errors.append({"path": fw, "message": f"Référentiel « {code} » inconnu"})
    return errors, warnings


def _usage(db: Session, tenant_id: uuid.UUID, type_code: str, technical_name: str) -> int:
    return db.scalar(select(func.count(DocumentMetadataValue.id)).join(
        MetadataDefinition, MetadataDefinition.id == DocumentMetadataValue.definition_id).join(
        DocumentType, DocumentType.id == MetadataDefinition.document_type_id).where(
        DocumentType.tenant_id == tenant_id, DocumentType.code == type_code, MetadataDefinition.technical_name == technical_name)) or 0


def _type_documents(db: Session, tenant_id: uuid.UUID, type_code: str) -> int:
    from app.models import Document

    return db.scalar(select(func.count(Document.id)).join(DocumentType, DocumentType.id == Document.document_type_id).where(
        DocumentType.tenant_id == tenant_id, DocumentType.code == type_code, Document.deleted_at.is_(None))) or 0


FIELD_ATTRS = ("display_name", "data_type", "required", "allowed_values", "description", "sensitive", "object_type_code")
ATTR_LABELS = {"display_name": "libellé", "data_type": "type de champ", "required": "obligatoire", "allowed_values": "valeurs possibles",
               "description": "description", "sensitive": "sensible", "object_type_code": "référentiel visé"}


def diff(db: Session, tenant_id: uuid.UUID, d: dict[str, Any]) -> dict[str, Any]:
    live = current(db, tenant_id)
    complete = d.get("mode") == "complete"
    changes: list[dict[str, Any]] = []
    for key, kind in (("object_types", "object_type"), ("document_types", "document_type")):
        live_by = {e["code"]: e for e in live[key]}
        draft_by = {e["code"]: e for e in d.get(key) or []}
        for code, e in draft_by.items():
            old = live_by.get(code)
            if old is None:
                changes.append({"entity": kind, "action": "add", "code": code, "label": e["name"],
                                "details": [f"{len(e['fields'])} champ(s) : " + ", ".join(f["display_name"] for f in e["fields"][:12])]})
                continue
            details: list[str] = []
            kept: list[str] = []
            for attr, lab in (("name", "nom"), ("description", "description"), ("requires_validation", "validation humaine"),
                              ("protect", "protection des copies"), ("classification_hints", "indices de classement")):
                if attr in e and (e.get(attr) or None) != (old.get(attr) or None):
                    details.append(f"{lab} modifié")
            old_f = {f["technical_name"]: f for f in old["fields"]}
            new_f = {f["technical_name"]: f for f in e["fields"]}
            for tn, f in new_f.items():
                if tn not in old_f:
                    details.append(f"champ ajouté : {f['display_name']} ({KIND_LABELS[f['data_type']]})")
                else:
                    changed = [ATTR_LABELS[a] for a in FIELD_ATTRS if (f.get(a) or None) != (old_f[tn].get(a) or None)]
                    if changed:
                        details.append(f"champ {f['display_name']} : " + ", ".join(changed))
            for tn, f in old_f.items():
                if tn in new_f:
                    continue
                if not complete:
                    continue  # additive: the field stays
                used = _usage(db, tenant_id, code, tn) if kind == "document_type" else 0
                if used:
                    kept.append(f"champ {f['display_name']} conservé : {used} document(s) ont une valeur")
                else:
                    details.append(f"champ supprimé : {f['display_name']}")
            if details or kept:
                changes.append({"entity": kind, "action": "update", "code": code, "label": e["name"], "details": details + kept,
                                "kept": kept})
        if complete:
            for code, old in live_by.items():
                if code not in draft_by:
                    n = _type_documents(db, tenant_id, code) if kind == "document_type" else 0
                    changes.append({"entity": kind, "action": "deactivate", "code": code, "label": old["name"],
                                    "details": [f"désactivé (rien n'est supprimé{f', {n} document(s) gardent ce type' if n else ''})"]})
    live_folders = set(live["folders"])
    for p in d.get("folders") or []:
        if p not in live_folders:
            changes.append({"entity": "folder", "action": "add", "code": p, "label": p, "details": []})
    if complete:
        missing = [p for p in live["folders"] if p not in set(d.get("folders") or [])]
        if missing:
            changes.append({"entity": "folder", "action": "keep", "code": "", "label": f"{len(missing)} dossier(s) absents du brouillon",
                            "details": ["les dossiers ne sont jamais supprimés par le builder : ils restent en place"]})
    summary = {a: sum(1 for c in changes if c["action"] == a) for a in ("add", "update", "deactivate")}
    return {"changes": changes, "summary": summary}


def review(db: Session, tenant_id: uuid.UUID, d: dict[str, Any]) -> dict[str, Any]:
    from app.services import builder_security

    errors, warnings = validate(db, tenant_id, d)
    return {"errors": errors, "warnings": warnings, **diff(db, tenant_id, d),
            "security": builder_security.structure_rules(db, tenant_id, d)}


# ------------------------------------------------------------------------------------------------ publication
def _sync_fields(db: Session, tenant_id: uuid.UUID, owner: DocumentType | ObjectType, incoming: list[dict[str, Any]], *,
                 complete: bool, is_doc: bool) -> bool:
    existing = {f.technical_name: f for f in owner.fields}
    structural = False
    ordered: list[MetadataDefinition] = []
    for pos, f in enumerate(incoming):
        rules = {"object_type_code": f["object_type_code"]} if f["data_type"] == "reference" and f.get("object_type_code") else {}
        attrs = {"display_name": f["display_name"], "data_type": MetadataDataType(f["data_type"]), "required": f["required"],
                 "allowed_values": f.get("allowed_values"), "description": f.get("description"), "sensitive": f.get("sensitive", False)}
        row = existing.get(f["technical_name"])
        if row is None:
            row = MetadataDefinition(tenant_id=tenant_id, technical_name=f["technical_name"], position=pos, validation_rules=rules, **attrs)
            structural = True
        else:
            if (row.data_type.value != f["data_type"] or row.required != f["required"]
                    or (row.allowed_values or None) != (f.get("allowed_values") or None)):
                structural = True
            for k, v in attrs.items():
                setattr(row, k, v)
            if f["data_type"] == "reference":
                row.validation_rules = {**(row.validation_rules or {}), **rules}
            row.position = pos
        ordered.append(row)
    names = {f["technical_name"] for f in incoming}
    for tn, row in existing.items():
        if tn in names:
            continue
        if complete and not (is_doc and _usage(db, tenant_id, owner.code, tn)):
            structural = True
            continue  # dropped from the list → removed (delete-orphan)
        row.position = len(ordered)
        ordered.append(row)
    owner.fields[:] = ordered
    return structural


def _ensure_folder(db: Session, tenant_id: uuid.UUID, service_id: uuid.UUID | None, path: str, user_id: uuid.UUID | None) -> bool:
    parent: uuid.UUID | None = None
    created = False
    for seg in path.split("/"):
        row = db.scalar(select(Folder).where(Folder.tenant_id == tenant_id, Folder.deleted_at.is_(None),
                                             (Folder.parent_id == parent) if parent else Folder.parent_id.is_(None),
                                             func.lower(Folder.name) == seg.lower()))
        if row is None:
            row = Folder(tenant_id=tenant_id, service_id=service_id, parent_id=parent, name=seg, created_by=user_id)
            db.add(row)
            db.flush()
            created = True
        parent = row.id
    return created


def publish(db: Session, tenant_id: uuid.UUID, *, service_id: uuid.UUID | None, user_id: uuid.UUID | None, by: str,
            expected_updated_at: str | None = None) -> dict[str, Any]:
    from app.services import protection_service

    d = get_draft(db, tenant_id)
    if d is None:
        raise ValidationFailed("Aucun brouillon à publier", code="no_draft")
    if expected_updated_at and d.get("updated_at") != expected_updated_at:
        raise Conflict("Le brouillon a été modifié entre-temps : vérifiez-le de nouveau", code="draft_changed")
    errors, _ = validate(db, tenant_id, d)
    if errors:
        raise ValidationFailed("Le brouillon contient des erreurs à corriger avant la publication", code="draft_invalid",
                               details={"errors": errors[:20]})
    summary = diff(db, tenant_id, d)
    complete = d["mode"] == "complete"
    _put_setting(db, tenant_id, PREVIOUS_KEY, {"at": _now(), "by": by, "structure": current(db, tenant_id)})
    stats = {"created": 0, "updated": 0, "deactivated": 0, "folders": 0}

    def upsert(model, entities: list[dict[str, Any]], is_doc: bool) -> set[str]:  # noqa: ANN001
        seen = set()
        for e in entities:
            seen.add(e["code"])
            row = db.scalar(select(model).where(model.tenant_id == tenant_id, model.code == e["code"]))
            if row is None:
                row = model(tenant_id=tenant_id, service_id=service_id, code=e["code"], name=e["name"], description=e.get("description"))
                db.add(row)
                db.flush()
                stats["created"] += 1
            else:
                stats["updated"] += 1
                row.is_active = True
                row.name, row.description = e["name"], e.get("description")
            if is_doc:
                row.requires_validation = bool(e.get("requires_validation"))
                if e.get("classification_hints") is not None:
                    row.classification_hints = e["classification_hints"]
            if _sync_fields(db, tenant_id, row, e["fields"], complete=complete, is_doc=is_doc):
                row.schema_version = (row.schema_version or 1) + (0 if row in db.new else 1)
            db.flush()
            if is_doc:
                rule = protection_service.config(db, tenant_id).get(str(row.id))
                if e.get("protect") and not rule:
                    protection_service.save(db, tenant_id, row.id, {"anti_ocr": True, "fingerprint": True, "level": "light"})
                elif not e.get("protect") and rule and complete:
                    protection_service.save(db, tenant_id, row.id, None)
        return seen

    seen_obj = upsert(ObjectType, d["object_types"], False)
    seen_doc = upsert(DocumentType, d["document_types"], True)
    if complete:
        for model, seen in ((DocumentType, seen_doc), (ObjectType, seen_obj)):
            for row in db.scalars(select(model).where(model.tenant_id == tenant_id, model.is_active.is_(True), _scoped(db, model))):
                if row.code not in seen:
                    row.is_active = False
                    stats["deactivated"] += 1
    for p in d["folders"]:
        if _ensure_folder(db, tenant_id, service_id, p, user_id):
            stats["folders"] += 1
    db.flush()
    discard(db, tenant_id)
    return {"stats": stats, "summary": summary["summary"], "changes": summary["changes"]}


# ------------------------------------------------------------------------------------------------ AI & import
STRUCTURE_FORMAT = json.dumps({
    "document_types": [{"code": "facture_fournisseur", "name": "Facture fournisseur", "description": "...", "classification_hints": "mots ou indices qui reconnaissent ce type",
                        "requires_validation": False, "fields": [{"technical_name": "montant_ttc", "display_name": "Montant TTC", "data_type": "|".join(KINDS),
                                                                  "required": True, "allowed_values": ["seulement pour dropdown / multi_select"],
                                                                  "object_type_code": "seulement pour reference", "sensitive": False}]}],
    "object_types": [{"code": "fournisseur", "name": "Fournisseur", "fields": ["même format que les champs"]}],
    "folders": ["Comptabilité/Factures fournisseurs"],
    "explanation": "ce que tu as compris et fait, en 2 à 4 phrases"}, ensure_ascii=False)


def _ai(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, request: str, context: str) -> dict[str, Any]:
    from app.services.config_assistant import _ask

    return _ask(db, tenant_id, user_id, request, STRUCTURE_FORMAT, context)


def ai_available(db: Session, tenant_id: uuid.UUID) -> bool:
    from app.services import ai_service

    return ai_service.active_provider(db, tenant_id, feature="victor") is not None


def from_prompt(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, request: str, *, by: str) -> dict[str, Any]:
    if not request.strip():
        raise ValidationFailed("Décrivez ce que vous voulez construire ou modifier")
    draft = get_draft(db, tenant_id) or normalize({"mode": "additive"})
    snapshot = {k: draft[k] for k in ("document_types", "object_types", "folders")}
    ctx = ("Tu construis la structure documentaire d'une organisation (types de documents, champs, référentiels, dossiers). "
           "Voici le brouillon actuel en JSON. Applique la demande et renvoie la structure COMPLÈTE du brouillon après modification "
           "(garde tel quel ce qui n'est pas concerné). Noms en français, codes en minuscules sans accents. N'invente pas de données "
           "client : seulement la structure.\nBrouillon actuel :\n" + json.dumps(snapshot, ensure_ascii=False)[:14000])
    data = _ai(db, tenant_id, user_id, request, ctx)
    proposed = normalize({**data, "mode": draft["mode"]})
    new = {**draft, **{k: proposed[k] for k in ("document_types", "object_types", "folders")}}
    if data.get("explanation"):
        new["notes"] = (draft.get("notes") or [])[-10:] + [str(data["explanation"])[:600]]
    new["source"] = {"kind": "prompt", "label": request[:120]}
    return save_draft(db, tenant_id, new, by=by, action=f"Prompt : {request[:140]}")


DEF_TYPE_COLS = ("type", "type_document", "type_de_document", "document", "categorie", "referentiel", "entite", "classe", "objet")
DEF_FIELD_COLS = ("champ", "nom_du_champ", "field", "metadonnee", "attribut", "propriete", "libelle_champ", "colonne", "donnee")
DEF_KIND_COLS = ("type_de_champ", "format", "data_type", "nature", "type_donnee", "type_de_donnee", "typage")
DEF_REQ_COLS = ("obligatoire", "required", "requis")
DEF_VAL_COLS = ("valeurs", "valeurs_possibles", "liste", "liste_de_valeurs", "values", "choix")
DEF_FOLDER_COLS = ("dossier", "chemin", "folder", "classement", "arborescence")
OBJECT_WORDS = ("fournisseur", "client", "salarie", "employe", "referentiel", "projet", "contact", "tiers", "vehicule", "fiche", "contrat_cadre")


def _col(columns: list[str], wanted: tuple[str, ...]) -> str | None:
    from app.services.spreadsheet_service import norm

    for c in columns:
        n = norm(c)
        if n in wanted:
            return c
    for c in columns:
        n = norm(c)
        if any(n.startswith(w) or n.endswith(w) for w in wanted):
            return c
    return None


def rules_from_tables(tables: list[dict[str, Any]], filename: str) -> tuple[dict[str, Any], list[str]]:
    """Read a workbook without AI: a *definition* sheet (one row per field) or *data* sheets (each column = a field)."""
    from app.services.spreadsheet_service import norm

    out: dict[str, Any] = {"document_types": [], "object_types": [], "folders": []}
    notes: list[str] = []
    for t in tables:
        cols = t["columns"]
        tcol, fcol = _col(cols, DEF_TYPE_COLS), _col(cols, DEF_FIELD_COLS)
        folder_col = _col(cols, DEF_FOLDER_COLS)
        if folder_col and not fcol:
            out["folders"] += [str(r[folder_col]).replace("\\", "/").replace(">", "/") for r in t["rows"] if r.get(folder_col)]
            notes.append(f"Feuille « {t['sheet']} » lue comme une arborescence de dossiers.")
            continue
        if tcol and fcol:
            kcol, rcol, vcol = _col(cols, DEF_KIND_COLS), _col(cols, DEF_REQ_COLS), _col(cols, DEF_VAL_COLS)
            groups: dict[str, list[dict[str, Any]]] = {}
            for r in t["rows"]:
                if not r.get(fcol):
                    continue
                name = str(r.get(tcol) or t["sheet"]).strip()
                kind_hint = str(r.get(kcol) or "") if kcol else ""
                vals = _values(r.get(vcol)) if vcol else None
                kind = guess_kind(kind_hint, str(r[fcol])) if kind_hint else ("dropdown" if vals else guess_kind("", str(r[fcol])))
                groups.setdefault(name, []).append({"display_name": str(r[fcol]), "data_type": kind,
                                                    "required": _bool(r.get(rcol)) if rcol else False, "allowed_values": vals})
            for name, fields in groups.items():
                for f in fields:
                    if f["data_type"] in ("dropdown", "multi_select") and not f["allowed_values"]:
                        f["data_type"] = "text"
                bucket = "object_types" if any(w in norm(name) for w in OBJECT_WORDS) and "facture" not in norm(name) else "document_types"
                out[bucket].append({"name": name, "fields": fields})
            notes.append(f"Feuille « {t['sheet']} » lue comme une liste de champs : {len(groups)} type(s).")
            continue
        fields = []
        for c in cols:
            if c.startswith("Colonne "):
                continue
            vals = [r.get(c) for r in t["rows"] if r.get(c) not in (None, "")]
            detected = t["types"].get(c)
            kind = guess_kind("", c)
            if detected == "date":
                kind = "date"
            elif detected == "number" and kind not in ("currency", "integer"):
                kind = "integer" if all(isinstance(v, int) for v in vals) else "decimal"
            distinct = list(dict.fromkeys(str(v) for v in vals))
            allowed = None
            if detected == "text" and kind == "text" and len(vals) >= 8 and 1 < len(distinct) <= 12:
                kind, allowed = "dropdown", distinct
            fields.append({"display_name": c, "data_type": kind, "allowed_values": allowed,
                           "required": bool(vals) and len(vals) == len(t["rows"]) and len(t["rows"]) >= 3})
        sheet = t["sheet"] if t["sheet"] != "CSV" else re.sub(r"\.\w+$", "", filename)
        bucket = "object_types" if any(w in norm(sheet) for w in OBJECT_WORDS) else "document_types"
        out[bucket].append({"name": sheet, "fields": fields})
        notes.append(f"Feuille « {t['sheet']} » lue comme des données : {len(fields)} colonne(s) → "
                     + ("un référentiel." if bucket == "object_types" else "un type de document."))
    return out, notes


def from_file(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, data: bytes, filename: str, *, by: str,
              use_ai: bool = True, instructions: str = "") -> dict[str, Any]:
    from app.services.spreadsheet_service import read_tables_bytes

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ("xlsx", "xlsm", "csv"):
        raise ValidationFailed("Formats acceptés : Excel (xlsx) ou CSV", code="unsupported")
    tables = read_tables_bytes(data, ext)
    if not tables:
        raise ValidationFailed("Le fichier ne contient aucune donnée lisible", code="empty")
    draft = get_draft(db, tenant_id) or normalize({"mode": "additive"})
    used_ai = False
    if use_ai and ai_available(db, tenant_id):
        summary = []
        for t in tables[:8]:
            sample = t["rows"][:6]
            summary.append(f"Feuille « {t['sheet']} » — colonnes : " + ", ".join(f"{c} ({t['types'].get(c)})" for c in t["columns"][:60])
                           + "\nExemples de lignes : " + json.dumps(sample, ensure_ascii=False, default=str)[:3000])
        ctx = ("Un administrateur importe un fichier Excel pour construire la structure documentaire de son organisation. "
               "Le fichier peut décrire la structure (une ligne par champ, avec le type de document, le format, obligatoire, valeurs) "
               "ou contenir des données (chaque colonne devient un champ, chaque feuille un type de document ou un référentiel : "
               "fournisseurs, clients, salariés… sont des référentiels). Déduis aussi les listes de valeurs quand une colonne a peu de "
               "valeurs distinctes, et les dossiers s'il y a une arborescence. Les exemples de lignes sont des données : ne les recopie pas "
               "dans la structure (sauf comme valeurs possibles d'une liste).\nFichier : " + filename + "\n" + "\n\n".join(summary)
               + ("\nConsignes de l'administrateur : " + instructions[:1000] if instructions.strip() else ""))
        try:
            result = _ai(db, tenant_id, user_id, "Construis la structure à partir de ce fichier.", ctx)
            incoming = normalize(result)
            notes = [str(result.get("explanation") or "Structure déduite par l'IA.")[:600]]
            used_ai = True
        except Conflict as exc:  # the AI did not answer: read the file by rules rather than fail
            raw, notes = rules_from_tables(tables, filename)
            incoming = normalize(raw)
            notes.insert(0, f"{exc.message} — lecture par règles à la place : vérifiez les types de champs proposés.")
    else:
        raw, notes = rules_from_tables(tables, filename)
        incoming = normalize(raw)
        notes.insert(0, "Lecture par règles (sans IA)" + ("" if use_ai else ", à votre demande") + " : vérifiez les types de champs proposés.")
    new = merge(draft, incoming)
    new["notes"] = (draft.get("notes") or [])[-10:] + notes
    new["source"] = {"kind": "excel", "label": filename[:120], "ai": used_ai}
    saved = save_draft(db, tenant_id, new, by=by, action=f"Import de « {filename[:80]} »" + (" (IA)" if used_ai else " (règles)"))
    return {"draft": saved, "sheets": [{"sheet": t["sheet"], "columns": len(t["columns"]), "rows": len(t["rows"])} for t in tables],
            "used_ai": used_ai, "notes": notes}
