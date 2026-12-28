"""Intelligent support agent: first answer to every ticket, then hand-over to the human support team.

* A new ticket (and each reply of the user while the agent handles it) gets an answer from the agent:
  explanation, recommendations, and choices the user can click — suggested follow-ups, « C'est résolu » or
  « Parler au support humain ».
* The agent only uses the ticket (title, description, pre-synthesis, conversation) and the product guide
  below; it never sees documents. It says when it is not sure, and then the ticket goes to a human.
* The ticket goes to the human team when the user asks for it, when the agent asks for it, after
  ``MAX_TURNS`` answers without closure, when the user has not closed it after ``IDLE_HOURS``, or when no AI
  provider is available (nothing is faked: the user is told that a person will answer).
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models import SupportMessage, SupportTicket
from app.services import ai_service, license_service

log = get_logger(__name__)

MAX_TURNS = 4
IDLE_HOURS = 24
SETTING = "support.agent_enabled"
FIXED_CHOICES = [{"id": "resolved", "label": "C'est résolu, merci", "kind": "resolved"},
                 {"id": "human", "label": "Parler au support humain", "kind": "human"}]

GUIDE = """Guide produit Filewit AI (GED intelligente) — réponses possibles :
- Dépôt de documents : glisser-déposer dans Documents ; au-delà de ~4,5 Mo l'envoi part directement vers l'API. Doublon détecté par empreinte : confirmer ou annuler.
- OCR : automatique ; « Relancer l'océrisation » dans le menu du document (logo de progression). Texte illisible : vérifier la qualité du scan (300 dpi).
- Document introuvable : vérifier les filtres de la liste, le service actif (sélecteur en haut), la corbeille (restauration possible 60 jours), et les droits du type de document (matrice d'accès : demander à l'administrateur).
- Document verrouillé : il est extrait (check-out) par quelqu'un ; filtre « Extraits (check-out) » ; l'administrateur peut forcer la réintégration.
- Versions : menu du document → Historique des versions ; restauration = nouvelle version.
- Workflows / validations : « Mes tâches » et le poste de traitement ; motif obligatoire pour refuser.
- Partage externe : il faut le module, la licence et l'option activée par l'administrateur (Partages externes).
- IA (classement, extraction, Lina, Victor) : si « non configurée », l'organisation n'a pas de fournisseur d'IA ; l'administrateur règle Intelligence IA, la plateforme fournit des modèles gratuits.
- Mot de passe oublié : lien sur la page de connexion ; compte verrouillé après 5 essais pendant 15 min (l'administrateur peut débloquer).
- Connexion Google / Microsoft : configurée par l'administrateur (Utilisateurs → Connexion SSO).
- Démo : 3 jours, un collègue peut la prolonger une fois de 3 jours ; ensuite licence à demander.
- Licences : page Licences → catalogue, panier, validation par l'administrateur puis la plateforme.
- Notifications et e-mails : les e-mails partent si le SMTP est configuré ; sinon le lien est affiché.
- Modules : """ + "; ".join(f"{license_service.MODULES[m]['label']} — {h}" for m, h in license_service.MODULE_HELP.items()
                               if m in license_service.MODULES and not m.startswith("connector."))

SYSTEM = (
    "Tu es l'agent support de Filewit AI. Tu réponds en français, avec chaleur et précision, à un utilisateur qui a "
    "ouvert un ticket. Utilise UNIQUEMENT le guide produit et le contenu du ticket ; n'invente aucune fonction, aucun "
    "réglage, aucun délai. Si tu n'es pas sûr ou si la demande touche à la facturation, à une perte de données, à un bug "
    "évident ou à la sécurité, dis-le et mets needs_human à true. Réponds en JSON strict : "
    '{"answer": "réponse claire en 2 à 6 phrases", "recommendations": ["étape concrète", "..."], '
    '"choices": ["courte réponse que l\'utilisateur pourrait cliquer", "..."], "needs_human": false}. '
    "choices : 0 à 3 relances utiles (ex. « Ça ne marche toujours pas », « Comment faire pour … ? »)."
)
USER = ("{{guide}}\n\nTicket #{{number}} — module : {{module}} — priorité : {{priority}}\nTitre : {{title}}\n"
        "Description :\n{{description}}\n\nContexte technique (pré-synthèse) :\n{{context}}\n\nConversation :\n{{history}}")


def enabled(db: Session, tenant_id: uuid.UUID) -> bool:
    return bool(ai_service.get_setting(db, tenant_id, SETTING, True))


def _msg(t: SupportTicket, kind: str, body: str, extra: dict[str, Any] | None = None, author_id: uuid.UUID | None = None) -> SupportMessage:
    return SupportMessage(tenant_id=t.tenant_id, ticket_id=t.id, author_id=author_id, from_support=kind in ("agent", "human", "system"),
                          author_kind=kind, body=body, extra=extra)


def escalate(db: Session, t: SupportTicket, reason: str) -> None:
    """Hand the ticket to the human support team (idempotent)."""
    if t.handled_by == "human":
        return
    t.handled_by, t.escalated_at, t.status = "human", datetime.now(UTC), "open"
    t.updated_at = datetime.now(UTC)
    db.add(_msg(t, "system", f"Votre demande est transmise au support humain ({reason}). Une personne de l'équipe vous répondra ici."))
    db.flush()


def _history(t: SupportTicket) -> str:
    who = {"user": "Utilisateur", "agent": "Agent", "human": "Support", "system": "Système"}
    lines = [f"{who.get(m.author_kind, 'Utilisateur')} : {m.body[:1500]}" for m in t.messages[-12:]]
    return "\n".join(lines) or "(premier message)"


def answer(db: Session, t: SupportTicket) -> SupportMessage | None:
    """One agent turn. Escalates instead of answering when it cannot help."""
    from app.models import AIPrompt, AIPromptVersion, PromptStatus

    if t.handled_by != "agent" or t.status in ("resolved", "closed"):
        return None
    if t.agent_turns >= MAX_TURNS:
        escalate(db, t, f"{MAX_TURNS} réponses de l'agent sans clôture")
        return None
    version = AIPromptVersion(tenant_id=None, version=1, status=PromptStatus.published, system_prompt=SYSTEM, user_template=USER,
                              variables=["guide", "number", "module", "priority", "title", "description", "context", "history"],
                              output_format="json")
    version.prompt = AIPrompt(tenant_id=None, code="support_agent", name="Agent support", category="Support")
    try:
        res = ai_service.run_prompt(
            db, t.tenant_id, prompt_version=version, feature="support", user_id=t.created_by,
            idempotency_key=f"support:{t.id}:{t.agent_turns}:{uuid.uuid4().hex[:8]}",
            variables={"guide": GUIDE, "number": str(t.number), "module": t.module, "priority": t.priority, "title": t.title,
                       "description": t.description[:6000], "context": "\n".join(t.context or [])[:4000] or "(aucun)",
                       "history": _history(t)})
    except Exception as exc:  # noqa: BLE001 - no provider, quota, outage: a person takes over
        log.warning("support_agent_failed", extra={"ticket": str(t.id), "error": str(exc)[:200]})
        escalate(db, t, "l'assistant automatique n'est pas disponible")
        return None
    data = res.data if isinstance(res.data, dict) else {}
    text = str(data.get("answer") or "").strip()
    if not text:
        escalate(db, t, "l'assistant automatique n'a pas su répondre")
        return None
    recos = [str(x)[:300] for x in (data.get("recommendations") or []) if str(x).strip()][:5]
    suggested = [{"id": f"r{i}", "label": str(x)[:120], "kind": "reply"}
                 for i, x in enumerate(c for c in (data.get("choices") or []) if str(c).strip())][:3]
    msg = _msg(t, "agent", text, {"recommendations": recos, "choices": [*suggested, *FIXED_CHOICES], "model": res.completion.model})
    db.add(msg)
    t.agent_turns += 1
    t.status = "waiting"
    t.updated_at = datetime.now(UTC)
    db.flush()
    if data.get("needs_human") is True:
        escalate(db, t, "l'agent recommande l'intervention d'une personne")
    return msg


def run_turn(tenant_id: uuid.UUID, ticket_id: uuid.UUID) -> None:
    """Background entry point (after the HTTP response): its own session."""
    from app.database.session import session_scope

    with session_scope(tenant_id=tenant_id) as db:
        t = db.get(SupportTicket, ticket_id)
        if t is not None:
            answer(db, t)


def sweep_idle() -> int:
    """Tickets left open with the agent for more than IDLE_HOURS go to the human team (scheduled hourly)."""
    from app.database.session import session_scope

    limit = datetime.now(UTC) - timedelta(hours=IDLE_HOURS)
    n = 0
    with session_scope(bypass_rls=True) as db:
        rows = list(db.scalars(select(SupportTicket).where(SupportTicket.handled_by == "agent",
                                                            SupportTicket.status.in_(("open", "waiting", "in_progress")),
                                                            SupportTicket.updated_at < limit)))
        for t in rows:
            escalate(db, t, f"demande non clôturée après {IDLE_HOURS} h")
            n += 1
    return n
