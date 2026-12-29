"""Ingestion connectors: bring documents in automatically, with deduplication and the normal pipeline.

Kinds:
* ``imap``: mailbox attachments (unseen messages of a folder; optional sender allow-list);
* ``sharepoint``: a SharePoint / OneDrive folder through Microsoft Graph (app registration, client
  credentials; permissions ``Sites.Read.All`` or ``Files.Read.All``);
* ``watched_folder``: a folder on the server (self-hosted deployments); imported files are moved to
  ``<folder>/processed``.

Every imported file goes through the same secure upload path as a manual upload (extension allow-list,
size limit, MIME check, antivirus, OCR, AI…) and is attributed to the connector's creator.
Secrets (passwords, client secrets) are encrypted at rest and never returned by the API.
"""

from __future__ import annotations

import email
import imaplib
import io
import json
import re
import shutil
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.header import decode_header, make_header
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import DomainError, ValidationFailed
from app.core.logging import get_logger
from app.database.session import session_scope
from app.models import Connector, ConnectorItem, DocumentType, Folder
from app.repositories.base import get_owned
from app.security.secrets import decrypt, encrypt

log = get_logger(__name__)

KINDS: dict[str, dict[str, Any]] = {
    "imap": {"label": "Boîte e-mail (IMAP)", "config": ["host", "port", "username", "mailbox", "use_ssl",
                                                       "allowed_senders", "mark_seen", "require_review", "keep_email", "folder_by"],
             "secrets": ["password"]},
    "sharepoint": {"label": "SharePoint / OneDrive (Microsoft Graph)",
                   "config": ["azure_tenant_id", "client_id", "drive_id", "folder_path"], "secrets": ["client_secret"]},
    "watched_folder": {"label": "Dossier surveillé (serveur)", "config": ["path"], "secrets": []},
    "s3": {"label": "Amazon S3 / stockage compatible S3", "config": ["bucket", "region", "prefix", "endpoint"],
           "secrets": ["access_key_id", "secret_access_key"]},
    "azure_blob": {"label": "Azure Blob Storage", "config": ["account", "container", "prefix"], "secrets": ["sas_token"]},
    "google_drive": {"label": "Google Drive (compte de service)", "config": ["folder_id"],
                     "secrets": ["service_account_json"]},
    "onedrive": {"label": "OneDrive d'une personne (Microsoft 365)", "config": ["azure_tenant_id", "client_id", "user", "folder_path"],
                 "secrets": ["client_secret"]},
    "sharepoint_library": {"label": "Bibliothèque SharePoint (par adresse du site)",
                           "config": ["azure_tenant_id", "client_id", "site_url", "library", "folder_path"], "secrets": ["client_secret"]},
    "sharepoint_list": {"label": "Liste SharePoint → référentiel", "records": True,
                        "config": ["azure_tenant_id", "client_id", "site_url", "list_name", "object_type_id", "mapping"], "secrets": ["client_secret"]},
    "outlook": {"label": "Boîte Microsoft 365 / Outlook (pièces jointes)",
                "config": ["azure_tenant_id", "client_id", "user", "mail_folder", "allowed_senders", "require_review"], "secrets": ["client_secret"]},
    "http_files": {"label": "API HTTPS (fichiers)", "config": ["url", "items_path", "file_url_field", "file_name_field"],
                   "secrets": ["auth_header"], "optional_secrets": ["auth_header"]},
    "http_records": {"label": "API HTTPS (données → référentiel)", "records": True, "config": ["url", "items_path", "object_type_id", "mapping"],
                     "secrets": ["auth_header"], "optional_secrets": ["auth_header"]},
    "sftp": {"label": "Serveur SFTP", "config": ["host", "port", "username", "path", "move_to", "host_key_fingerprint"],
             "secrets": ["password", "private_key", "passphrase"], "optional_secrets": ["password", "private_key", "passphrase"]},
}
REQUIRED = {"imap": ["host", "username"], "sharepoint": ["azure_tenant_id", "client_id", "drive_id"],
            "watched_folder": ["path"], "s3": ["bucket"], "azure_blob": ["account", "container"],
            "google_drive": ["folder_id"], "sftp": ["host", "username", "host_key_fingerprint"],
            "onedrive": ["azure_tenant_id", "client_id", "user"], "sharepoint_library": ["azure_tenant_id", "client_id", "site_url"],
            "sharepoint_list": ["azure_tenant_id", "client_id", "site_url", "list_name", "object_type_id"],
            "outlook": ["azure_tenant_id", "client_id", "user"], "http_files": ["url"], "http_records": ["url", "object_type_id"]}
