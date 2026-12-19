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
                                                       "allowed_senders", "mark_seen", "require_review"],
             "secrets": ["password"]},
    "sharepoint": {"label": "SharePoint / OneDrive (Microsoft Graph)",
                   "config": ["azure_tenant_id", "client_id", "drive_id", "folder_path"], "secrets": ["client_secret"]},
    "watched_folder": {"label": "Dossier surveillé (serveur)", "config": ["path"], "secrets": []},
    "s3": {"label": "Amazon S3 / stockage compatible S3", "config": ["bucket", "region", "prefix", "endpoint"],
           "secrets": ["access_key_id", "secret_access_key"]},
    "azure_blob": {"label": "Azure Blob Storage", "config": ["account", "container", "prefix"], "secrets": ["sas_token"]},
    "google_drive": {"label": "Google Drive (compte de service)", "config": ["folder_id"],
                     "secrets": ["service_account_json"]},
    "sftp": {"label": "Serveur SFTP", "config": ["host", "port", "username", "path", "move_to", "host_key_fingerprint"],
             "secrets": ["password", "private_key", "passphrase"], "optional_secrets": ["password", "private_key", "passphrase"]},
}
REQUIRED = {"imap": ["host", "username"], "sharepoint": ["azure_tenant_id", "client_id", "drive_id"],
            "watched_folder": ["path"], "s3": ["bucket"], "azure_blob": ["account", "container"],
            "google_drive": ["folder_id"], "sftp": ["host", "username", "host_key_fingerprint"]}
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
        senders = clean.get("allowed_senders") or []
        if isinstance(senders, str):
            senders = [s.strip().lower() for s in senders.split(",") if s.strip()]
        clean["allowed_senders"] = senders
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
            sender = email.utils.parseaddr(msg.get("From", ""))[1].lower()
            msg_id = (msg.get("Message-ID") or f"uid-{num.decode()}").strip()
            if allowed and not any(sender == a or sender.endswith("@" + a.lstrip("@")) for a in allowed):
                continue
            for i, part in enumerate(msg.walk()):
                if part.get_content_disposition() not in ("attachment", "inline") or not part.get_filename():
                    continue
                payload = part.get_payload(decode=True)
                if payload:
                    yield IncomingFile(external_id=f"{msg_id}#{i}", name=_decode(part.get_filename()), data=payload)
            if cfg.get("mark_seen", True):
                box.store(num, "+FLAGS", "\\Seen")
    finally:
        try:
            box.logout()
        except Exception as exc:  # noqa: BLE001
            log.debug("imap_logout_failed", extra={"error": str(exc)})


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

SOURCES: dict[str, Callable[[Connector], Iterator[IncomingFile]]] = {
    "imap": fetch_imap, "sharepoint": fetch_sharepoint, "watched_folder": fetch_folder,
    "s3": _cloud.fetch_s3, "azure_blob": _cloud.fetch_azure_blob, "google_drive": _cloud.fetch_google_drive,
    "sftp": _cloud.fetch_sftp}


# ------------------------------------------------------------------ run
def run(tenant_id: uuid.UUID, connector_id: uuid.UUID) -> dict[str, Any]:
    from app.services.document_service import upload_document
    from app.services.webhook_service import document_payload, emit
    from app.workers.celery_app import enqueue_processing

    imported, skipped, errors, queued = 0, 0, [], []
    with session_scope(tenant_id=tenant_id) as db:
        c = db.get(Connector, connector_id)
        if c is None:
            return {"error": "not_found"}
        seen = set(db.scalars(select(ConnectorItem.external_id).where(ConnectorItem.connector_id == c.id)))
        try:
            for f in SOURCES[c.kind](c):
                if f.external_id in seen:
                    skipped += 1
                    continue
                item = ConnectorItem(tenant_id=tenant_id, connector_id=c.id, external_id=f.external_id[:500],
                                     name=f.name[:500], status="imported")
                try:
                    with db.begin_nested():
                        outcome = upload_document(
                            db, tenant_id=tenant_id, user_id=c.created_by, stream=io.BytesIO(f.data), filename=f.name,
                            folder_id=c.target_folder_id, document_type_id=c.document_type_id, title=None,
                            tags=[*c.tags, f"source:{c.kind}",
                                  *(["review:inbox"] if c.config.get("require_review", c.kind == "imap") else [])])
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


def run_due(now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(UTC)
    with session_scope(bypass_rls=True) as db:
        from app.services.license_service import module_enabled

        due = [(c.tenant_id, c.id) for c in db.scalars(select(Connector).where(Connector.is_active.is_(True)))
               if (c.last_run_at is None or c.last_run_at + timedelta(minutes=c.poll_minutes) <= now)
               and module_enabled(db, c.tenant_id, f"connector.{c.kind}")]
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
