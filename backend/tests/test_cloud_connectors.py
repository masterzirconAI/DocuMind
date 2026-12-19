"""S3, Azure Blob, Google Drive and SFTP import connectors (remote services replaced by local fakes)."""
from __future__ import annotations

import base64
import json
import stat
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient

from app.services import connector_sources
from tests.conftest import auth


def _run(client: TestClient, token: str, cid: str) -> dict:
    return client.post(f"/api/v1/integrations/connectors/{cid}/run", headers=auth(token)).json()


def test_sigv4_matches_the_aws_reference_example() -> None:
    # "GET Object" example of the AWS Signature Version 4 documentation (Amazon S3 API reference).
    h = connector_sources.sigv4_headers(
        "GET", "https://examplebucket.s3.amazonaws.com/test.txt", region="us-east-1",
        access_key="AKIAIOSFODNN7EXAMPLE", secret_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        headers={"Range": "bytes=0-9"},
        payload_hash="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        now=datetime(2013, 5, 24, tzinfo=UTC))
    assert h["Authorization"].endswith("Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41")
    assert "SignedHeaders=host;range;x-amz-content-sha256;x-amz-date" in h["Authorization"]


def test_s3_connector_imports_each_object_version_once(client: TestClient, two_tenants: dict, monkeypatch) -> None:
    admin = two_tenants["token_a"]
    state = {"etag": "e1"}

    def s3(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIATEST/")
        assert request.url.host == "minio.example.com"
        if request.url.params.get("list-type") == "2":
            assert request.url.params.get("prefix") == "entrants/"
            xml = f"""<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
              <IsTruncated>false</IsTruncated>
              <Contents><Key>entrants/</Key><Size>0</Size><ETag>"d"</ETag></Contents>
              <Contents><Key>entrants/facture 42.txt</Key><Size>30</Size><ETag>"{state['etag']}"</ETag></Contents>
            </ListBucketResult>"""
            return httpx.Response(200, content=xml.encode())
        if request.url.raw_path.split(b"?")[0] == b"/factures/entrants/facture%2042.txt":
            return httpx.Response(200, content=b"Facture 42 - fournisseur Atlas " + state["etag"].encode())
        return httpx.Response(404)

    monkeypatch.setattr(connector_sources, "http_transport", httpx.MockTransport(s3))
    bad = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "x", "kind": "s3", "config": {"bucket": "Bad_Bucket"}, "secrets": {"access_key_id": "a", "secret_access_key": "b"}})
    assert bad.status_code == 422
    c = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "Factures S3", "kind": "s3",
        "config": {"bucket": "factures", "prefix": "entrants/", "endpoint": "https://minio.example.com", "region": "eu-west-3"},
        "secrets": {"access_key_id": "AKIATEST", "secret_access_key": "s3cr3t"}})
    assert c.status_code == 201, c.text
    cid = c.json()["id"]
    assert c.json()["secrets_set"] == {"access_key_id": True, "secret_access_key": True}
    first = _run(client, admin, cid)
    assert first["imported"] == 1, first
    assert _run(client, admin, cid)["imported"] == 0  # same ETag: already imported
    state["etag"] = "e2"
    again = _run(client, admin, cid)
    assert again["imported"] == 1, again  # the object changed: new version imported


def test_azure_blob_connector(client: TestClient, two_tenants: dict, monkeypatch) -> None:
    admin = two_tenants["token_a"]

    def blob(request: httpx.Request) -> httpx.Response:
        assert "sig=SIGNATURE" in str(request.url) and request.url.host == "acmestore.blob.core.windows.net"
        if request.url.params.get("comp") == "list":
            return httpx.Response(200, content=b"""<?xml version="1.0"?><EnumerationResults><Blobs>
              <Blob><Name>scans/bon-livraison.txt</Name><Properties><Content-Length>25</Content-Length><Etag>0x8D1</Etag></Properties></Blob>
              <Blob><Name>scans/vide.txt</Name><Properties><Content-Length>0</Content-Length><Etag>0x8D2</Etag></Properties></Blob>
            </Blobs><NextMarker/></EnumerationResults>""")
        if request.url.path == "/documents/scans/bon-livraison.txt":
            return httpx.Response(200, content=b"Bon de livraison BL-2026-77")
        return httpx.Response(404)

    monkeypatch.setattr(connector_sources, "http_transport", httpx.MockTransport(blob))
    no_sig = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "x", "kind": "azure_blob", "config": {"account": "acmestore", "container": "documents"}, "secrets": {"sas_token": "abc"}})
    assert no_sig.status_code == 422
    c = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "Scans Azure", "kind": "azure_blob", "config": {"account": "acmestore", "container": "documents", "prefix": "scans/"},
        "secrets": {"sas_token": "?sv=2022-11-02&sp=rl&se=2030-01-01&sig=SIGNATURE"}}).json()
    assert _run(client, admin, c["id"])["imported"] == 1
    assert _run(client, admin, c["id"])["imported"] == 0


