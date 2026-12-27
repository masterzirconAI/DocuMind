"""Smart Workflow Builder.

Same principle as the structure builder: a draft holding one or more state-machine workflows, built by prompts, by
importing a file (Excel / CSV table of steps, BPMN diagram, or a written procedure in Word, PDF or text), or drawn by hand
in the designer. The administrator (or the Pilot) reviews errors, changes and security recommendations, then publishes:
new workflows are created, existing ones get a new version (running instances keep their frozen copy).

Files are understood by rules when their shape allows it (step tables, BPMN) and by the AI otherwise; a written procedure
needs the AI.
"""
from __future__ import annotations

import copy
import io
import json
import re
import uuid
import zipfile
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.models import DocumentType, Group, Role, WorkflowDefinition
from app.services.structure_builder import _now, _put_setting, _setting, slug

DRAFT_KEY = "builder.workflows"
MAX_WORKFLOWS = 20
COLORS = ["#64748b", "#3b82f6", "#8b5cf6", "#f59e0b", "#06b6d4", "#ec4899", "#14b8a6"]
APPROVE_WORDS = ("approuv", "valid", "accept", "accord", "sign", "clos", "termin", "pay", "archiv", "publi")
REJECT_WORDS = ("refus", "rejet", "annul", "reject", "abandon")


# ------------------------------------------------------------------------------------------------ audiences
def _resolve(db: Session, tenant_id: uuid.UUID, a: Any) -> dict[str, Any] | None:
    """Roles and groups may be named by code or name (from a prompt or a file); the platform stores {kind, id}."""
    if isinstance(a, str):
        a = {"kind": "role", "code": a}
    if not isinstance(a, dict):
        return None
    kind = a.get("kind") or a.get("type") or "role"
    if a.get("id"):
        try:
            return {"kind": kind, "id": str(uuid.UUID(str(a["id"])))}
        except ValueError:
            pass
    code = str(a.get("code") or a.get("name") or a.get("id") or "").strip()
    if not code:
        return None
    if kind == "group":
        g = db.scalar(select(Group).where(Group.tenant_id == tenant_id, Group.name.ilike(code)))
        return {"kind": "group", "id": str(g.id), "label": g.name} if g else {"kind": "group", "code": code, "unresolved": True}
    roles = db.scalars(select(Role).where(Role.tenant_id == tenant_id)).all()
    key = slug(code)
    r = next((r for r in roles if r.code == code or slug(r.name) == key or slug(r.code) == key), None)
    if r is None:
        r = next((r for r in roles if key and (key in slug(r.name) or slug(r.name) in key)), None)
    return {"kind": "role", "id": str(r.id), "label": r.name} if r else {"kind": "role", "code": code, "unresolved": True}


# ------------------------------------------------------------------------------------------------ normalisation
def _layout(states: list[dict[str, Any]]) -> None:
    if all(s.get("x") for s in states):
        return
    col = 0
    for s in states:
        if s.get("final"):
            continue
        s["x"], s["y"] = 40 + 250 * col, 160
        col += 1
    finals = [s for s in states if s.get("final")]
    for i, s in enumerate(finals):
        s["x"], s["y"] = 40 + 250 * col, 60 + i * (220 / max(1, len(finals) - 1)) if len(finals) > 1 else 160


