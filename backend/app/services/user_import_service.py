"""Import users from an Excel (or CSV) list that follows the template: Nom de l'utilisateur, E-mail, Fonction, Rôle.

Two steps. Upload: the file is parsed and analysed at once (columns, e-mails, roles the importer may grant, people
already in the organisation, roles or functions that change) and the job waits for review ("pending_review"),
nothing is written. Confirmation: the rows are applied in the background, one savepoint per row, the job's progress committed after each row so the administrator can follow
it live. A failing row never stops the others."""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError, ValidationFailed
from app.core.logging import get_logger
from app.models import Role, User, UserImportJob, UserTenant

log = get_logger(__name__)
MAX_ROWS = 2000
HEADERS = ["Nom de l'utilisateur", "E-mail", "Fonction", "Rôle"]
# French names people naturally type for the built-in roles (the template lists the exact names anyway).
ALIASES = {"administrateur": "tenant_admin", "administrateur de l organisation": "tenant_admin", "admin": "tenant_admin",
           "administrateur de service": "department_admin", "gestionnaire de documents": "document_manager",
           "gestionnaire documentaire": "document_manager", "gestionnaire de workflows": "workflow_manager",
           "utilisateur": "standard_user", "utilisateur standard": "standard_user", "lecture seule": "read_only",
           "lecteur": "read_only"}
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MESSAGES = {
    "already_member": "Déjà membre de l'organisation", "domain_claimed": "Adresse d'un domaine géré par une autre organisation",
    "quota_exceeded": "Plus de licence utilisateur disponible", "unknown_role": "Rôle inconnu",
    "role_not_allowed": "Vous ne pouvez pas attribuer ce rôle", "invalid_email": "Adresse e-mail invalide",
    "missing_name": "Nom manquant", "duplicate_in_file": "Adresse en double dans le fichier",
    "own_account": "Votre propre rôle ne peut pas être changé par un import",
    "last_admin": "L'organisation doit garder au moins un administrateur actif",
}


