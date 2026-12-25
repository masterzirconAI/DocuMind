"""More import sources: OneDrive (a user's drive), Outlook / Microsoft 365 mailbox, SharePoint library by site URL,
SharePoint list (rows → business references), and any HTTPS JSON API (files or records).

Every source is enabled per organisation by the Pilot (module ``connector.<kind>``) and configured by the
administrator (Administration → Intégrations). Secrets are encrypted and never returned.
"""
from __future__ import annotations

import base64
import re
import uuid
from collections.abc import Iterator
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from app.models import Connector
from app.services import connector_service as _cs
from app.services.connector_service import MAX_ITEMS_PER_RUN, ConnectorError, IncomingFile, _graph_token, unseal

GRAPH = "https://graph.microsoft.com/v1.0"


def _client() -> httpx.Client:
    return httpx.Client(timeout=60, transport=_cs.graph_transport, follow_redirects=True)


def _drive_children(client: httpx.Client, headers: dict[str, str], base: str, folder: str) -> Iterator[IncomingFile]:
    url = f"{base}/root:/{quote(folder)}:/children" if folder else f"{base}/root/children"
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


def fetch_onedrive(c: Connector) -> Iterator[IncomingFile]:
    """A person's OneDrive (app-only Graph permission Files.Read.All)."""
    cfg, sec = c.config, unseal(c)
    headers = {"Authorization": f"Bearer {_graph_token(cfg, sec)}"}
    with _client() as client:
        yield from _drive_children(client, headers, f"{GRAPH}/users/{quote(cfg['user'])}/drive",
                                   str(cfg.get("folder_path") or "").strip("/"))


def resolve_site(client: httpx.Client, headers: dict[str, str], site_url: str) -> str:
    u = urlparse(site_url)
    if u.scheme != "https" or not u.hostname or not u.hostname.endswith(".sharepoint.com"):
        raise ConnectorError("Adresse de site SharePoint attendue : https://<organisation>.sharepoint.com/sites/<site>")
    r = client.get(f"{GRAPH}/sites/{u.hostname}:{u.path.rstrip('/') or '/'}", headers=headers)
    if r.status_code != 200:
        raise ConnectorError(f"Site SharePoint introuvable (HTTP {r.status_code})")
    return str(r.json()["id"])


def fetch_sharepoint_library(c: Connector) -> Iterator[IncomingFile]:
    """A document library named in a SharePoint site (no need to know the drive id)."""
    cfg, sec = c.config, unseal(c)
    headers = {"Authorization": f"Bearer {_graph_token(cfg, sec)}"}
    with _client() as client:
        site = resolve_site(client, headers, cfg["site_url"])
        r = client.get(f"{GRAPH}/sites/{site}/drives", headers=headers)
        if r.status_code != 200:
            raise ConnectorError(f"Bibliothèques inaccessibles (HTTP {r.status_code})")
        wanted = str(cfg.get("library") or "Documents").strip().lower()
        drive = next((d for d in r.json().get("value", []) if str(d.get("name", "")).lower() == wanted), None)
        if drive is None:
            raise ConnectorError(f"Bibliothèque « {cfg.get('library')} » introuvable dans le site")
        yield from _drive_children(client, headers, f"{GRAPH}/drives/{drive['id']}", str(cfg.get("folder_path") or "").strip("/"))


def fetch_outlook(c: Connector) -> Iterator[IncomingFile]:
    """Attachments of a Microsoft 365 mailbox folder (Graph Mail.Read application permission)."""
    cfg, sec = c.config, unseal(c)
    headers = {"Authorization": f"Bearer {_graph_token(cfg, sec)}"}
    folder = str(cfg.get("mail_folder") or "inbox")
    senders = {s.strip().lower() for s in str(cfg.get("allowed_senders") or "").split(",") if s.strip()}
    base = f"{GRAPH}/users/{quote(cfg['user'])}"
    url = f"{base}/mailFolders/{quote(folder)}/messages?$filter=hasAttachments eq true&$top=25&$select=id,subject,from,receivedDateTime"
    count = 0
    with _client() as client:
        while url and count < MAX_ITEMS_PER_RUN:
            r = client.get(url, headers=headers)
            if r.status_code != 200:
                raise ConnectorError(f"Boîte Microsoft 365 inaccessible (HTTP {r.status_code}): {r.text[:200]}")
            body = r.json()
            for msg in body.get("value", []):
                sender = str(((msg.get("from") or {}).get("emailAddress") or {}).get("address") or "").lower()
                if senders and sender not in senders and sender.split("@")[-1] not in senders:
                    continue
                atts = client.get(f"{base}/messages/{msg['id']}/attachments", headers=headers)
                if atts.status_code != 200:
                    continue
                for att in atts.json().get("value", []):
                    if att.get("@odata.type") != "#microsoft.graph.fileAttachment" or att.get("isInline"):
                        continue
                    count += 1
                    yield IncomingFile(external_id=f"{msg['id']}:{att['id']}", name=str(att.get("name") or "piece-jointe"),
                                       data=base64.b64decode(att.get("contentBytes") or ""))
            url = body.get("@odata.nextLink")


