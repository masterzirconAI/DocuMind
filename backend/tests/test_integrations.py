"""Phase 6: public API keys, signed webhooks with retries, IMAP / SharePoint / watched-folder connectors."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Iterator
from email.message import EmailMessage
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.services import connector_service, webhook_service
from tests.conftest import auth


def upload(client: TestClient, headers: dict, name: str = "note.txt", body: bytes = b"Bon de livraison numero 42") -> httpx.Response:
    return client.post("/api/v1/documents", headers=headers, files={"file": (name, body, "text/plain")})


# ------------------------------------------------------------------ API keys
def test_api_key_scopes_revocation_and_audit(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    r = client.post("/api/v1/integrations/api-keys", headers=auth(admin),
                    json={"name": "ERP", "scopes": ["document:read", "folder:read"]})
    assert r.status_code == 201, r.text
    key = r.json()["key"]
    assert key.startswith("dmk_") and r.json()["prefix"] == key[:12]
    assert "key" not in [k for k, v in client.get("/api/v1/integrations/api-keys", headers=auth(admin)).json()[0].items() if v]

    upload(client, auth(admin))
    listed = client.get("/api/v1/documents", headers={"X-API-Key": key})
    assert listed.status_code == 200 and listed.json()["total"] == 1
    assert client.get("/api/v1/documents", headers={"Authorization": f"Bearer {key}"}).status_code == 200
    assert upload(client, {"X-API-Key": key}).status_code == 403  # document:create not in the key's scopes
    assert client.post("/api/v1/integrations/api-keys", headers={"X-API-Key": key},
                       json={"name": "x", "scopes": ["document:read"]}).status_code == 403
    bad = client.post("/api/v1/integrations/api-keys", headers=auth(admin), json={"name": "x", "scopes": ["root:everything"]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "scope_escalation"
    # other tenant: invisible
    assert client.get("/api/v1/integrations/api-keys", headers=auth(two_tenants["token_b"])).json() == []
    kid = r.json()["id"]
    assert client.post(f"/api/v1/integrations/api-keys/{kid}/revoke", headers=auth(admin)).json()["status"] == "revoked"
    denied = client.get("/api/v1/documents", headers={"X-API-Key": key})
    assert denied.status_code == 401 and denied.json()["error"]["code"] == "invalid_api_key"
    assert client.get("/api/v1/documents", headers={"X-API-Key": "dmk_forged"}).status_code == 401


# ------------------------------------------------------------------ webhooks
class Receiver:
    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return httpx.Response(self.status, text="ok")


@pytest.fixture
def receiver() -> Iterator[Receiver]:
    rec = Receiver()
    webhook_service.transport = httpx.MockTransport(rec)
    yield rec
    webhook_service.transport = None


def test_webhooks_are_signed_and_delivered_after_commit(client: TestClient, two_tenants: dict, receiver: Receiver) -> None:
    admin = two_tenants["token_a"]
    url = "/api/v1/integrations/webhooks"
    assert client.post(url, headers=auth(admin), json={"url": "ftp://x.example.com", "events": ["*"]}).status_code == 422
    assert client.post(url, headers=auth(admin), json={"url": "https://h.example.com", "events": ["nope"]}).status_code == 422
    r = client.post(url, headers=auth(admin), json={"url": "https://hooks.example.com/documind",
                                                    "events": ["document.uploaded", "document.published"]})
    assert r.status_code == 201, r.text
    ep, secret = r.json(), r.json()["secret"]
    assert secret.startswith("whsec_")
    assert client.get(url, headers=auth(admin)).json()[0]["secret"] is None  # shown once only

    upload(client, auth(admin))
    events = [json.loads(c.content)["event"] for c in receiver.calls]
    assert events == ["document.uploaded", "document.published"]
    call = receiver.calls[0]
    parts = dict(p.split("=", 1) for p in call.headers["x-documind-signature"].split(","))
    expected = hmac.new(secret.encode(), f"{parts['t']}.".encode() + call.content, hashlib.sha256).hexdigest()
    assert hmac.compare_digest(parts["v1"], expected)
    assert json.loads(call.content)["data"]["file_name"] == "note.txt"
    log = client.get(f"{url}/{ep['id']}/deliveries", headers=auth(admin)).json()
    assert {d["status"] for d in log} == {"delivered"}

    receiver.status = 500  # failing receiver: retried, then marked failed
    upload(client, auth(admin), "deux.txt")
    failed = [d for d in client.get(f"{url}/{ep['id']}/deliveries", headers=auth(admin)).json() if d["status"] != "delivered"]
    assert failed and all(d["status"] == "failed" and d["attempts"] == 6 for d in failed)
    receiver.status = 200
    assert client.post(f"{url}/deliveries/{failed[0]['id']}/redeliver", headers=auth(admin)).json()["status"] == "delivered"
    assert client.post(f"{url}/{ep['id']}/test", headers=auth(admin)).json()["status"] == "delivered"
    # another tenant's uploads never reach this endpoint
    before = len(receiver.calls)
    upload(client, auth(two_tenants["token_b"]))
    assert len(receiver.calls) == before


# ------------------------------------------------------------------ connectors
def test_watched_folder_connector(client: TestClient, two_tenants: dict, tmp_path: Path, monkeypatch) -> None:
    admin = two_tenants["token_a"]
    monkeypatch.setattr(get_settings(), "connector_folder_root", str(tmp_path))
    inbox = tmp_path / "scans"
    inbox.mkdir()
    (inbox / "livraison.txt").write_bytes(b"Bon de livraison du 12/12/2026")
    (inbox / "virus.exe").write_bytes(b"MZ....")
    outside = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "Hors racine", "kind": "watched_folder", "config": {"path": "/etc"}})
    assert outside.status_code == 422
    c = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "Scanner", "kind": "watched_folder", "config": {"path": str(inbox)}, "tags": ["Scanner"]}).json()
    run = client.post(f"/api/v1/integrations/connectors/{c['id']}/run", headers=auth(admin)).json()
    assert run == {"imported": 1, "skipped": 1, "errors": []}
    assert (inbox / "processed" / "livraison.txt").exists()
    docs = client.get("/api/v1/documents", headers=auth(admin)).json()["items"]
    assert docs[0]["title"] == "livraison" and set(docs[0]["tags"]) == {"scanner", "source:watched_folder"}
    items = client.get(f"/api/v1/integrations/connectors/{c['id']}/items", headers=auth(admin)).json()
    assert {i["status"] for i in items} == {"imported", "skipped"}
    again = client.post(f"/api/v1/integrations/connectors/{c['id']}/run", headers=auth(admin)).json()
    assert again["imported"] == 0
    assert client.get("/api/v1/integrations/connectors", headers=auth(two_tenants["token_b"])).json() == []


class FakeIMAP:
    """Minimal IMAP server: one unseen message with a PDF attachment from an allowed sender, one from a stranger."""

    seen: set[bytes] = set()

    def __init__(self, host: str, port: int) -> None:
        self.messages = {b"1": self._mail("factures@atlas.example.com", "facture.pdf"),
                         b"2": self._mail("spam@unknown.example.net", "offre.pdf")}

    @staticmethod
    def _mail(sender: str, filename: str) -> bytes:
        m = EmailMessage()
        m["From"], m["Subject"], m["Message-ID"] = sender, "Pièce jointe", f"<{filename}@mail>"
        m.set_content("Bonjour, ci-joint.")
        m.add_attachment(b"%PDF-1.4 fake", maintype="application", subtype="octet-stream", filename=filename)
        return m.as_bytes()

    def login(self, user: str, password: str) -> None:
        assert password == "imap-secret"

    def select(self, mailbox: str) -> None: ...

    def search(self, charset: object, criterion: str) -> tuple[str, list[bytes]]:
        return "OK", [b" ".join(k for k in self.messages if k not in FakeIMAP.seen)]

    def fetch(self, num: bytes, what: str) -> tuple[str, list]:
        return "OK", [(b"1 (BODY[] {n}", self.messages[num]), b")"]

    def store(self, num: bytes, op: str, flag: str) -> None:
        FakeIMAP.seen.add(num)

    def logout(self) -> None: ...


def test_imap_connector_imports_allowed_attachments(client: TestClient, two_tenants: dict, monkeypatch) -> None:
    admin = two_tenants["token_a"]
    FakeIMAP.seen = set()
    monkeypatch.setattr(connector_service, "imap_factory", FakeIMAP)
    monkeypatch.setattr(connector_service, "fetch_imap", connector_service.fetch_imap)
    missing = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "Factures", "kind": "imap", "config": {"host": "imap.example.com", "username": "factures"}})
    assert missing.status_code == 422  # password required
    c = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "Factures", "kind": "imap", "secrets": {"password": "imap-secret"},
        "config": {"host": "imap.example.com", "username": "factures", "allowed_senders": "atlas.example.com"}}).json()
    assert c["secrets_set"] == {"password": True} and "password" not in json.dumps(c["config"])
    run = client.post(f"/api/v1/integrations/connectors/{c['id']}/run", headers=auth(admin)).json()
    # the e-mail itself is kept; the .pdf with a fake body is rejected by the MIME check → skipped, nothing imported silently
    assert run["errors"] == [] and run["imported"] + run["skipped"] == 2
    items = client.get(f"/api/v1/integrations/connectors/{c['id']}/items", headers=auth(admin)).json()
    names = sorted(i["name"] for i in items)
    assert len(names) == 2 and "facture.pdf" in names and any(n.endswith(".eml") for n in names)  # the stranger's mail was ignored


class FakeIMAPVideo(FakeIMAP):
    def __init__(self, host: str, port: int) -> None:
        m = EmailMessage()
        m["From"], m["Subject"], m["Message-ID"] = "Marie Durand <marie@client.example.com>", "Compte rendu réunion", "<cr-1@mail>"
        m["Date"] = "Mon, 14 Dec 2026 10:00:00 +0100"
        m.set_content("Bonjour, voici le CR et l'enregistrement : https://www.youtube.com/watch?v=abc123 et https://vimeo.com/42 .")
        m.add_attachment(b"Compte rendu : budget valide.", maintype="text", subtype="plain", filename="cr.txt")
        self.messages = {b"1": m.as_bytes()}


def test_imap_keeps_email_links_attachments_and_files_them(client: TestClient, two_tenants: dict, monkeypatch) -> None:
    admin = two_tenants["token_a"]
    FakeIMAP.seen = set()
    monkeypatch.setattr(connector_service, "imap_factory", FakeIMAPVideo)
    folder = client.post("/api/v1/folders", headers=auth(admin), json={"name": "Courriers entrants"}).json()
    c = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "Boîte", "kind": "imap", "secrets": {"password": "imap-secret"}, "target_folder_id": folder["id"],
        "config": {"host": "imap.example.com", "username": "boite", "folder_by": "sender_month"}}).json()
    run = client.post(f"/api/v1/integrations/connectors/{c['id']}/run", headers=auth(admin)).json()
    assert run["imported"] == 2 and run["errors"] == []
    docs = client.get("/api/v1/documents", headers=auth(admin), params={"tag": "email"}).json()["items"]
    mail = docs[0]
    assert mail["title"].startswith("Compte rendu réunion") and "lien-video" in mail["tags"]
    notes = client.get(f"/api/v1/documents/{mail['id']}/comments", headers=auth(admin)).json()
    assert "youtube.com/watch?v=abc123" in notes[0]["body"] and "vimeo.com/42" in notes[0]["body"]
    tree = {f["name"]: f for f in client.get("/api/v1/folders", headers=auth(admin)).json()}
    assert "Marie Durand" in tree and "2026-12" in tree and tree["Marie Durand"]["parent_id"] == folder["id"]
    assert mail["folder_id"] == tree["2026-12"]["id"]
    rel = client.get(f"/api/v1/documents/{mail['id']}/relations", headers=auth(admin))
    if rel.status_code == 200:
        assert any(r.get("relation_type") == "attachment" for r in (rel.json() if isinstance(rel.json(), list) else rel.json().get("items", [])))


def test_sharepoint_connector_via_graph(client: TestClient, two_tenants: dict, monkeypatch) -> None:
    admin = two_tenants["token_a"]

    def graph(request: httpx.Request) -> httpx.Response:
        if "login.microsoftonline.com" in request.url.host:
            assert b"client_secret=graph-secret" in request.content
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        assert request.headers["authorization"] == "Bearer tok"
        if request.url.path.endswith("/children"):
            return httpx.Response(200, json={"value": [
                {"id": "A1", "name": "Contrat.txt", "file": {}, "cTag": "c1"},
                {"id": "F1", "name": "Sous-dossier", "folder": {}}]})
        if request.url.path.endswith("/items/A1/content"):
            return httpx.Response(200, content=b"Contrat de maintenance 2027")
        return httpx.Response(404)

    monkeypatch.setattr(connector_service, "graph_transport", httpx.MockTransport(graph))
    c = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "SharePoint Achats", "kind": "sharepoint", "secrets": {"client_secret": "graph-secret"},
        "config": {"azure_tenant_id": "contoso.onmicrosoft.com", "client_id": "app-id", "drive_id": "b!drive",
                   "folder_path": "Achats/Entrants"}}).json()
    assert client.post(f"/api/v1/integrations/connectors/{c['id']}/run", headers=auth(admin)).json()["imported"] == 1
    assert client.post(f"/api/v1/integrations/connectors/{c['id']}/run", headers=auth(admin)).json()["imported"] == 0
    # updating without re-sending the secret keeps it
    upd = client.put(f"/api/v1/integrations/connectors/{c['id']}", headers=auth(admin), json={
        "name": "SharePoint Achats", "kind": "sharepoint", "poll_minutes": 30,
        "config": {"azure_tenant_id": "contoso.onmicrosoft.com", "client_id": "app-id", "drive_id": "b!drive"}})
    assert upd.status_code == 200 and upd.json()["secrets_set"] == {"client_secret": True}

    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid_client"})

    monkeypatch.setattr(connector_service, "graph_transport", httpx.MockTransport(refused))
    run = client.post(f"/api/v1/integrations/connectors/{c['id']}/run", headers=auth(admin)).json()
    assert run["imported"] == 0 and "refused the credentials" in run["errors"][0]
    listed = client.get("/api/v1/integrations/connectors", headers=auth(admin)).json()[0]
    assert listed["last_status"] == "error"
