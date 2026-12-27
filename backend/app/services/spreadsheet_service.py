"""Read an imported spreadsheet (xlsx / csv), understand its tables and suggest where each row belongs.

* finds the header row of each sheet and the column types;
* compares the columns with the organisation's référentiels (business-object types) and suggests the best one,
  with a column → field mapping;
* matches every row with existing references (by reference code or name) — « ligne 4 → fournisseur FRN-001 » —
  and counts the rows that would create new references;
* imports on request: creates / updates the references and links the document to them.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import BusinessObject, Document, ObjectType
from app.storage.providers import get_storage

SPREADSHEET_EXT = {"xlsx", "xlsm", "csv"}
MAX_ROWS = 500
CODE_HINTS = ("code", "reference", "ref", "id", "numero", "num", "matricule", "siret", "ice", "identifiant")
NAME_HINTS = ("nom", "name", "libelle", "label", "raison_sociale", "designation", "titre", "title", "intitule")


def norm(s: Any) -> str:
    t = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def _cell(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.date().isoformat() if v.hour == v.minute == 0 else v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v.strip() if isinstance(v, str) else v


def read_tables(doc: Document) -> list[dict[str, Any]]:
    if (doc.extension or "").lower() not in SPREADSHEET_EXT:
        raise ValidationFailed("Ce document n'est pas un tableur (xlsx, csv)")
    storage = get_storage(doc.storage_provider)
    with storage.open(doc.storage_path) as fh:
        data = fh.read()
    return read_tables_bytes(data, doc.extension.lower())


def read_tables_bytes(data: bytes, extension: str) -> list[dict[str, Any]]:
    """Sheets of an xlsx / csv file: header row detected, rows as dicts, column kinds guessed."""
    sheets: list[tuple[str, list[list[Any]]]] = []
    if extension == "csv":
        text = data.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4000], delimiters=";,\t|") if text.strip() else csv.excel
        except csv.Error:
            dialect = csv.excel
        sheets.append(("CSV", [list(r) for r in csv.reader(io.StringIO(text), dialect)][: MAX_ROWS + 20]))
    else:
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001 — not a readable workbook
            raise ValidationFailed("Fichier Excel illisible (xlsx attendu)", code="bad_spreadsheet") from exc
        for ws in wb.worksheets[:10]:
            rows = []
            for i, r in enumerate(ws.iter_rows(values_only=True)):
                if i > MAX_ROWS + 20:
                    break
                rows.append([_cell(v) for v in r])
            sheets.append((ws.title, rows))
    out = []
    for name, rows in sheets:
        rows = [r for r in rows if any(v not in (None, "") for v in r)]
        if not rows:
            continue
        h = next((i for i, r in enumerate(rows[:15]) if sum(1 for v in r if isinstance(v, str) and v.strip()) >= 2), 0)
        headers = [str(v).strip() if v not in (None, "") else f"Colonne {j + 1}" for j, v in enumerate(rows[h])]
        body = [r + [None] * (len(headers) - len(r)) for r in rows[h + 1: h + 1 + MAX_ROWS]]
        out.append({"sheet": name, "header_row": h + 1, "columns": headers, "rows": [dict(zip(headers, r, strict=False)) for r in body],
                    "types": {c: _col_type([r.get(c) for r in [dict(zip(headers, x, strict=False)) for x in body]]) for c in headers}})
    return out


def _col_type(values: list[Any]) -> str:
    vals = [v for v in values if v not in (None, "")][:50]
    if not vals:
        return "empty"
    if all(isinstance(v, (int, float)) for v in vals):
        return "number"
    if all(isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}", v) for v in vals):
        return "date"
    return "text"


def _guess_mapping(columns: list[str], otype: ObjectType) -> tuple[dict[str, str], float]:
    fields = {norm(f.technical_name): f.technical_name for f in otype.fields} | {norm(f.display_name): f.technical_name for f in otype.fields}
    mapping: dict[str, str] = {}
    for col in columns:
        n = norm(col)
        if not mapping.get("__code") and (n in CODE_HINTS or any(n.startswith(h) for h in CODE_HINTS)):
            mapping[col], mapping["__code"] = "code", col
        elif not mapping.get("__name") and (n in NAME_HINTS or any(h in n for h in NAME_HINTS)):
            mapping[col], mapping["__name"] = "name", col
        elif n in fields:
            mapping[col] = fields[n]
        else:
            hit = next((tn for k, tn in fields.items() if k and (k in n or n in k) and len(k) > 2), None)
            if hit:
                mapping[col] = hit
    matched = [c for c in columns if c in mapping]
    score = len(matched) / max(1, len(columns)) + (0.25 if "__code" in mapping else 0) + (0.15 if "__name" in mapping else 0)
    return {k: v for k, v in mapping.items() if not k.startswith("__")}, round(score, 3)


def analyse(db: Session, doc: Document) -> dict[str, Any]:
    tables = read_tables(doc)
    types = db.scalars(select(ObjectType).where(ObjectType.tenant_id == doc.tenant_id, ObjectType.is_active.is_(True))).all()
    result = []
    for t in tables:
        candidates = []
        for ot in types:
            mapping, score = _guess_mapping(t["columns"], ot)
            if score > 0:
                candidates.append({"object_type_id": str(ot.id), "object_type": ot.name, "score": score, "mapping": mapping})
        candidates.sort(key=lambda c: -c["score"])
        best = candidates[0] if candidates else None
        matches, new = [], 0
        if best:
            code_col = next((c for c, f in best["mapping"].items() if f == "code"), None)
            name_col = next((c for c, f in best["mapping"].items() if f == "name"), None)
            existing = db.scalars(select(BusinessObject).where(BusinessObject.tenant_id == doc.tenant_id,
                                                               BusinessObject.object_type_id == uuid.UUID(best["object_type_id"]))).all()
            by_code = {norm(o.code): o for o in existing}
            by_name = {norm(o.name): o for o in existing}
            for i, row in enumerate(t["rows"]):
                o = by_code.get(norm(row.get(code_col))) if code_col else None
                o = o or (by_name.get(norm(row.get(name_col))) if name_col else None)
                if o is not None:
                    matches.append({"row": i + t["header_row"] + 1, "object_id": str(o.id), "code": o.code, "name": o.name,
                                    "by": "code" if code_col and norm(row.get(code_col)) == norm(o.code) else "nom"})
                elif (code_col and row.get(code_col)) or (name_col and row.get(name_col)):
                    new += 1
        result.append({"sheet": t["sheet"], "header_row": t["header_row"], "columns": t["columns"], "types": t["types"],
                       "row_count": len(t["rows"]), "preview": t["rows"][:8], "suggestion": best, "alternatives": candidates[1:4],
                       "matches": matches[:200], "matched": len(matches), "new": new})
    return {"document_id": str(doc.id), "sheets": result}


def import_rows(db: Session, doc: Document, principal: Any, *, sheet: str, object_type_id: uuid.UUID,
                mapping: dict[str, str], link: bool, update_existing: bool) -> dict[str, Any]:
    from app.core.errors import DomainError
    from app.models.objects import ObjectStatus
    from app.services import object_service

    if "business_object:create" not in principal.permissions:
        from app.core.errors import Forbidden

        raise Forbidden("Créer des fiches de référentiel demande le droit correspondant")
    table = next((t for t in read_tables(doc) if t["sheet"] == sheet), None)
    if table is None:
        raise ValidationFailed("Feuille introuvable")
    code_col = next((c for c, f in mapping.items() if f == "code"), None)
    name_col = next((c for c, f in mapping.items() if f == "name"), None)
    if not code_col and not name_col:
        raise ValidationFailed("Indiquez au moins la colonne de la référence ou du nom")
    created = updated = linked = 0
    errors: list[str] = []
    for i, row in enumerate(table["rows"]):
        code = str(row.get(code_col) or "").strip() if code_col else ""
        name = str(row.get(name_col) or "").strip() if name_col else ""
        if not code and not name:
            continue
        code = code or norm(name)[:40].upper()
        attrs = {f: row.get(c) for c, f in mapping.items() if f not in ("code", "name") and row.get(c) not in (None, "")}
        existing = db.scalar(select(BusinessObject).where(BusinessObject.tenant_id == doc.tenant_id, BusinessObject.object_type_id == object_type_id,
                                                          BusinessObject.code == code))
        try:
            with db.begin_nested():
                if existing is None or update_existing:
                    obj = object_service.save_object(db, doc.tenant_id, principal.user.id, object_id=existing.id if existing else None,
                                                     object_type_id=object_type_id, code=code, name=name or (existing.name if existing else code),
                                                     description=existing.description if existing else None,
                                                     status=existing.status if existing else ObjectStatus.active,
                                                     attributes={**(existing.attributes if existing else {}), **attrs})
                    if existing:
                        updated += 1
                    else:
                        created += 1
                else:
                    obj = existing
                if link:
                    object_service.link(db, doc.tenant_id, doc.id, obj.id, "source", principal.user.id)
                    linked += 1
        except DomainError as exc:
            errors.append(f"Ligne {i + table['header_row'] + 1} : {exc.message}"[:200])
    db.flush()
    return {"created": created, "updated": updated, "linked": linked, "errors": errors[:20]}