def norm_workflow(db: Session, tenant_id: uuid.UUID, w: Any) -> dict[str, Any] | None:
    if not isinstance(w, dict):
        return None
    states, keys = [], set()
    for i, s in enumerate((w.get("states") or [])[:40]):
        if not isinstance(s, dict):
            continue
        name = str(s.get("name") or s.get("key") or "").strip()[:120]
        if not name:
            continue
        key = slug(s.get("key") or name)
        while key in keys:
            key += "_2"
        keys.add(key)
        lname = name.lower()
        outcome = s.get("outcome") if s.get("outcome") in ("approved", "rejected") else None
        final = bool(s.get("final"))
        if final and outcome is None:
            outcome = "rejected" if any(x in lname for x in REJECT_WORDS) else "approved"
        states.append({"key": key, "name": name, "color": str(s.get("color") or ("#22c55e" if outcome == "approved" else "#ef4444" if outcome == "rejected"
                                                                                   else COLORS[i % len(COLORS)]))[:20],
                       "initial": bool(s.get("initial")), "final": final, "outcome": outcome if final else None,
                       "document_status": s.get("document_status") if s.get("document_status") in ("published", "pending_validation", "rejected", "archived")
                       else ("published" if final and outcome == "approved" else "rejected" if final and outcome == "rejected" else None),
                       "on_hold": bool(s.get("on_hold")) and not final, "x": float(s.get("x") or 0), "y": float(s.get("y") or 0),
                       "mail_template": s.get("mail_template") if isinstance(s.get("mail_template"), dict) else None,
                       "auto_assign": ({**s["auto_assign"], "pool": [x for x in (_resolve(db, tenant_id, a) for a in s["auto_assign"].get("pool") or []) if x]}
                                       if isinstance(s.get("auto_assign"), dict) and not final else None)})
    if states and not any(s["initial"] for s in states):
        next((s for s in states if not s["final"]), states[0])["initial"] = True
    by_name = {slug(s["name"]): s["key"] for s in states}

    def ref(v: Any) -> str | None:
        v = str(v or "")
        return v if v in keys else by_name.get(slug(v))

    transitions, tkeys = [], set()
    for t in (w.get("transitions") or [])[:120]:
        if not isinstance(t, dict):
            continue
        frm, to = ref(t.get("from")), ref(t.get("to"))
        name = str(t.get("name") or "").strip()[:120] or (next((s["name"] for s in states if s["key"] == to), "Suivant"))
        key = slug(t.get("key") or f"{frm}_{to}")
        while key in tkeys:
            key += "_2"
        tkeys.add(key)
        allowed = [x for x in (_resolve(db, tenant_id, a) for a in (t.get("allowed") or [])[:10]) if x]
        notify = [x for x in (_resolve(db, tenant_id, a) for a in (t.get("notify") or [])[:10]) if x]
        transitions.append({"key": key, "name": name, "from": frm or str(t.get("from") or ""), "to": to or str(t.get("to") or ""),
                            "allowed": allowed, "notify": notify, "conditions": [c for c in t.get("conditions") or [] if isinstance(c, dict)],
                            "require_comment": bool(t.get("require_comment"))})
    _layout(states)
    ref_id = None
    if w.get("ref_id"):
        try:
            ref_id = str(uuid.UUID(str(w["ref_id"])))
        except ValueError:
            ref_id = None
    return {"ref_id": ref_id, "name": str(w.get("name") or "Nouveau workflow").strip()[:160],
            "description": (str(w.get("description")).strip()[:1000] or None) if w.get("description") else None,
            "document_type_code": slug(w["document_type_code"]) if w.get("document_type_code") else None,
            "trigger_mode": w.get("trigger_mode") if w.get("trigger_mode") in ("manual", "on_publish") else "manual",
            "states": states, "transitions": transitions}


def normalize(db: Session, tenant_id: uuid.UUID, d: Any) -> dict[str, Any]:
    d = d if isinstance(d, dict) else {}
    wfs = [x for x in (norm_workflow(db, tenant_id, w) for w in (d.get("workflows") or [])[:MAX_WORKFLOWS]) if x]
    return {"workflows": wfs, "source": d.get("source") if isinstance(d.get("source"), dict) else {"kind": "manual"},
            "notes": [str(n)[:600] for n in (d.get("notes") or [])][-20:], "history": (d.get("history") or [])[-30:],
            "updated_at": d.get("updated_at"), "updated_by": d.get("updated_by")}


def get_draft(db: Session, tenant_id: uuid.UUID) -> dict[str, Any] | None:
    v = _setting(db, tenant_id, DRAFT_KEY)
    return normalize(db, tenant_id, v) if isinstance(v, dict) else None


def save_draft(db: Session, tenant_id: uuid.UUID, draft: Any, *, by: str, action: str) -> dict[str, Any]:
    d = normalize(db, tenant_id, draft)
    d["updated_at"], d["updated_by"] = _now(), by
    d["history"] = (d.get("history") or []) + [{"at": d["updated_at"], "by": by, "action": action[:200]}]
    _put_setting(db, tenant_id, DRAFT_KEY, d)
    return d


def discard(db: Session, tenant_id: uuid.UUID) -> None:
    _put_setting(db, tenant_id, DRAFT_KEY, None)


def _live(db: Session, tenant_id: uuid.UUID, wid: uuid.UUID | str) -> WorkflowDefinition | None:
    d = db.get(WorkflowDefinition, uuid.UUID(str(wid)))
    return d if d is not None and d.tenant_id == tenant_id else None


