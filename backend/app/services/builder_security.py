"""Security recommendations shown while reviewing a structure or workflow draft.

Two sources, always labelled:
* ``rule`` — deterministic checks run on every review (sensitive fields not flagged, sensitive types readable by every role,
  no copy protection, rejection without a reason, transitions open to everyone, the same people submitting and approving…).
  Most come with a one-click fix the interface applies to the draft.
* ``ai`` — extra recommendations written by the AI from the draft, on request, when an AI provider is configured. They are
  advice only (no automatic fix) and say so.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

SENSITIVE = [
    (r"iban|bic|rib|swift|compte_bancaire|coordonnees_bancaires|bank", "coordonnées bancaires"),
    (r"carte_bancaire|numero_de_carte|cvv|card", "données de carte bancaire"),
    (r"securite_sociale|secu|nir|ssn|insee", "numéro de sécurité sociale"),
    (r"passeport|carte_d_identite|cni|titre_de_sejour|permis_de_conduire", "pièce d'identité"),
    (r"salaire|remuneration|brut|net_a_payer|prime|salary", "rémunération"),
    (r"sante|medical|maladie|handicap|arret_de_travail|mutuelle|health", "donnée de santé"),
    (r"date_de_naissance|naissance|birth", "date de naissance"),
    (r"mot_de_passe|password|secret|token|api_key|cle_api", "secret ou mot de passe"),
    (r"adresse_personnelle|domicile|telephone_personnel|email_personnel", "coordonnées personnelles"),
    (r"religion|syndic|orientation|origine_ethnique|opinion_politique|casier|condamnation", "donnée particulièrement protégée (RGPD art. 9-10)"),
]


def _match(name: str) -> str | None:
    for pat, label in SENSITIVE:
        if re.search(pat, name):
            return label
    return None


def _rec(rid: str, severity: str, title: str, detail: str, target: dict[str, Any] | None = None, fix: dict[str, Any] | None = None,
         source: str = "rule") -> dict[str, Any]:
    return {"id": rid, "severity": severity, "title": title, "detail": detail, "target": target or {}, "fix": fix, "source": source}


def structure_rules(db: Session, tenant_id: uuid.UUID, d: dict[str, Any]) -> list[dict[str, Any]]:
    from app.models import Role

    out: list[dict[str, Any]] = []
    unrestricted = [r.name for r in db.scalars(select(Role).where(Role.tenant_id == tenant_id)) if r.document_type_scope is None]
    for e in d.get("document_types") or []:
        sensitive_fields = []
        for f in e["fields"]:
            label = _match(f["technical_name"] + "_" + re.sub(r"[^a-z0-9]+", "_", f["display_name"].lower()))
            if label and not f.get("sensitive"):
                out.append(_rec(f"sens:{e['code']}:{f['technical_name']}", "high", f"Marquer « {f['display_name']} » comme sensible",
                                f"Ce champ ressemble à une {label}. Il sera signalé comme sensible sur la fiche des documents ; combinez ce "
                                "repère avec la restriction d'accès du type et la protection des copies.",
                                {"type": e["code"], "field": f["technical_name"]}, {"op": "set_sensitive", "type": e["code"], "field": f["technical_name"]}))
            if label or f.get("sensitive"):
                sensitive_fields.append(f["display_name"])
        if not sensitive_fields:
            continue
        names = ", ".join(sensitive_fields[:4])
        if not e.get("protect"):
            out.append(_rec(f"prot:{e['code']}", "medium", f"Protéger les copies de « {e['name']} »",
                            f"Ce type contient des données sensibles ({names}). La protection rend les copies téléchargées difficiles à océriser "
                            "et y ajoute une empreinte invisible pour retrouver l'origine d'une fuite.",
                            {"type": e["code"]}, {"op": "set_protect", "type": e["code"]}))
        if not e.get("requires_validation"):
            out.append(_rec(f"valid:{e['code']}", "low", f"Faire valider par une personne les valeurs de « {e['name']} »",
                            "Les valeurs sensibles extraites par l'IA sont vérifiées par une personne avant d'être utilisées.",
                            {"type": e["code"]}, {"op": "set_validation", "type": e["code"]}))
        if unrestricted:
            out.append(_rec(f"scope:{e['code']}", "high", f"Restreindre qui peut voir « {e['name']} »",
                            f"Les rôles {', '.join(unrestricted[:5])} voient tous les types de documents. Après publication, limitez ce type aux "
                            "rôles concernés dans Utilisateurs & rôles → rôle → Types accessibles (matrice d'accès).",
                            {"type": e["code"]}, None))
        out.append(_rec(f"ret:{e['code']}", "low", f"Définir une durée de conservation pour « {e['name']} »",
                        "Le RGPD demande de ne pas garder les données personnelles plus longtemps que nécessaire : fixez la durée dans "
                        "Conservation, après publication.", {"type": e["code"]}, None))
    for o in d.get("object_types") or []:
        for f in o["fields"]:
            label = _match(f["technical_name"])
            if label and not f.get("sensitive"):
                out.append(_rec(f"sens:{o['code']}:{f['technical_name']}", "high", f"Marquer « {f['display_name']} » ({o['name']}) comme sensible",
                                f"Ce champ de référentiel ressemble à une {label}.", {"object": o["code"], "field": f["technical_name"]},
                                {"op": "set_sensitive", "object": o["code"], "field": f["technical_name"]}))
    if d.get("mode") == "complete":
        out.append(_rec("mode:complete", "low", "Brouillon en mode « remplace toute la structure »",
                        "Les types absents du brouillon seront désactivés (rien n'est supprimé). Vérifiez la liste des désactivations.", None, None))
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(out, key=lambda r: order[r["severity"]])


def workflow_rules(db: Session, tenant_id: uuid.UUID, wf: dict[str, Any], idx: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    states = {s["key"]: s for s in wf.get("states") or []}
    name = wf.get("name") or f"Workflow {idx + 1}"
    initial = next((s["key"] for s in states.values() if s.get("initial")), None)
    for t in wf.get("transitions") or []:
        target = states.get(t.get("to")) or {}
        tlabel = t.get("name") or t.get("key")
        if not t.get("allowed"):
            out.append(_rec(f"open:{idx}:{t.get('key')}", "high", f"« {tlabel} » est ouverte à tout le monde",
                            "Sans « qui a le droit », toute personne qui voit le document peut passer cette étape. Choisissez un rôle ou un groupe.",
                            {"workflow": idx, "transition": t.get("key")}, None))
        if (target.get("outcome") == "rejected" or target.get("on_hold")) and not t.get("require_comment"):
            out.append(_rec(f"reason:{idx}:{t.get('key')}", "medium", f"Exiger un motif pour « {tlabel} »",
                            "Un refus ou une mise en attente sans motif ne laisse pas de trace exploitable.",
                            {"workflow": idx, "transition": t.get("key")}, {"op": "require_comment", "workflow": idx, "transition": t.get("key")}))
    # separation of duties: whoever sends a document for approval should not be the only one able to approve it
    submit = [t for t in wf.get("transitions") or [] if t.get("from") == initial]
    approve = [t for t in wf.get("transitions") or [] if (states.get(t.get("to")) or {}).get("outcome") == "approved"]

    def aud(t: dict[str, Any]) -> set[str]:
        return {f"{a.get('kind') or a.get('type')}:{a.get('id') or a.get('code')}" for a in t.get("allowed") or [] if isinstance(a, dict)}

    for s in submit:
        for a in approve:
            if aud(s) and aud(s) == aud(a):
                out.append(_rec(f"sod:{idx}:{a.get('key')}", "medium", f"Séparer qui soumet et qui approuve dans « {name} »",
                                f"Les mêmes personnes peuvent passer « {s.get('name')} » et « {a.get('name')} » : une même personne pourrait "
                                "approuver son propre document. Confiez l'approbation à un autre rôle.",
                                {"workflow": idx, "transition": a.get("key")}, None))
                break
    if not any(s.get("outcome") == "rejected" for s in states.values()):
        out.append(_rec(f"norej:{idx}", "low", f"Prévoir un état « Refusé » dans « {name} »",
                        "Sans issue de refus, un document non conforme reste bloqué dans le circuit.", {"workflow": idx}, None))
    if any(a.get("kind") == "external" for t in wf.get("transitions") or [] for a in t.get("allowed") or [] if isinstance(a, dict)):
        out.append(_rec(f"ext:{idx}", "low", "Étape confiée à une personne externe",
                        "La personne externe agit par un lien personnel à durée limitée ; chaque action est tracée avec son adresse IP.",
                        {"workflow": idx}, None))
    return out


def ai_recommendations(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, kind: str, draft: dict[str, Any]) -> list[dict[str, Any]]:
    from app.services.config_assistant import _ask

    fmt = '{"recommendations": [{"severity": "high|medium|low", "title": "...", "detail": "pourquoi et quoi faire, 2 phrases"}]}'
    ctx = ("Tu es un expert sécurité et RGPD d'une GED. Analyse ce brouillon de " + ("structure documentaire" if kind == "structure" else "workflow")
           + " et donne au plus 6 recommandations de sécurité concrètes et spécifiques (accès, données sensibles, conservation, séparation des "
           "tâches, traçabilité, partage externe). Pas de généralités.\nBrouillon :\n" + json.dumps(draft, ensure_ascii=False, default=str)[:12000])
    data = _ask(db, tenant_id, user_id, "Recommandations de sécurité", fmt, ctx)
    out = []
    for i, r in enumerate((data.get("recommendations") or [])[:6]):
        if isinstance(r, dict) and r.get("title"):
            out.append(_rec(f"ai:{i}", r.get("severity") if r.get("severity") in ("high", "medium", "low") else "medium",
                            str(r["title"])[:200], str(r.get("detail") or "")[:800], None, None, source="ai"))
    return out