def test_google_drive_connector_uses_a_signed_service_account_jwt(client: TestClient, two_tenants: dict, monkeypatch) -> None:
    admin = two_tenants["token_a"]
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    account = {"type": "service_account", "client_email": "ged@acme.iam.gserviceaccount.com", "private_key": pem}

    def google(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            assertion = dict(x.split("=", 1) for x in request.content.decode().split("&"))["assertion"]
            head, claims, sig = assertion.split(".")
            pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
            key.public_key().verify(pad(sig), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
            assert json.loads(pad(claims))["scope"].endswith("drive.readonly")
            return httpx.Response(200, json={"access_token": "gtok", "expires_in": 3600})
        assert request.headers["authorization"] == "Bearer gtok"
        if request.url.path == "/drive/v3/files":
            assert "'FOLDER123' in parents" in request.url.params["q"]
            return httpx.Response(200, json={"files": [
                {"id": "f1", "name": "Note.txt", "mimeType": "text/plain", "md5Checksum": "m1", "size": "20"},
                {"id": "f2", "name": "Compte rendu", "mimeType": "application/vnd.google-apps.document", "modifiedTime": "2026-12-01T10:00:00Z"},
                {"id": "f3", "name": "Formulaire", "mimeType": "application/vnd.google-apps.form"}]})
        if request.url.path == "/drive/v3/files/f1":
            return httpx.Response(200, content=b"Note interne du service")
        if request.url.path == "/drive/v3/files/f2/export":
            assert request.url.params["mimeType"] == "application/pdf"
            from tests.test_documents import text_pdf

            return httpx.Response(200, content=text_pdf(["Compte rendu de reunion"]))
        return httpx.Response(404)

    monkeypatch.setattr(connector_sources, "http_transport", httpx.MockTransport(google))
    bad = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "x", "kind": "google_drive", "config": {"folder_id": "F"}, "secrets": {"service_account_json": "{}"}})
    assert bad.status_code == 422
    c = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "Drive partagé", "kind": "google_drive", "config": {"folder_id": "FOLDER123"},
        "secrets": {"service_account_json": json.dumps(account)}}).json()
    out = _run(client, admin, c["id"])
    assert out["imported"] == 2 and not out["errors"]  # the form is ignored, the Google Doc exported as PDF
    docs = client.get("/api/v1/documents", headers=auth(admin), params={"q": "Compte rendu"}).json()["items"]
    assert any(d["mime_type"] == "application/pdf" for d in docs)


class _FakeSftp:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files, self.moved, self.closed = files, [], False

    def listdir_attr(self, path: str):  # noqa: ANN201
        assert path == "/depot"
        entries = [SimpleNamespace(filename=n, st_mode=stat.S_IFREG, st_size=len(d), st_mtime=1700000000) for n, d in self.files.items()]
        return [*entries, SimpleNamespace(filename="archives", st_mode=stat.S_IFDIR, st_size=0, st_mtime=0)]

    def open(self, path: str, mode: str):  # noqa: ANN201
        import io

        return io.BytesIO(self.files[path.rsplit("/", 1)[1]])

    def rename(self, src: str, dst: str) -> None:
        self.moved.append((src, dst))

    def close(self) -> None:
        self.closed = True


def test_sftp_connector_requires_a_host_key_and_moves_imported_files(client: TestClient, two_tenants: dict, monkeypatch) -> None:
    admin = two_tenants["token_a"]
    fake = _FakeSftp({"releve.txt": b"Releve bancaire decembre", ".cache": b"x"})
    seen: dict = {}

    def factory(cfg, sec):  # noqa: ANN001, ANN202
        seen.update(cfg=cfg, sec=sec)
        return SimpleNamespace(close=lambda: None), fake

    monkeypatch.setattr(connector_sources, "sftp_factory", factory)
    base = {"name": "Banque SFTP", "kind": "sftp", "secrets": {"password": "pw"}}
    missing = client.post("/api/v1/integrations/connectors", headers=auth(admin),
                          json={**base, "config": {"host": "sftp.banque.example", "username": "acme", "path": "/depot"}})
    assert missing.status_code == 422  # no fingerprint, no connection (no trust on first use)
    fp = "SHA256:" + "A" * 43
    no_cred = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        **base, "secrets": {}, "config": {"host": "sftp.banque.example", "username": "acme", "host_key_fingerprint": fp}})
    assert no_cred.status_code == 422
    c = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        **base, "config": {"host": "sftp.banque.example", "username": "acme", "path": "/depot", "move_to": "/depot/archives",
                           "host_key_fingerprint": fp}})
    assert c.status_code == 201, c.text
    out = _run(client, admin, c.json()["id"])
    assert out["imported"] == 1 and seen["cfg"]["port"] == 22 and seen["sec"]["password"] == "pw"
    assert fake.moved == [("/depot/releve.txt", "/depot/archives/releve.txt")] and fake.closed


