"""More import sources: OneDrive, Outlook, SharePoint library by URL, SharePoint list → references, HTTPS API; schedules."""
from __future__ import annotations

import base64
from datetime import UTC, datetime

import httpx
from fastapi.testclient import TestClient

from app.services import connector_service, webhook_service
from tests.conftest import auth

AZ = {"azure_tenant_id": "contoso.onmicrosoft.com", "client_id": "app-id"}


def _graph(request: httpx.Request) -> httpx.Response:
    if "login.microsoftonline.com" in request.url.host:
        return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
    p = request.url.path
    if p.endswith("/users/paul@contoso.com/drive/root:/Scans:/children"):
        return httpx.Response(200, json={"value": [{"id": "D1", "name": "scan-001.txt", "file": {}, "cTag": "v1"}]})
    if p.endswith("/items/D1/content") or p.endswith("/items/L1/content"):
        return httpx.Response(200, content=b"Document scanne numero 1 du service achats")
    if "/sites/contoso.sharepoint.com:/sites/achats" in p:
        return httpx.Response(200, json={"id": "site-1"})
    if p.endswith("/sites/site-1/drives"):
        return httpx.Response(200, json={"value": [{"id": "drv-9", "name": "Factures"}]})
    if p.endswith("/drives/drv-9/root/children"):
        return httpx.Response(200, json={"value": [{"id": "L1", "name": "facture-lib.txt", "file": {}, "cTag": "x"}]})
    if p.endswith("/lists/Fournisseurs/items"):
        return httpx.Response(200, json={"value": [
            {"id": "1", "eTag": "e1", "fields": {"Title": "Atlas SARL", "Reference": "FRN-001", "Ville": "Casablanca"}},
            {"id": "2", "eTag": "e1", "fields": {"Title": "Helios", "Reference": "FRN-002", "Ville": "Rabat"}}]})
    if p.endswith("/mailFolders/inbox/messages"):
        return httpx.Response(200, json={"value": [{"id": "M1", "from": {"emailAddress": {"address": "factures@atlas.ma"}}}]})
    if p.endswith("/messages/M1/attachments"):
        return httpx.Response(200, json={"value": [{"@odata.type": "#microsoft.graph.fileAttachment", "id": "A1", "name": "facture.txt",
                                                    "contentBytes": base64.b64encode(b"Facture Atlas pour Outlook").decode()}]})
    if request.url.host == "api.example.com":
        return httpx.Response(200, json={"data": {"rows": [{"code": "CLI-9", "label": "Client Neo", "city": "Fès", "updated_at": "1"}]}})
    return httpx.Response(404, text=p)


def test_new_sources_import_documents_and_references(client: TestClient, two_tenants: dict, monkeypatch) -> None:
    admin = auth(two_tenants["token_a"])
    monkeypatch.setattr(connector_service, "graph_transport", httpx.MockTransport(_graph))
    monkeypatch.setattr(webhook_service, "_forbid_private", lambda host: None)
    kinds = client.get("/api/v1/integrations/connectors/kinds", headers=admin).json()
    assert {"onedrive", "sharepoint_library", "sharepoint_list", "outlook", "http_files", "http_records"} <= set(kinds)
    assert "enabled" in kinds["onedrive"]

    def make(kind: str, config: dict, secrets: dict | None = None) -> dict:
        r = client.post("/api/v1/integrations/connectors", headers=admin, json={
            "name": kind, "kind": kind, "config": config, "secrets": secrets if secrets is not None else {"client_secret": "s"}})
        assert r.status_code in (200, 201), r.text
        return r.json()

    def run(c: dict) -> dict:
        return client.post(f"/api/v1/integrations/connectors/{c['id']}/run", headers=admin).json()

    od = make("onedrive", {**AZ, "user": "paul@contoso.com", "folder_path": "Scans"})
    assert run(od)["imported"] == 1 and run(od)["imported"] == 0
    lib = make("sharepoint_library", {**AZ, "site_url": "https://contoso.sharepoint.com/sites/achats", "library": "Factures"})
    assert run(lib)["imported"] == 1
    ol = make("outlook", {**AZ, "user": "compta@contoso.com", "allowed_senders": "atlas.ma"})
    assert run(ol)["imported"] == 1

    otype = {t["code"]: t for t in client.get("/api/v1/object-types", headers=admin).json()}["supplier"]
    sl = make("sharepoint_list", {**AZ, "site_url": "https://contoso.sharepoint.com/sites/achats", "list_name": "Fournisseurs",
                                  "object_type_id": otype["id"], "mapping": '{"code": "Reference", "name": "Title"}'})
    r = run(sl)
    assert r["created"] == 2, r
    assert run(sl)["imported"] == 0  # unchanged rows are skipped
    objs = client.get(f"/api/v1/objects?object_type_id={otype['id']}", headers=admin).json()
    items = objs["items"] if isinstance(objs, dict) else objs
    assert {"FRN-001", "FRN-002"} <= {o["code"] for o in items}

    api = make("http_records", {"url": "https://api.example.com/v1/clients", "items_path": "data.rows", "object_type_id": otype["id"],
                                "mapping": {"code": "code", "name": "label"}}, secrets={"auth_header": "Authorization: Bearer t"})
    assert run(api)["created"] == 1
    assert client.post("/api/v1/integrations/connectors", headers=admin, json={
        "name": "x", "kind": "http_records", "config": {"url": "http://api.example.com", "object_type_id": otype["id"]}, "secrets": {}}).status_code == 422

    # schedules: manual never runs automatically; daily runs once after its hour
    c = connector_service
    from app.database.session import session_scope
    from app.models import Connector
    with session_scope(bypass_rls=True) as db:
        row = db.get(Connector, __import__("uuid").UUID(od["id"]))
        row.config = {**row.config, "schedule": {"mode": "manual"}}
        assert c._due(row, datetime.now(UTC)) is False
        row.config = {**row.config, "schedule": {"mode": "daily", "hour": 0}}
        row.last_run_at = None
        assert c._due(row, datetime.now(UTC)) is True
        assert c._due(row, datetime(2026, 1, 5, 0, 30, tzinfo=UTC)) is True  # midnight is an hour, not "unset"
        row.config = {**row.config, "schedule": {"mode": "daily"}}
        assert c._due(row, datetime(2026, 1, 5, 0, 30, tzinfo=UTC)) is False  # default: 2 am