# ------------------------------------------------------------------ records (→ business references)
def records_sharepoint_list(c: Connector) -> Iterator[dict[str, Any]]:
    cfg, sec = c.config, unseal(c)
    headers = {"Authorization": f"Bearer {_graph_token(cfg, sec)}"}
    with _client() as client:
        site = resolve_site(client, headers, cfg["site_url"])
        url = f"{GRAPH}/sites/{site}/lists/{quote(str(cfg['list_name']))}/items?expand=fields&$top=200"
        count = 0
        while url and count < 2000:
            r = client.get(url, headers=headers)
            if r.status_code != 200:
                raise ConnectorError(f"Liste SharePoint inaccessible (HTTP {r.status_code}): {r.text[:200]}")
            body = r.json()
            for item in body.get("value", []):
                count += 1
                yield {"_id": item.get("id"), "_version": item.get("eTag"), **(item.get("fields") or {})}
            url = body.get("@odata.nextLink")


def _public_https(url: str) -> None:
    from app.services.webhook_service import _forbid_private

    u = urlparse(url)
    if u.scheme != "https" or not u.hostname:
        raise ConnectorError("L'URL doit être en HTTPS")
    try:
        _forbid_private(u.hostname)
    except Exception as exc:  # noqa: BLE001
        raise ConnectorError("Adresse privée ou locale refusée") from exc


def _items(data: Any, path: str | None) -> list[Any]:
    for part in [p for p in (path or "").split(".") if p]:
        data = data.get(part) if isinstance(data, dict) else None
    return data if isinstance(data, list) else []


def _http_json(c: Connector) -> list[Any]:
    cfg, sec = c.config, unseal(c)
    _public_https(cfg["url"])
    headers = {"Accept": "application/json"}
    if sec.get("auth_header"):
        name, _, value = str(sec["auth_header"]).partition(":")
        headers[name.strip() or "Authorization"] = value.strip()
    with httpx.Client(timeout=60, transport=_cs.graph_transport, follow_redirects=False) as client:
        r = client.get(cfg["url"], headers=headers)
    if r.status_code != 200:
        raise ConnectorError(f"L'API a répondu HTTP {r.status_code}")
    try:
        return _items(r.json(), cfg.get("items_path"))
    except ValueError as exc:
        raise ConnectorError("La réponse n'est pas du JSON") from exc


def records_http_api(c: Connector) -> Iterator[dict[str, Any]]:
    for row in _http_json(c)[:5000]:
        if isinstance(row, dict):
            yield row


def fetch_http_files(c: Connector) -> Iterator[IncomingFile]:
    """Each item of the JSON list carries a file URL (field `file_url_field`) and a name."""
    cfg, sec = c.config, unseal(c)
    url_field, name_field = cfg.get("file_url_field") or "url", cfg.get("file_name_field") or "name"
    headers = {}
    if sec.get("auth_header"):
        n, _, v = str(sec["auth_header"]).partition(":")
        headers[n.strip() or "Authorization"] = v.strip()
    with httpx.Client(timeout=120, transport=_cs.graph_transport, follow_redirects=False) as client:
        for i, row in enumerate(_http_json(c)[:MAX_ITEMS_PER_RUN]):
            if not isinstance(row, dict) or not row.get(url_field):
                continue
            file_url = str(row[url_field])
            _public_https(file_url)
            dl = client.get(file_url, headers=headers)
            if dl.status_code != 200:
                continue
            name = str(row.get(name_field) or file_url.rsplit("/", 1)[-1] or f"fichier-{i}")
            yield IncomingFile(external_id=f"{row.get('id') or file_url}@{row.get('updated_at') or row.get('version') or ''}",
                               name=re.sub(r"[\\/]", "_", name)[:200], data=dl.content)


def map_record(row: dict[str, Any], mapping: dict[str, str]) -> tuple[str, str, dict[str, Any]]:
    """mapping: {"code": "<source field>", "name": "<source field>", "<technical_name>": "<source field>", …}"""
    code = str(row.get(mapping.get("code") or "_id") or row.get("_id") or row.get("id") or uuid.uuid4().hex[:10])[:80]
    name = str(row.get(mapping.get("name") or "Title") or row.get("Title") or row.get("name") or code)[:300]
    attrs = {k: row.get(v) for k, v in mapping.items() if k not in ("code", "name") and v in row}
    return code, name, attrs
