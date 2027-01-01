"""After OCR: which existing document type does this document look like? Works without any AI provider: the
document's text, title and file name are compared with each type's name, code, classification hints and field
labels. An AI classification already made is listed first."""

from __future__ import annotations

import math
import re
import unicodedata
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, DocumentType

STOP = {"des", "les", "une", "pour", "avec", "dans", "sur", "par", "aux", "the", "and", "for", "date", "numero", "nom", "type",
        "document", "documents", "code", "montant", "total", "adresse"}


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()


def _words(s: str) -> list[str]:
    return [w for w in norm(s).split() if len(w) >= 4 and w not in STOP]


def suggest(db: Session, doc: Document, limit: int = 5) -> list[dict[str, Any]]:
    body = f" {norm((doc.content_text or '')[:60000])} "
    head = f" {norm(doc.title)} {norm(doc.original_file_name)} "
    types = db.scalars(select(DocumentType).where(
        DocumentType.tenant_id == doc.tenant_id, DocumentType.is_active,
        DocumentType.service_id.is_(None) if doc.service_id is None else
        (DocumentType.service_id.is_(None) | (DocumentType.service_id == doc.service_id)))).all()
    out = []
    for ty in types:
        score, reasons = 0.0, []
        name = norm(ty.name)
        if name and f" {name} " in head:
            score += 6
            reasons.append(f"« {ty.name} » dans le nom du fichier")
        if name and f" {name} " in body:
            score += 5
            reasons.append(f"« {ty.name} » dans le texte")
        else:
            hits = [w for w in _words(ty.name) if f" {w}" in body or f" {w}" in head]
            if hits:
                score += 2.5 * len(hits)
                reasons.append("mots du nom : " + ", ".join(hits[:3]))
        hint_hits = [w for w in dict.fromkeys(_words(ty.classification_hints or "") + _words(ty.code.replace("_", " ")))
                     if f" {w}" in body or f" {w}" in head]
        if hint_hits:
            score += min(6, 1.5 * len(hint_hits))
            reasons.append("indices : " + ", ".join(hint_hits[:4]))
        labels = [f.display_name for f in ty.fields if f.display_name]
        field_hits = [lb for lb in labels if norm(lb) and f" {norm(lb)} " in body]
        if field_hits:
            score += min(5, 1.0 * len(field_hits))
            reasons.append("champs reconnus : " + ", ".join(field_hits[:3]))
        if doc.document_type_id == ty.id:
            ai = doc.classification_confidence
            score += 8 if ai is None else 4 + 8 * float(ai)
            reasons.insert(0, "type actuel du document" + (f" (IA {round(100 * float(ai))} %)" if ai is not None else ""))
        if score > 0:
            out.append({"id": str(ty.id), "name": ty.name, "code": ty.code, "color": ty.color, "icon": ty.icon,
                        "description": ty.description, "confidence": min(97, round(100 * (1 - math.exp(-score / 7)))),
                        "reasons": reasons[:3], "fields": len(labels), "current": doc.document_type_id == ty.id})
    out.sort(key=lambda x: -x["confidence"])
    return out[:limit]


def slug(name: str) -> str:
    s = norm(name).replace(" ", "_")[:50] or "type"
    return s if s[0].isalpha() else f"t_{s}"[:50]


PALETTE = ["#2563eb", "#7c3aed", "#059669", "#d97706", "#db2777", "#0891b2", "#dc2626", "#4f46e5"]


def create_from_document(db: Session, doc: Document, *, name: str, description: str | None, user_id: uuid.UUID) -> DocumentType:
    base = slug(name)
    code, n = base, 2
    existing = set(db.scalars(select(DocumentType.code).where(DocumentType.tenant_id == doc.tenant_id)))
    while code in existing:
        code, n = f"{base}_{n}"[:60], n + 1
    count = len(existing)
    hints = ", ".join(dict.fromkeys(_words(name) + _words(description or "")))[:1000] or None
    ty = DocumentType(tenant_id=doc.tenant_id, service_id=doc.service_id, code=code, name=name.strip()[:120],
                      description=(description or None), color=PALETTE[count % len(PALETTE)], icon="file-text",
                      classification_hints=hints, is_active=True)
    db.add(ty)
    db.flush()
    return ty