def _norm(v: object) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().strip().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def template_xlsx(roles: list[Role]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Utilisateurs"
    ws.append(HEADERS)
    for i, w in enumerate([32, 36, 28, 26], start=1):
        ws.column_dimensions[chr(64 + i)].width = w
        cell = ws.cell(row=1, column=i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="4F46E5")
        cell.alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 22
    ws.freeze_panes = "A2"
    ref = wb.create_sheet("Rôles")
    ref.append(["Rôle (à recopier)", "Code", "Description"])
    for c in ref[1]:
        c.font = Font(bold=True)
    for r in roles:
        ref.append([r.name, r.code, r.description or ""])
    ref.column_dimensions["A"].width, ref.column_dimensions["B"].width, ref.column_dimensions["C"].width = 30, 22, 60
    dv = DataValidation(type="list", formula1=f"='Rôles'!$A$2:$A${len(roles) + 1}", allow_blank=True,
                        error="Choisissez un rôle de la liste", errorTitle="Rôle inconnu")
    ws.add_data_validation(dv)
    dv.add(f"D2:D{MAX_ROWS + 1}")
    help_ = wb.create_sheet("Mode d'emploi")
    for line in ["Une ligne par utilisateur, à partir de la ligne 2 de l'onglet « Utilisateurs ».",
                 "Nom de l'utilisateur et E-mail sont obligatoires ; Fonction est facultative.",
                 "Rôle : choisissez dans la liste (onglet « Rôles »). Vide = Utilisateur standard.",
                 f"{MAX_ROWS} lignes au plus par fichier. Les personnes déjà membres sont ignorées.",
                 "Chaque nouvelle personne reçoit une invitation pour choisir son mot de passe."]:
        help_.append([line])
    help_.column_dimensions["A"].width = 100
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _rows_from_file(name: str, data: bytes) -> list[list[Any]]:
    if name.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001
            raise ValidationFailed("This Excel file cannot be read", code="unreadable_file") from exc
        ws = wb["Utilisateurs"] if "Utilisateurs" in wb.sheetnames else wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    if name.lower().endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        dialect = csv.Sniffer().sniff(text[:2048], delimiters=";,\t") if text.strip() else csv.excel
        return [list(r) for r in csv.reader(io.StringIO(text), dialect)]
    raise ValidationFailed("Use the Excel template (.xlsx) or a CSV file", code="unsupported_file")


def parse(name: str, data: bytes, roles: list[Role], grantable: set[str]) -> list[dict[str, Any]]:
    """Rows → [{row, full_name, email, job_title, role_code, error?}]. Raises if the columns are not the template's."""
    table = [r for r in _rows_from_file(name, data) if any(str(c or "").strip() for c in r)]
    if not table:
        raise ValidationFailed("The file is empty", code="empty_file")
    head = [_norm(c) for c in table[0]]
    def col(*names: str) -> int | None:
        return next((i for i, h in enumerate(head) if h in names), None)
    i_name, i_mail = col("nom de l utilisateur", "nom", "nom complet", "name"), col("e mail", "email", "mail", "adresse e mail")
    i_job, i_role = col("fonction", "poste", "job title"), col("role", "roles")
    if i_name is None or i_mail is None:
        raise ValidationFailed("Columns not found: use the template (Nom de l'utilisateur, E-mail, Fonction, Rôle)",
                               code="invalid_template")
    codes = {r.code for r in roles}
    by_key = {k: v for k, v in ALIASES.items() if v in codes}
    for r in roles:
        by_key[_norm(r.code)] = r.code
        by_key[_norm(r.name)] = r.code
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    def cell(raw: list[Any], i: int | None) -> str:
        return str(raw[i]).strip() if i is not None and i < len(raw) and raw[i] is not None else ""

    for n, raw in enumerate(table[1:], start=2):
        email, name_ = cell(raw, i_mail).lower(), cell(raw, i_name)
        role_txt = cell(raw, i_role)
        code = by_key.get(_norm(role_txt)) if role_txt else "standard_user"
        row: dict[str, Any] = {"row": n, "full_name": name_[:200], "email": email[:320], "job_title": cell(raw, i_job)[:120] or None,
                               "role": role_txt or "Utilisateur standard", "role_code": code}
        if not name_:
            row["error"] = "missing_name"
        elif not _EMAIL.match(email):
            row["error"] = "invalid_email"
        elif email in seen:
            row["error"] = "duplicate_in_file"
        elif code is None:
            row["error"] = "unknown_role"
        elif code not in grantable:
            row["error"] = "role_not_allowed"
        seen.add(email)
        out.append(row)
    if len(out) > MAX_ROWS:
        raise ValidationFailed(f"{MAX_ROWS} rows at most per file", code="too_many_rows")
    if not out:
        raise ValidationFailed("No user rows under the header", code="empty_file")
    return out


def _member_state(db: Session, tenant_id: uuid.UUID, email: str) -> tuple[UserTenant | None, list[str]]:
    from app.models import UserRole

    m = db.scalar(select(UserTenant).join(User, User.id == UserTenant.user_id)
                  .where(UserTenant.tenant_id == tenant_id, User.email == email))
    if m is None:
        return None, []
    codes = list(db.scalars(select(Role.code).join(UserRole, UserRole.role_id == Role.id)
                            .where(UserRole.tenant_id == tenant_id, UserRole.user_id == m.user_id)))
    return m, sorted(codes)


def plan(db: Session, tenant_id: uuid.UUID, rows: list[dict[str, Any]], role_names: dict[str, str],
         importer_id: uuid.UUID | None = None) -> None:
    """Detect, before anything runs, what each row will do: create, update (role / function changed), unchanged."""
    for row in rows:
        if row.get("error"):
            row["plan"] = "error"
            continue
        m, codes = _member_state(db, tenant_id, row["email"])
        if m is None:
            row["plan"] = "create"
            continue
        changes = []
        if codes != [row["role_code"]] and m.user_id == importer_id:
            row["error"], row["plan"] = "own_account", "error"
            continue
        if codes != [row["role_code"]]:
            before = ", ".join(role_names.get(c, c) for c in codes) or "aucun"
            changes.append(f"Rôle : {before} → {role_names.get(row['role_code'], row['role_code'])}")
        if row.get("job_title") and (m.job_title or "") != row["job_title"]:
            changes.append(f"Fonction : {m.job_title or '—'} → {row['job_title']}")
        row["plan"] = "update" if changes else "unchanged"
        row["changes"] = changes


def view(job: UserImportJob, *, with_results: bool = True, with_rows: bool = False) -> dict[str, Any]:
    pct = round(job.processed / job.total * 100) if job.total else 100
    planned = {k: sum(1 for r in job.rows if r.get("plan") == k) for k in ("create", "update", "unchanged", "error")}
    return {"planned": planned, "updated": sum(1 for r in job.results if r.get("status") == "updated"), "id": job.id, "file_name": job.file_name, "status": job.status, "total": job.total, "processed": job.processed,
            "created": job.created_count, "skipped": job.skipped_count, "failed": job.failed_count, "percent": pct,
            "error": job.error, "created_at": job.created_at, "started_at": job.started_at, "finished_at": job.finished_at,
            "send_invitations": job.send_invitations, **({"results": job.results} if with_results else {}),
            **({"plan": [{"row": r["row"], "full_name": r["full_name"], "email": r["email"], "job_title": r.get("job_title"),
                          "role": r["role"], "action": r.get("plan"), "changes": r.get("changes", []),
                          "message": MESSAGES.get(r["error"], r["error"]) if r.get("error") else None} for r in job.rows]}
               if with_rows else {})}


def run(job_id: uuid.UUID, tenant_id: uuid.UUID, inviter: str | None) -> None:
    """Background worker: processes the rows and commits progress after each one."""
    from app.database.session import session_scope
    from app.services import token_service, user_service

    with session_scope(tenant_id=tenant_id) as db:
        job = db.get(UserImportJob, job_id)
        if job is None or job.status != "queued":  # only confirmed imports run
            return
        job.status, job.started_at = "running", datetime.now(UTC)
        db.commit()
        results: list[dict[str, Any]] = []
        try:
            for row in job.rows:
                entry = {"row": row["row"], "email": row["email"], "full_name": row["full_name"], "role": row["role"]}
                code = row.get("error")
                member, codes = (None, []) if code else _member_state(db, tenant_id, row["email"])
                if member is not None:
                    changes = []
                    if codes != [row["role_code"]]:
                        changes.append("rôle")
                    if row.get("job_title") and (member.job_title or "") != row["job_title"]:
                        changes.append("fonction")
                    if not changes:
                        entry.update(status="skipped", message="Déjà membre, inchangé")
                        job.skipped_count += 1
                    else:
                        sp = db.begin_nested()
                        try:
                            user_service.update_member(db, tenant_id, member.user_id, job.created_by or member.user_id,
                                                       full_name=None, status=None, department=None,
                                                       job_title=row["job_title"] if "fonction" in changes else None,
                                                       role_codes=[row["role_code"]] if "rôle" in changes else None)
                            sp.commit()
                            entry.update(status="updated", message="; ".join(row.get("changes") or []) or "Mis à jour")
                        except DomainError as exc:
                            sp.rollback()
                            entry.update(status="failed", message=MESSAGES.get(exc.code or "", exc.message))
                            job.failed_count += 1
                elif code is not None:
                    entry.update(status="failed", message=MESSAGES.get(code, code))
                    job.failed_count += 1
                else:
                    sp = db.begin_nested()
                    try:
                        m = user_service.add_member(db, tenant_id, email=row["email"], full_name=row["full_name"], password=None,
                                                    department=None, job_title=row["job_title"], role_codes=[row["role_code"]])
                        if job.send_invitations and not m.user.password_hash:
                            inv = token_service.send_invitation(db, m.user, tenant_id, inviter)
                            entry["invitation"] = inv.get("invitation_status")
                            if inv.get("invitation_link"):
                                entry["invitation_link"] = inv["invitation_link"]
                        sp.commit()
                        entry.update(status="created", message="Créé" + (" · invitation envoyée" if entry.get("invitation") == "sent" else ""))
                        job.created_count += 1
                    except DomainError as exc:
                        sp.rollback()
                        entry.update(status="failed", message=MESSAGES.get(exc.code or "", exc.message))
                        job.failed_count += 1
                results.append(entry)
                job.processed += 1
                job.results = list(results)
                db.commit()  # progress visible to the administrator's polling
            job.status = "done"
        except Exception as exc:  # noqa: BLE001 - the job reports it; finished rows stay created
            log.exception("user_import_failed", extra={"job_id": str(job_id)})
            db.rollback()
            job = db.get(UserImportJob, job_id)
            assert job is not None
            job.status, job.error = "failed", f"Import interrompu : {type(exc).__name__}"
        job.finished_at = datetime.now(UTC)
        db.commit()