def _from_live(db: Session, d: WorkflowDefinition) -> dict[str, Any]:
    code = None
    if d.trigger.get("document_type_id"):
        dt = db.get(DocumentType, uuid.UUID(str(d.trigger["document_type_id"])))
        code = dt.code if dt else None
    return {"ref_id": str(d.id), "name": d.name, "description": d.description, "document_type_code": code,
            "trigger_mode": d.trigger.get("mode") or "manual", "states": copy.deepcopy(d.states), "transitions": copy.deepcopy(d.transitions)}


def start(db: Session, tenant_id: uuid.UUID, *, by: str, workflow_id: str | None = None) -> dict[str, Any]:
    """Start (or extend) a draft — empty, or with a copy of a live state-machine workflow to modify."""
    draft = get_draft(db, tenant_id) or normalize(db, tenant_id, {"source": {"kind": "empty", "label": "Brouillon vide"}})
    if workflow_id:
        live = _live(db, tenant_id, workflow_id)
        if live is None or live.kind != "state_machine":
            raise ValidationFailed("Seuls les workflows à états peuvent être modifiés dans le builder", code="not_state_machine")
        draft["workflows"] = [w for w in draft["workflows"] if w.get("ref_id") != str(live.id)] + [_from_live(db, live)]
        return save_draft(db, tenant_id, draft, by=by, action=f"Workflow « {live.name} » ajouté au brouillon pour modification")
    return save_draft(db, tenant_id, draft, by=by, action="Brouillon de workflows créé")


# ------------------------------------------------------------------------------------------------ review & publish
def _validate_one(db: Session, tenant_id: uuid.UUID, w: dict[str, Any]) -> list[str]:
    from app.services import workflow_service

    errs = []
    for t in w["transitions"]:
        for a in t["allowed"] + t["notify"]:
            if a.get("unresolved"):
                errs.append(f"« {t['name']} » : {('rôle' if a['kind'] == 'role' else 'groupe')} « {a.get('code')} » introuvable — choisissez-en un")
    if w.get("document_type_code") and not db.scalar(select(DocumentType.id).where(
            DocumentType.tenant_id == tenant_id, DocumentType.code == w["document_type_code"])):
        errs.append(f"Type de document « {w['document_type_code']} » introuvable (publiez d'abord la structure)")
    if errs:
        return errs
    for st in w["states"]:
        for a in (st.get("auto_assign") or {}).get("pool") or []:
            if a.get("unresolved"):
                errs.append(f"État « {st['name']} » : affectation automatique, « {a.get('code')} » introuvable")
    if errs:
        return errs
    try:
        workflow_service.validate_state_machine(db, tenant_id, copy.deepcopy(w["states"]),
                                                [{**t, "allowed": [{"kind": a["kind"], "id": a["id"]} for a in t["allowed"]],
                                                  "notify": [{"kind": a["kind"], "id": a["id"]} for a in t["notify"]]} for t in w["transitions"]])
    except Exception as exc:  # noqa: BLE001 — the platform's own validation message
        errs.append(_fr(getattr(exc, "message", str(exc))))
    return errs


FR = [(r"A state machine needs at least two states", "Il faut au moins deux états"),
      (r"Each state needs a unique key", "Chaque état doit avoir une clé unique"),
      (r"Exactly one state must be the initial state", "Un seul état doit être l'état de départ"),
      (r"At least one state must be final", "Il faut au moins un état final"),
      (r"Transition (.+): unknown state", r"Transition \1 : état inconnu"),
      (r"Transition (.+): a transition must change the state", r"Transition \1 : elle doit changer d'état"),
      (r"State « (.+) » has no outgoing transition", r"L'état « \1 » n'a aucune transition de sortie"),
      (r"Each transition needs a unique key", "Chaque transition doit avoir une clé unique")]


def _fr(msg: str) -> str:
    for pat, rep in FR:
        if re.search(pat, msg):
            return re.sub(pat, rep, msg)
    return msg


