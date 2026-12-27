"""Documents that belong to a service keep working in token-based and background flows (shares, signature)."""
from __future__ import annotations

from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

from app.security.crypto import decode_access_token
from tests.conftest import auth
from tests.test_documents import text_pdf


@pytest.fixture(autouse=True)
def _external_sharing_on(client: TestClient, two_tenants: dict) -> None:
    """External sharing is off until each organisation's administrator turns it on."""
    for t in ("token_a", "token_b"):
        assert client.put("/api/v1/shares/settings", headers=auth(two_tenants[t]), json={"external_enabled": True}).status_code == 200

def test_service_document_in_public_share_and_signature(client: TestClient, two_tenants: dict) -> None:
    token = two_tenants["token_a"]
    me = decode_access_token(token).user_id
    sid = client.post("/api/v1/services", headers=auth(token), json={"code": "JURIDIQUE", "name": "Juridique"}).json()["id"]
    client.put(f"/api/v1/services/{sid}/members", headers=auth(token), json={"user_ids": [str(me)]})
    mine = client.get("/api/v1/services/mine", headers=auth(token)).json()
    assert [s["code"] for s in mine] == ["JURIDIQUE"]
    scoped = {**auth(token), "X-Service-ID": sid}

    doc = client.post("/api/v1/documents", headers=scoped, data={"tags": "confidentiel"},
                      files={"file": ("contrat.pdf", text_pdf(["Contrat juridique"]), "application/pdf")}).json()
    client.post("/api/v1/documents", headers=auth(token), data={"tags": "confidentiel"},
                files={"file": ("note.pdf", text_pdf(["Note globale"]), "application/pdf")})
    assert doc["service_id"] == sid
    # Invisible without the service context, visible with it.
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=auth(token)).status_code == 404
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=scoped).status_code == 200

    # Public share link of a service document.
    share = client.post("/api/v1/shares", headers=scoped, json={"recipient_email": "avocat@cabinet.example.com",
                                                                 "document_ids": [doc["id"]]})
    assert share.status_code == 201, share.text
    tok = urlparse(share.json()["link"]).path.rsplit("/", 1)[1]
    portal = client.get(f"/api/v1/public/shares/{tok}")
    assert portal.status_code == 200, portal.text
    listed = client.get(f"/api/v1/public/shares/{tok}/documents").json()["items"]
    assert [d["id"] for d in listed] == [doc["id"]]
    assert client.get(f"/api/v1/public/shares/{tok}/documents/{doc['id']}/file").status_code == 200

    # A live filter share created outside the service never exposes that service's documents.
    def live(headers: dict) -> list[str]:
        r = client.post("/api/v1/shares", headers=headers, json={"recipient_email": "x@ext.example.com",
                                                                  "filter": {"tag": "confidentiel"}})
        assert r.status_code == 201, r.text
        t = urlparse(r.json()["link"]).path.rsplit("/", 1)[1]
        return [d["title"] for d in client.get(f"/api/v1/public/shares/{t}/documents").json()["items"]]

    titles_global = live(auth(token))
    assert "contrat" not in titles_global and titles_global  # the global note only
    assert "contrat" in live(scoped)  # created inside the service: its documents + global ones

    # Signature of a service document: completion adds the signed version to the right document.
    req = client.post(f"/api/v1/documents/{doc['id']}/signatures", headers=scoped,
                      json={"signers": [{"email": "avocat@cabinet.example.com", "full_name": "Me Avocat"}]})
    assert req.status_code == 201, req.text
    raw = urlparse(req.json()["links"][0]["link"]).path.rsplit("/", 1)[1]
    assert client.get(f"/api/v1/public/signatures/{raw}/file").status_code == 200
    signed = client.post(f"/api/v1/public/signatures/{raw}/sign", json={"typed_name": "Me Avocat", "consent": True})
    assert signed.status_code == 200, signed.text
    assert signed.json()["status"] == "completed"
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=scoped).json()["current_version"] == 2


def test_trash_purge_handles_service_documents(client: TestClient, two_tenants: dict) -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select, update

    from app.database.session import session_scope
    from app.models import Document
    from app.services.document_service import purge_expired_trash

    token = two_tenants["token_a"]
    me = decode_access_token(token).user_id
    sid = client.post("/api/v1/services", headers=auth(token), json={"code": "ARCHIVES", "name": "Archives"}).json()["id"]
    client.put(f"/api/v1/services/{sid}/members", headers=auth(token), json={"user_ids": [str(me)]})
    scoped = {**auth(token), "X-Service-ID": sid}
    doc = client.post("/api/v1/documents", headers=scoped, files={"file": ("vieux.txt", b"ancien contenu", "text/plain")}).json()
    assert client.delete(f"/api/v1/documents/{doc['id']}", headers=scoped).status_code in (200, 204)
    with session_scope(bypass_rls=True) as db:
        db.execute(update(Document).where(Document.id == doc["id"]).values(deleted_at=datetime.now(UTC) - timedelta(days=40)))
    assert purge_expired_trash()["documents"] >= 1
    with session_scope(bypass_rls=True) as db:
        assert db.scalar(select(Document.id).where(Document.id == doc["id"])) is None