MAX_ITEMS_PER_RUN = 100

# Test hooks
imap_factory: Callable[..., Any] | None = None
graph_transport: httpx.BaseTransport | None = None


@dataclass
class IncomingFile:
    external_id: str
    name: str
    data: bytes
    finalize: Callable[[], None] | None = None  # e.g. move the local file once imported
    parent: str | None = None  # external id of the e-mail an attachment came with
    title: str | None = None
    folder: list[str] | None = None  # sub-folders under the connector's target folder
    tags: list[str] | None = None
    note: str | None = None  # shared note added to the imported document (e.g. video links found in an e-mail)


VIDEO_LINK = re.compile(r"https?://(?:www\.)?(?:youtube\.com/watch\?[^\s\"'<>]+|youtu\.be/[^\s\"'<>]+|vimeo\.com/[^\s\"'<>]+|"
                        r"(?:[\w-]+\.)?loom\.com/share/[^\s\"'<>]+|dailymotion\.com/video/[^\s\"'<>]+|"
                        r"[\w.-]+\.sharepoint\.com/[^\s\"'<>]*stream[^\s\"'<>]*|[^\s\"'<>]+\.(?:mp4|mov|webm|mkv)(?:\?[^\s\"'<>]*)?)", re.I)


def _body_text(msg: Any) -> str:
    plain, html = [], []
    for part in msg.walk():
        if part.get_content_disposition() == "attachment":
            continue
        ctype = part.get_content_type()
        if ctype in ("text/plain", "text/html"):
            try:
                txt = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", errors="replace")
            except Exception:  # noqa: BLE001, S112 — an undecodable part is ignored
                continue
            (plain if ctype == "text/plain" else html).append(txt)
    if plain:
        return "\n".join(plain)
    return re.sub(r"<[^>]+>", " ", "\n".join(html))


def mail_folder(rule: str | None, sender_name: str, sender: str, date: datetime | None) -> list[str] | None:
    if rule not in ("sender", "sender_month", "month"):
        return None
    who = (sender_name or sender.split("@")[-1] or "Expéditeur inconnu").strip()[:80].replace("/", "-")
    month = (date or datetime.now(UTC)).strftime("%Y-%m")
    return {"sender": [who], "sender_month": [who, month], "month": [month]}[rule]


class ConnectorError(DomainError):
    status_code = 502
    code = "connector_error"