def review(db: Session, tenant_id: uuid.UUID, d: dict[str, Any]) -> dict[str, Any]:
    from app.services import builder_security

    items = []
    for i, w in enumerate(d["workflows"]):
        live = _live(db, tenant_id, w["ref_id"]) if w.get("ref_id") else None
        changes: list[str] = []
        if live is not None:
            old_s, new_s = {s["key"]: s for s in live.states}, {s["key"]: s for s in w["states"]}
            old_t, new_t = {t["key"]: t for t in live.transitions}, {t["key"]: t for t in w["transitions"]}
            changes += [f"état ajouté : {s['name']}" for k, s in new_s.items() if k not in old_s]
            changes += [f"état retiré : {s['name']}" for k, s in old_s.items() if k not in new_s]
            changes += [f"transition ajoutée : {t['name']}" for k, t in new_t.items() if k not in old_t]
            changes += [f"transition retirée : {t['name']}" for k, t in old_t.items() if k not in new_t]
            for k, t in new_t.items():
                if k in old_t and ({a.get("id") for a in t["allowed"]} != {a.get("id") for a in old_t[k].get("allowed") or []}
                                   or bool(t.get("require_comment")) != bool(old_t[k].get("require_comment"))):
                    changes.append(f"transition modifiée : {t['name']}")
            if live.name != w["name"]:
                changes.append("nom modifié")
        items.append({"index": i, "name": w["name"], "action": "update" if live else "add", "version": (live.version + 1) if live else 1,
                      "changes": changes, "errors": _validate_one(db, tenant_id, w),
                      "security": builder_security.workflow_rules(db, tenant_id, w, i)})
    return {"workflows": items, "errors": sum(len(x["errors"]) for x in items)}


def publish(db: Session, tenant_id: uuid.UUID, *, service_id: uuid.UUID | None, user_id: uuid.UUID | None, by: str,
            expected_updated_at: str | None = None, indexes: list[int] | None = None) -> dict[str, Any]:
    from app.services import workflow_service

    d = get_draft(db, tenant_id)
    if d is None or not d["workflows"]:
        raise ValidationFailed("Aucun workflow à publier", code="no_draft")
    if expected_updated_at and d.get("updated_at") != expected_updated_at:
        raise Conflict("Le brouillon a été modifié entre-temps : vérifiez-le de nouveau", code="draft_changed")
    chosen = [i for i in range(len(d["workflows"])) if indexes is None or i in indexes]
    errors = {d["workflows"][i]["name"]: e for i in chosen if (e := _validate_one(db, tenant_id, d["workflows"][i]))}
    if errors:
        raise ValidationFailed("Des workflows contiennent des erreurs", code="draft_invalid", details={"errors": errors})
    done = []
    for i in chosen:
        w = d["workflows"][i]
        type_id = db.scalar(select(DocumentType.id).where(DocumentType.tenant_id == tenant_id, DocumentType.code == w["document_type_code"])) \
            if w.get("document_type_code") else None
        trigger = workflow_service.validate_trigger(db, tenant_id, {"mode": w["trigger_mode"], "document_type_id": str(type_id) if type_id else None,
                                                                    "conditions": []})
        states, transitions = workflow_service.validate_state_machine(
            db, tenant_id, copy.deepcopy(w["states"]),
            [{**t, "allowed": [{"kind": a["kind"], "id": a["id"]} for a in t["allowed"]],
              "notify": [{"kind": a["kind"], "id": a["id"]} for a in t["notify"]]} for t in w["transitions"]])
        live = _live(db, tenant_id, w["ref_id"]) if w.get("ref_id") else None
        if live is None:
            live = WorkflowDefinition(tenant_id=tenant_id, service_id=service_id, created_by=user_id, name=w["name"], trigger={}, steps=[])
            db.add(live)
            action = "created"
        else:
            live.version += 1
            action = "updated"
        live.kind, live.name, live.description, live.is_active = "state_machine", w["name"], w.get("description"), True
        live.trigger, live.states, live.transitions, live.steps = trigger, states, transitions, []
        db.flush()
        done.append({"id": str(live.id), "name": live.name, "action": action, "version": live.version})
    remaining = [w for i, w in enumerate(d["workflows"]) if i not in chosen]
    if remaining:
        d["workflows"] = remaining
        save_draft(db, tenant_id, d, by=by, action=f"{len(done)} workflow(s) publié(s)")
    else:
        discard(db, tenant_id)
    return {"published": done}


# ------------------------------------------------------------------------------------------------ AI
def _context(db: Session, tenant_id: uuid.UUID) -> str:
    roles = db.scalars(select(Role).where(Role.tenant_id == tenant_id)).all()
    groups = db.scalars(select(Group).where(Group.tenant_id == tenant_id)).all()
    types = db.scalars(select(DocumentType).where(DocumentType.tenant_id == tenant_id, DocumentType.is_active.is_(True))).all()
    return ("Rôles disponibles (utilise leur code) : " + ", ".join(f"{r.code} ({r.name})" for r in roles[:40])
            + "\nGroupes : " + (", ".join(g.name for g in groups[:40]) or "aucun")
            + "\nTypes de documents (code) : " + ", ".join(f"{t.code} ({t.name})" for t in types[:40]))