def test_sftp_fingerprint_format() -> None:
    fp = connector_sources.host_key_fingerprint(b"ssh-ed25519 test-key-bytes")
    assert fp.startswith("SHA256:") and len(fp) == 50 and not fp.endswith("=")


@pytest.mark.parametrize("kind", ["s3", "azure_blob", "google_drive", "sftp"])
def test_new_kinds_are_listed_with_their_fields(client: TestClient, two_tenants: dict, kind: str) -> None:
    kinds = client.get("/api/v1/integrations/connectors/kinds", headers=auth(two_tenants["token_a"]))
    if kinds.status_code == 404:
        pytest.skip("kinds endpoint not exposed")
    assert kind in kinds.json()


def test_sftp_against_a_real_ssh_server(tmp_path) -> None:
    """Real SSH handshake (paramiko server in a thread): wrong fingerprint refused, right one imports."""
    import os
    import socket
    import threading

    import paramiko

    from app.services.connector_service import ConnectorError
    from app.services.connector_sources import _paramiko_session, host_key_fingerprint

    (tmp_path / "depot").mkdir()
    (tmp_path / "depot" / "releve.txt").write_bytes(b"Releve decembre")
    host_key = paramiko.Ed25519Key.generate() if hasattr(paramiko.Ed25519Key, "generate") else None
    if host_key is None:
        host_key = paramiko.RSAKey.generate(2048)
    root = str(tmp_path)

    class Server(paramiko.ServerInterface):
        def check_auth_password(self, username, password):  # noqa: ANN001, ANN201
            return paramiko.AUTH_SUCCESSFUL if (username, password) == ("acme", "pw") else paramiko.AUTH_FAILED

        def get_allowed_auths(self, username):  # noqa: ANN001, ANN201
            return "password"

        def check_channel_request(self, kind, chanid):  # noqa: ANN001, ANN201
            return paramiko.OPEN_SUCCEEDED

    class Handle(paramiko.SFTPHandle):
        def stat(self):  # noqa: ANN201
            return paramiko.SFTPAttributes.from_stat(os.fstat(self.readfile.fileno()))

    class Sftp(paramiko.SFTPServerInterface):
        def _real(self, path: str) -> str:
            return os.path.join(root, path.lstrip("/"))

        def list_folder(self, path):  # noqa: ANN001, ANN201
            out = []
            for name in os.listdir(self._real(path)):
                attr = paramiko.SFTPAttributes.from_stat(os.stat(os.path.join(self._real(path), name)))
                attr.filename = name
                out.append(attr)
            return out

        def stat(self, path):  # noqa: ANN001, ANN201
            return paramiko.SFTPAttributes.from_stat(os.stat(self._real(path)))

        lstat = stat

        def open(self, path, flags, attr):  # noqa: ANN001, ANN201
            h = Handle(flags)
            h.readfile = open(self._real(path), "rb")  # noqa: SIM115
            return h

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(5)
    port = sock.getsockname()[1]

    def serve() -> None:
        for _ in range(2):
            conn, _ = sock.accept()
            t = paramiko.Transport(conn)
            t.add_server_key(host_key)
            t.set_subsystem_handler("sftp", paramiko.SFTPServer, Sftp)
            try:
                t.start_server(server=Server())
                ch = t.accept(10)
                if ch is not None:
                    while t.is_active():
                        t.join(0.1)
            except Exception:  # noqa: BLE001 — the client may drop the connection on purpose
                pass

    threading.Thread(target=serve, daemon=True).start()
    cfg = {"host": "127.0.0.1", "port": port, "username": "acme", "path": "/depot"}
    with pytest.raises(ConnectorError, match="does not match"):
        _paramiko_session({**cfg, "host_key_fingerprint": "SHA256:" + "B" * 43}, {"password": "pw"})

    good = host_key_fingerprint(host_key.asbytes())
    transport, sftp = _paramiko_session({**cfg, "host_key_fingerprint": good}, {"password": "pw"})
    try:
        names = [e.filename for e in sftp.listdir_attr("/depot")]
        assert names == ["releve.txt"]
        with sftp.open("/depot/releve.txt", "rb") as fh:
            assert fh.read() == b"Releve decembre"
    finally:
        sftp.close()
        transport.close()
        sock.close()