# ------------------------------------------------------------------ configuration
def validate(db: Session, tenant_id: uuid.UUID, kind: str, config: dict[str, Any], secrets: dict[str, Any],
             target_folder_id: uuid.UUID | None, document_type_id: uuid.UUID | None,
             existing_secrets: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    if kind not in KINDS:
        raise ValidationFailed(f"Unknown connector kind '{kind}'", code="invalid_connector")
    spec = KINDS[kind]
    clean = {k: config[k] for k in spec["config"] if k in config and config[k] not in (None, "")}
    for k in REQUIRED[kind]:
        if not clean.get(k):
            raise ValidationFailed(f"'{k}' is required for this connector", code="invalid_connector")
    merged = {**(existing_secrets or {}), **{k: v for k, v in secrets.items() if k in spec["secrets"] and v}}
    for k in spec["secrets"]:
        if k not in spec.get("optional_secrets", []) and not merged.get(k):
            raise ValidationFailed(f"'{k}' is required for this connector", code="invalid_connector")
    _validate_cloud(kind, clean, merged)
    if kind == "watched_folder":
        root = get_settings().connector_folder_root
        if not root:
            raise ValidationFailed("Watched folders are disabled: set DOCUMIND_CONNECTOR_FOLDER_ROOT on the server",
                                   code="watched_folder_disabled")
        path = Path(str(clean["path"])).resolve()
        if not str(path).startswith(str(Path(root).resolve())):
            raise ValidationFailed(f"The folder must be inside {root}", code="invalid_connector")
        clean["path"] = str(path)
    if kind == "imap":
        clean["port"] = int(clean.get("port") or (993 if clean.get("use_ssl", True) else 143))
        clean["use_ssl"] = bool(clean.get("use_ssl", True))
        clean["mark_seen"] = bool(clean.get("mark_seen", True))
        clean["mailbox"] = clean.get("mailbox") or "INBOX"
        clean["keep_email"] = bool(clean.get("keep_email", True))
        clean["folder_by"] = clean.get("folder_by") if clean.get("folder_by") in ("sender", "sender_month", "month") else "none"
        senders = clean.get("allowed_senders") or []
        if isinstance(senders, str):
            senders = [s.strip().lower() for s in senders.split(",") if s.strip()]
        clean["allowed_senders"] = senders
    if kind in ("sharepoint_list", "http_records"):
        from app.models import ObjectType

        try:
            get_owned(db, ObjectType, tenant_id, uuid.UUID(str(clean["object_type_id"])), label="Object type")
        except ValueError as exc:
            raise ValidationFailed("Référentiel cible invalide", code="invalid_connector") from exc
        mapping = clean.get("mapping") or {}
        if isinstance(mapping, str):
            try:
                mapping = json.loads(mapping) if mapping.strip() else {}
            except ValueError as exc:
                raise ValidationFailed("Correspondance attendue en JSON, ex. {\"code\": \"Reference\", \"name\": \"Title\"}",
                                       code="invalid_connector") from exc
        if not isinstance(mapping, dict):
            raise ValidationFailed("Correspondance invalide", code="invalid_connector")
        clean["mapping"] = {str(k)[:80]: str(v)[:120] for k, v in mapping.items()}
    if kind in ("http_files", "http_records"):
        from urllib.parse import urlparse

        if urlparse(str(clean["url"])).scheme != "https":
            raise ValidationFailed("L'URL de l'API doit être en HTTPS", code="invalid_connector")
    schedule = config.get("schedule") or {}
    if isinstance(schedule, dict) and schedule.get("mode") in ("interval", "daily", "manual"):
        clean["schedule"] = {"mode": schedule["mode"], "hour": max(0, min(int(schedule.get("hour") or 2), 23))}
    if target_folder_id:
        get_owned(db, Folder, tenant_id, target_folder_id, label="Folder")
    if document_type_id:
        get_owned(db, DocumentType, tenant_id, document_type_id, label="Document type")
    return clean, merged


def _validate_cloud(kind: str, clean: dict[str, Any], secrets: dict[str, Any]) -> None:
    import re

    def bad(msg: str) -> ValidationFailed:
        return ValidationFailed(msg, code="invalid_connector")

    if kind == "s3":
        if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{1,61}[a-z0-9]", str(clean["bucket"])):
            raise bad("Invalid bucket name")
        endpoint = str(clean.get("endpoint") or "")
        if endpoint and not (endpoint.startswith("https://") or get_settings().environment in ("dev", "test")):
            raise bad("The S3 endpoint must use HTTPS")
        clean["region"] = clean.get("region") or "us-east-1"
    if kind == "azure_blob":
        if not re.fullmatch(r"[a-z0-9]{3,24}", str(clean["account"])):
            raise bad("Invalid storage account name")
        if not re.fullmatch(r"[a-z0-9](?!.*--)[a-z0-9-]{1,61}[a-z0-9]", str(clean["container"])):
            raise bad("Invalid container name")
        sas = str(secrets.get("sas_token") or "")
        if "sig=" not in sas or "sp=" not in sas:
            raise bad("The SAS token must contain sp= (permissions) and sig= (signature)")
    if kind == "google_drive":
        try:
            account = json.loads(str(secrets.get("service_account_json") or ""))
            assert account.get("type") == "service_account" and account.get("private_key") and account.get("client_email")
        except (ValueError, AssertionError) as exc:
            raise bad("Paste the JSON key of a Google service account") from exc
    if kind == "sftp":
        clean["port"] = int(clean.get("port") or 22)
        if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", str(clean["host_key_fingerprint"]).strip()):
            raise bad("Host key fingerprint expected as SHA256:… (ssh-keyscan host | ssh-keygen -lf -)")
        if not (secrets.get("password") or secrets.get("private_key")):
            raise bad("Provide a password or a private key")


def seal(secrets: dict[str, Any]) -> str | None:
    return encrypt(json.dumps(secrets)) if secrets else None


def unseal(c: Connector) -> dict[str, Any]:
    return json.loads(decrypt(c.secrets_encrypted)) if c.secrets_encrypted else {}


# ------------------------------------------------------------------ sources
def _decode(value: str | None) -> str:
    return str(make_header(decode_header(value))) if value else ""


def fetch_imap(c: Connector) -> Iterator[IncomingFile]:
    cfg, sec = c.config, unseal(c)
    factory = imap_factory or (imaplib.IMAP4_SSL if cfg.get("use_ssl", True) else imaplib.IMAP4)
    try:
        box = factory(cfg["host"], int(cfg.get("port") or 993))
        box.login(cfg["username"], sec["password"])
    except (imaplib.IMAP4.error, OSError) as exc:
        raise ConnectorError(f"IMAP connection failed: {exc}") from exc
    try:
        box.select(cfg.get("mailbox") or "INBOX")
        typ, data = box.search(None, "UNSEEN")
        allowed = [s.lower() for s in cfg.get("allowed_senders") or []]
        for num in (data[0].split() if data and data[0] else [])[:MAX_ITEMS_PER_RUN]:
            typ, parts = box.fetch(num, "(BODY.PEEK[])")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
            if raw is None:
                continue
            msg = email.message_from_bytes(raw)
            sender_name, sender = email.utils.parseaddr(msg.get("From", ""))
            sender = sender.lower()
            msg_id = (msg.get("Message-ID") or f"uid-{num.decode()}").strip()
            if allowed and not any(sender == a or sender.endswith("@" + a.lstrip("@")) for a in allowed):
                continue
            yield from mail_files(msg, raw, msg_id, cfg, _decode(sender_name), sender)
            if cfg.get("mark_seen", True):
                box.store(num, "+FLAGS", "\\Seen")
    finally:
        try:
            box.logout()
        except Exception as exc:  # noqa: BLE001
            log.debug("imap_logout_failed", extra={"error": str(exc)})


def mail_files(msg: Any, raw: bytes, msg_id: str, cfg: dict[str, Any], sender_name: str, sender: str) -> Iterator[IncomingFile]:
    """The e-mail itself (kept as a .eml document when ``keep_email``), then its attachments linked to it; all filed
    under the connector's folder, by sender and/or month when ``folder_by`` says so."""
    subject = _decode(msg.get("Subject") or "").strip() or "E-mail sans objet"
    try:
        date = email.utils.parsedate_to_datetime(msg.get("Date")) if msg.get("Date") else None
    except (TypeError, ValueError):
        date = None
    folder = mail_folder(cfg.get("folder_by"), sender_name, sender, date)
    links = list(dict.fromkeys(VIDEO_LINK.findall(_body_text(msg))))[:30]
    keep = cfg.get("keep_email", True)
    if keep:
        note = None
        if links:
            note = "Liens vidéo trouvés dans l'e-mail :\n" + "\n".join(f"• {u}" for u in links)
        safe = re.sub(r"[^\w\- ]+", " ", subject)[:80].strip() or "e-mail"
        yield IncomingFile(external_id=msg_id, name=f"{safe}.eml", data=raw, title=f"{subject} — {sender_name or sender}"[:300],
                           folder=folder, tags=["email", *(["lien-video"] if links else [])], note=note)
    for i, part in enumerate(msg.walk()):
        if part.get_content_disposition() not in ("attachment", "inline") or not part.get_filename():
            continue
        payload = part.get_payload(decode=True)
        if payload:
            yield IncomingFile(external_id=f"{msg_id}#{i}", name=_decode(part.get_filename()), data=payload,
                               parent=msg_id if keep else None, folder=folder,
                               tags=None if keep or not links else ["lien-video"],
                               note=None if keep or not links else "Liens vidéo trouvés dans l'e-mail :\n" + "\n".join(f"• {u}" for u in links))


def _subfolder(db: Session, tenant_id: uuid.UUID, parent_id: uuid.UUID | None, names: list[str], user_id: uuid.UUID | None) -> uuid.UUID | None:
    from sqlalchemy import func

    from app.models import Folder

    current = parent_id
    for name in names:
        row = db.scalar(select(Folder).where(Folder.tenant_id == tenant_id, Folder.deleted_at.is_(None),
                                             (Folder.parent_id == current) if current else Folder.parent_id.is_(None),
                                             func.lower(Folder.name) == name.lower()))
        if row is None:
            row = Folder(tenant_id=tenant_id, service_id=db.info.get("service_id"), parent_id=current, name=name, created_by=user_id)
            db.add(row)
            db.flush()
        current = row.id
    return current


def _graph_token(cfg: dict[str, Any], sec: dict[str, Any]) -> str:
    with httpx.Client(timeout=30, transport=graph_transport) as client:
        r = client.post(f"https://login.microsoftonline.com/{cfg['azure_tenant_id']}/oauth2/v2.0/token", data={
            "client_id": cfg["client_id"], "client_secret": sec["client_secret"],
            "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"})
    if r.status_code != 200:
        raise ConnectorError(f"Microsoft identity platform refused the credentials (HTTP {r.status_code})")
    return r.json()["access_token"]


def fetch_sharepoint(c: Connector) -> Iterator[IncomingFile]:
    cfg, sec = c.config, unseal(c)
    token = _graph_token(cfg, sec)
    folder = str(cfg.get("folder_path") or "").strip("/")
    base = f"https://graph.microsoft.com/v1.0/drives/{cfg['drive_id']}"
    url = f"{base}/root:/{folder}:/children" if folder else f"{base}/root/children"
    headers = {"Authorization": f"Bearer {token}"}
    with httpx.Client(timeout=60, transport=graph_transport, follow_redirects=True) as client:
        count = 0
        while url and count < MAX_ITEMS_PER_RUN:
            r = client.get(url, headers=headers)
            if r.status_code != 200:
                raise ConnectorError(f"Microsoft Graph error (HTTP {r.status_code}): {r.text[:200]}")
            body = r.json()
            for item in body.get("value", []):
                if "file" not in item:
                    continue
                version = item.get("cTag") or item.get("eTag") or item.get("lastModifiedDateTime", "")
                dl = client.get(f"{base}/items/{item['id']}/content", headers=headers)
                if dl.status_code != 200:
                    raise ConnectorError(f"Cannot download {item.get('name')} (HTTP {dl.status_code})")
                count += 1
                yield IncomingFile(external_id=f"{item['id']}@{version}", name=item["name"], data=dl.content)
            url = body.get("@odata.nextLink")


def fetch_folder(c: Connector) -> Iterator[IncomingFile]:
    root = Path(c.config["path"])
    if not root.is_dir():
        raise ConnectorError(f"Folder not found: {root}")
    done = root / "processed"
    for path in sorted(p for p in root.iterdir() if p.is_file() and not p.name.startswith("."))[:MAX_ITEMS_PER_RUN]:
        stat = path.stat()

        def move(p: Path = path) -> None:
            done.mkdir(exist_ok=True)
            shutil.move(str(p), str(done / p.name))

        yield IncomingFile(external_id=f"{path.name}:{stat.st_size}:{int(stat.st_mtime)}", name=path.name,
                           data=path.read_bytes(), finalize=move)


from app.services import connector_sources as _cloud  # noqa: E402 — sources share the types above
from app.services import connector_sources_ext as _ext  # noqa: E402

SOURCES: dict[str, Callable[[Connector], Iterator[IncomingFile]]] = {
    "imap": fetch_imap, "sharepoint": fetch_sharepoint, "watched_folder": fetch_folder,
    "s3": _cloud.fetch_s3, "azure_blob": _cloud.fetch_azure_blob, "google_drive": _cloud.fetch_google_drive,
    "sftp": _cloud.fetch_sftp, "onedrive": _ext.fetch_onedrive, "sharepoint_library": _ext.fetch_sharepoint_library,
    "outlook": _ext.fetch_outlook, "http_files": _ext.fetch_http_files}
RECORD_SOURCES: dict[str, Callable[[Connector], Iterator[dict[str, Any]]]] = {
    "sharepoint_list": _ext.records_sharepoint_list, "http_records": _ext.records_http_api}


# ------------------------------------------------------------------ run
def run(tenant_id: uuid.UUID, connector_id: uuid.UUID) -> dict[str, Any]:
    from app.services.document_service import upload_document
    from app.services.webhook_service import document_payload, emit
    from app.workers.celery_app import enqueue_processing

    imported, skipped, errors, queued = 0, 0, [], []
    imported_ids: dict[str, uuid.UUID] = {}
    with session_scope(tenant_id=tenant_id) as db:
        c = db.get(Connector, connector_id)
        if c is None:
            return {"error": "not_found"}
        seen = set(db.scalars(select(ConnectorItem.external_id).where(ConnectorItem.connector_id == c.id)))
        if c.kind in RECORD_SOURCES:
            return _run_records(db, c, seen)
        try:
            for f in SOURCES[c.kind](c):
                if f.external_id in seen:
                    skipped += 1
                    continue
                item = ConnectorItem(tenant_id=tenant_id, connector_id=c.id, external_id=f.external_id[:500],
                                     name=f.name[:500], status="imported")
                try:
                    with db.begin_nested():
                        folder_id = _subfolder(db, tenant_id, c.target_folder_id, f.folder, c.created_by) if f.folder else c.target_folder_id
                        outcome = upload_document(
                            db, tenant_id=tenant_id, user_id=c.created_by, stream=io.BytesIO(f.data), filename=f.name,
                            folder_id=folder_id, document_type_id=None if f.name.lower().endswith(".eml") else c.document_type_id,
                            title=f.title, tags=[*c.tags, f"source:{c.kind}", *(f.tags or []),
                                                 *(["review:inbox"] if c.config.get("require_review", c.kind == "imap") else [])])
                        if f.parent and f.parent in imported_ids:  # attachment ↔ the e-mail it came with
                            from app.models import DocumentRelation

                            db.add(DocumentRelation(tenant_id=tenant_id, source_document_id=imported_ids[f.parent],
                                                    target_document_id=outcome.document.id, relation_type="attachment", created_by=c.created_by))
                        if f.note and c.created_by:
                            from app.models import DocumentComment

                            db.add(DocumentComment(tenant_id=tenant_id, document_id=outcome.document.id, author_id=c.created_by,
                                                   kind="note", private=False, body=f.note, mentions=[]))
                    imported_ids[f.external_id] = outcome.document.id
                    item.document_id = outcome.document.id
                    queued.append(outcome.document.id)
                    emit(db, tenant_id, "document.uploaded", document_payload(outcome.document))
                    from app.services.event_rules import dispatch

                    dispatch(db, tenant_id, "document.created", outcome.document)
                    imported += 1
                except DomainError as exc:  # e.g. extension not allowed, empty file, quota
                    item.status, item.detail = "skipped", exc.message[:500]
                    skipped += 1
                db.add(item)
                seen.add(f.external_id)
                if f.finalize and item.status == "imported":
                    f.finalize()
            c.last_status, c.last_error = "ok", None
        except ConnectorError as exc:
            c.last_status, c.last_error = "error", exc.message[:1000]
            errors.append(exc.message)
        except Exception as exc:  # noqa: BLE001 - a broken source must not crash the scheduler
            log.exception("connector_failed", extra={"connector_id": str(connector_id)})
            c.last_status, c.last_error = "error", f"{type(exc).__name__}: {exc}"[:1000]
            errors.append(c.last_error)
        c.last_run_at = datetime.now(UTC)
        c.last_imported = imported
        c.total_imported += imported
    for doc_id in queued:  # after commit: the worker must see the rows
        enqueue_processing(tenant_id, doc_id)
    return {"imported": imported, "skipped": skipped, "errors": errors}


def _run_records(db: Session, c: Connector, seen: set[str]) -> dict[str, Any]:
    """Rows of a SharePoint list / JSON API → business references (created or updated by their code)."""
    from app.models import BusinessObject
    from app.models.objects import ObjectStatus
    from app.services import object_service

    created = updated = skipped = 0
    errors: list[str] = []
    type_id = uuid.UUID(str(c.config["object_type_id"]))
    mapping = c.config.get("mapping") or {}
    try:
        for row in RECORD_SOURCES[c.kind](c):
            code, name, attrs = _ext.map_record(row, mapping)
            marker = f"{code}@{row.get('_version') or row.get('updated_at') or row.get('modified') or hash(json.dumps(row, sort_keys=True, default=str))}"
            if marker[:500] in seen:
                skipped += 1
                continue
            existing = db.scalar(select(BusinessObject).where(BusinessObject.tenant_id == c.tenant_id, BusinessObject.object_type_id == type_id,
                                                              BusinessObject.code == code))
            try:
                with db.begin_nested():
                    object_service.save_object(db, c.tenant_id, c.created_by, object_id=existing.id if existing else None,
                                               object_type_id=type_id, code=code, name=name,
                                               description=existing.description if existing else None,
                                               status=existing.status if existing else ObjectStatus.active,
                                               attributes={**(existing.attributes if existing else {}), **attrs})
                if existing:
                    updated += 1
                else:
                    created += 1
                db.add(ConnectorItem(tenant_id=c.tenant_id, connector_id=c.id, external_id=marker[:500], name=name[:500],
                                     status="updated" if existing else "imported"))
                seen.add(marker[:500])
            except DomainError as exc:
                skipped += 1
                errors.append(f"{code} : {exc.message}"[:200])
        c.last_status, c.last_error = ("ok", None) if not errors else ("ok", "; ".join(errors[:3])[:1000])
    except ConnectorError as exc:
        c.last_status, c.last_error = "error", exc.message[:1000]
        errors.append(exc.message)
    except Exception as exc:  # noqa: BLE001
        log.exception("connector_records_failed", extra={"connector_id": str(c.id)})
        c.last_status, c.last_error = "error", f"{type(exc).__name__}: {exc}"[:1000]
        errors.append(c.last_error)
    c.last_run_at = datetime.now(UTC)
    c.last_imported = created + updated
    c.total_imported += created + updated
    return {"imported": created + updated, "created": created, "updated": updated, "skipped": skipped, "errors": errors}


def _due(c: Connector, now: datetime) -> bool:
    sched = (c.config or {}).get("schedule") or {}
    mode = sched.get("mode") or "interval"
    if mode == "manual":
        return False
    if mode == "daily":
        hour = sched.get("hour")
        slot = now.replace(hour=2 if hour in (None, "") else int(hour) % 24, minute=0, second=0, microsecond=0)  # 0 = midnight
        return now >= slot and (c.last_run_at is None or c.last_run_at < slot)
    return c.last_run_at is None or c.last_run_at + timedelta(minutes=c.poll_minutes) <= now


def run_due(now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(UTC)
    with session_scope(bypass_rls=True) as db:
        from app.services.license_service import module_enabled

        due = [(c.tenant_id, c.id) for c in db.scalars(select(Connector).where(Connector.is_active.is_(True)))
               if _due(c, now) and module_enabled(db, c.tenant_id, f"connector.{c.kind}")]
    total = 0
    for tenant_id, cid in due:
        total += run(tenant_id, cid).get("imported", 0)
    return {"connectors": len(due), "imported": total}


def connector_out(c: Connector) -> dict[str, Any]:
    sec_keys = KINDS.get(c.kind, {}).get("secrets", [])
    stored = unseal(c) if c.secrets_encrypted else {}
    return {"id": str(c.id), "name": c.name, "kind": c.kind, "kind_label": KINDS.get(c.kind, {}).get("label"),
            "config": c.config, "secrets_set": {k: bool(stored.get(k)) for k in sec_keys},
            "target_folder_id": str(c.target_folder_id) if c.target_folder_id else None,
            "document_type_id": str(c.document_type_id) if c.document_type_id else None, "tags": c.tags,
            "poll_minutes": c.poll_minutes, "is_active": c.is_active, "last_run_at": c.last_run_at,
            "last_status": c.last_status, "last_error": c.last_error, "last_imported": c.last_imported,
            "total_imported": c.total_imported, "created_at": c.created_at}