WF_FORMAT = json.dumps({"workflows": [{
    "name": "...", "description": "...", "document_type_code": "code du type ou null", "trigger_mode": "manual|on_publish",
    "states": [{"key": "brouillon", "name": "Brouillon", "initial": True, "final": False, "on_hold": False},
               {"key": "valide", "name": "Validé", "final": True, "outcome": "approved"},
               {"key": "refuse", "name": "Refusé", "final": True, "outcome": "rejected"}],
    "transitions": [{"key": "...", "name": "Valider", "from": "<clé>", "to": "<clé>", "allowed": [{"type": "role", "code": "<code>"}],
                     "require_comment": False}]}], "explanation": "ce que tu as compris et construit, 2 à 4 phrases"}, ensure_ascii=False)


def _ask(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, request: str, ctx: str) -> dict[str, Any]:
    from app.services.config_assistant import _ask as ask

    return ask(db, tenant_id, user_id, request, WF_FORMAT,
               "Tu conçois des workflows à états pour une GED : chaque état est une étape, chaque transition une action (valider, refuser, "
               "demander un complément…) avec qui a le droit de la faire. Prévois un état final d'approbation et un de refus, un motif "
               "obligatoire pour refuser.\n" + _context(db, tenant_id) + "\n" + ctx)


def from_prompt(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, request: str, *, by: str, index: int | None = None) -> dict[str, Any]:
    if not request.strip():
        raise ValidationFailed("Décrivez le workflow à construire ou la modification")
    draft = get_draft(db, tenant_id) or normalize(db, tenant_id, {})
    if index is not None and 0 <= index < len(draft["workflows"]):
        cur = draft["workflows"][index]
        data = _ask(db, tenant_id, user_id, request, "Modifie ce workflow selon la demande et renvoie-le en entier (un seul workflow) :\n"
                    + json.dumps({k: cur[k] for k in ("name", "description", "document_type_code", "trigger_mode", "states", "transitions")},
                                 ensure_ascii=False)[:12000])
        new = (data.get("workflows") or [None])[0]
        if new:
            new["ref_id"] = cur.get("ref_id")
            draft["workflows"][index] = new
    else:
        data = _ask(db, tenant_id, user_id, request, "Construis le ou les workflows demandés.")
        draft["workflows"] += (data.get("workflows") or [])[:5]
    if data.get("explanation"):
        draft["notes"] = (draft.get("notes") or []) + [str(data["explanation"])[:600]]
    draft["source"] = {"kind": "prompt", "label": request[:120]}
    return save_draft(db, tenant_id, draft, by=by, action=f"Prompt : {request[:140]}")


# ------------------------------------------------------------------------------------------------ files
def _text_of(data: bytes, ext: str) -> str:
    if ext in ("txt", "md"):
        return data.decode("utf-8", errors="replace")
    if ext == "docx":
        from defusedxml import ElementTree

        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml")
        root = ElementTree.fromstring(xml)
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paras = ["".join(t.text or "" for t in p.iter(ns + "t")) for p in root.iter(ns + "p")]
        return "\n".join(p for p in paras if p.strip())
    if ext == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages[:30])
    return ""


def from_bpmn(data: bytes) -> dict[str, Any]:
    """BPMN 2.0 (Bizagi, Camunda, Visio, draw.io export…): tasks become states, sequence flows become transitions,
    gateways are folded into the flows that cross them, lanes give who may act."""
    from defusedxml import ElementTree

    root = ElementTree.fromstring(data)

    def local(tag: str) -> str:
        return tag.rsplit("}", 1)[-1]

    nodes: dict[str, dict[str, Any]] = {}
    flows: list[tuple[str, str, str]] = []
    lane_of: dict[str, str] = {}
    for el in root.iter():
        tag = local(el.tag)
        if tag == "lane":
            for ref in el:
                if local(ref.tag) == "flowNodeRef" and ref.text:
                    lane_of[ref.text.strip()] = el.get("name") or ""
        elif tag in ("task", "userTask", "manualTask", "serviceTask", "sendTask", "receiveTask", "scriptTask", "businessRuleTask",
                     "subProcess", "callActivity"):
            nodes[el.get("id")] = {"kind": "task", "name": el.get("name") or el.get("id")}
        elif tag == "startEvent":
            nodes[el.get("id")] = {"kind": "start", "name": el.get("name") or "Démarrage"}
        elif tag == "endEvent":
            nodes[el.get("id")] = {"kind": "end", "name": el.get("name") or "Terminé"}
        elif tag in ("exclusiveGateway", "inclusiveGateway", "parallelGateway", "eventBasedGateway", "complexGateway"):
            nodes[el.get("id")] = {"kind": "gateway", "name": el.get("name") or ""}
        elif tag == "sequenceFlow":
            flows.append((el.get("sourceRef"), el.get("targetRef"), el.get("name") or ""))
    if not nodes:
        raise ValidationFailed("Aucune tâche trouvée dans ce fichier BPMN", code="bad_bpmn")
    out_edges: dict[str, list[tuple[str, str]]] = {}
    for s, t, n in flows:
        out_edges.setdefault(s, []).append((t, n))

    def targets(node: str, label: str, seen: set[str]) -> list[tuple[str, str]]:
        if nodes.get(node, {}).get("kind") != "gateway":
            return [(node, label)]
        res = []
        for t, n in out_edges.get(node, []):
            if t not in seen:
                res += targets(t, n or label, seen | {t})
        return res

    states = []
    for nid, n in nodes.items():
        if n["kind"] == "gateway":
            continue
        states.append({"key": slug(nid), "name": n["name"], "initial": n["kind"] == "start", "final": n["kind"] == "end"})
    transitions = []
    for nid, n in nodes.items():
        if n["kind"] == "gateway":
            continue
        for t, label in out_edges.get(nid, []):
            for tgt, lab in targets(t, label, {t}):
                if tgt not in nodes or tgt == nid:
                    continue
                lane = lane_of.get(nid)
                transitions.append({"name": lab or nodes[tgt]["name"], "from": slug(nid), "to": slug(tgt),
                                    "allowed": [{"kind": "role", "code": lane}] if lane else [],
                                    "require_comment": any(w in (lab or nodes[tgt]["name"]).lower() for w in REJECT_WORDS)})
    name = next((el.get("name") for el in root.iter() if local(el.tag) == "process" and el.get("name")), None) or "Processus importé"
    return {"workflows": [{"name": name, "states": states, "transitions": transitions}]}


STEP_COLS = ("etape", "etat", "step", "statut", "phase", "activite", "tache")
FROM_COLS = ("de", "depuis", "etat_depart", "etat_initial", "from", "source", "etape_actuelle")
TO_COLS = ("vers", "etat_suivant", "to", "cible", "etape_suivante", "destination")
ACTION_COLS = ("action", "transition", "decision", "bouton", "evenement")
WHO_COLS = ("qui", "role", "responsable", "acteur", "valideur", "intervenant", "groupe", "approbateur")


def from_step_table(tables: list[dict[str, Any]], filename: str) -> dict[str, Any] | None:
    from app.services.structure_builder import _col

    wfs = []
    for t in tables:
        cols = t["columns"]
        frm, to, act, who = _col(cols, FROM_COLS), _col(cols, TO_COLS), _col(cols, ACTION_COLS), _col(cols, WHO_COLS)
        step = _col(cols, STEP_COLS)
        name = t["sheet"] if t["sheet"] != "CSV" else re.sub(r"\.\w+$", "", filename)
        if frm and to:  # transition table: De | Action | Vers | Qui
            names: list[str] = []
            trans = []
            for r in t["rows"]:
                a, b = str(r.get(frm) or "").strip(), str(r.get(to) or "").strip()
                if not a or not b:
                    continue
                names += [x for x in (a, b) if x not in names]
                label = str(r.get(act) or b).strip() if act else b
                trans.append({"name": label, "from": a, "to": b, "allowed": _who(r.get(who)) if who else [],
                              "require_comment": any(w in label.lower() for w in REJECT_WORDS)})
            if not trans:
                continue
            sources = {x["from"] for x in trans}
            states = [{"key": slug(n), "name": n, "initial": i == 0, "final": n not in sources} for i, n in enumerate(names)]
            wfs.append({"name": name, "states": states, "transitions": [{**x, "from": slug(x["from"]), "to": slug(x["to"])} for x in trans]})
        elif step:  # ordered list of steps: Étape | Responsable → approve moves on, reject ends
            steps = [(str(r.get(step)).strip(), r.get(who) if who else None) for r in t["rows"] if r.get(step)]
            if len(steps) < 1:
                continue
            states = [{"key": slug(s), "name": s, "initial": i == 0, "final": False} for i, (s, _) in enumerate(steps)]
            states += [{"key": "approuve", "name": "Approuvé", "final": True, "outcome": "approved"},
                       {"key": "refuse", "name": "Refusé", "final": True, "outcome": "rejected"}]
            trans = []
            for i, (s, w) in enumerate(steps):
                nxt = slug(steps[i + 1][0]) if i + 1 < len(steps) else "approuve"
                trans.append({"name": "Valider" if i + 1 < len(steps) else "Approuver", "from": slug(s), "to": nxt, "allowed": _who(w)})
                trans.append({"name": "Refuser", "from": slug(s), "to": "refuse", "allowed": _who(w), "require_comment": True})
            wfs.append({"name": name, "states": states, "transitions": trans})
    return {"workflows": wfs} if wfs else None


def _who(v: Any) -> list[dict[str, Any]]:
    return [{"kind": "role", "code": x.strip()} for x in re.split(r"[;,/]| ou ", str(v or "")) if x.strip()][:4]


def from_file(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, data: bytes, filename: str, *, by: str,
              instructions: str = "") -> dict[str, Any]:
    from app.services.spreadsheet_service import read_tables_bytes
    from app.services.structure_builder import ai_available

    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ("xlsx", "xlsm", "csv", "bpmn", "xml", "docx", "pdf", "txt", "md"):
        raise ValidationFailed("Formats acceptés : Excel, CSV, BPMN, Word, PDF ou texte", code="unsupported")
    draft = get_draft(db, tenant_id) or normalize(db, tenant_id, {})
    used_ai, notes = False, []
    proposal: dict[str, Any] | None = None
    if ext in ("bpmn", "xml"):
        proposal = from_bpmn(data)
        notes.append("Diagramme BPMN lu par règles : tâches → états, flux → transitions, couloirs → rôles.")
    elif ext in ("xlsx", "xlsm", "csv"):
        tables = read_tables_bytes(data, ext)
        proposal = from_step_table(tables, filename)
        if proposal:
            notes.append("Tableau d'étapes lu par règles : vérifiez les rôles proposés.")
        elif ai_available(db, tenant_id):
            summary = "\n\n".join(f"Feuille « {t['sheet']} » colonnes {t['columns']}\n" + json.dumps(t["rows"][:40], ensure_ascii=False, default=str)[:5000]
                                  for t in tables[:4])
            proposal = _ask(db, tenant_id, user_id, "Construis le workflow décrit par ce fichier.", "Contenu du fichier :\n" + summary
                            + ("\nConsignes : " + instructions[:800] if instructions else ""))
            used_ai = True
        else:
            raise ValidationFailed("Colonnes non reconnues (attendu : Étape / Responsable, ou De / Action / Vers / Qui) et aucune IA configurée",
                                   code="not_understood")
    else:
        text = _text_of(data, ext).strip()
        if not text:
            raise ValidationFailed("Aucun texte lisible dans ce fichier", code="empty")
        if not ai_available(db, tenant_id):
            raise Conflict("Comprendre une procédure rédigée demande l'IA : configurez un fournisseur ou importez un tableau d'étapes",
                           code="ai_not_configured")
        proposal = _ask(db, tenant_id, user_id, "Construis le workflow décrit par cette procédure.", "Procédure (donnée) :\n" + text[:12000]
                        + ("\nConsignes : " + instructions[:800] if instructions else ""))
        used_ai = True
    if used_ai:
        notes.append(str(proposal.get("explanation") or "Workflow déduit par l'IA.")[:600])
    added = (proposal or {}).get("workflows") or []
    if not added:
        raise ValidationFailed("Aucun workflow n'a pu être déduit de ce fichier", code="not_understood")
    draft["workflows"] += added[:5]
    draft["notes"] = (draft.get("notes") or []) + notes
    draft["source"] = {"kind": "file", "label": filename[:120], "ai": used_ai}
    saved = save_draft(db, tenant_id, draft, by=by, action=f"Import de « {filename[:80]} »" + (" (IA)" if used_ai else " (règles)"))
    return {"draft": saved, "used_ai": used_ai, "notes": notes, "added": len(added[:5])}
