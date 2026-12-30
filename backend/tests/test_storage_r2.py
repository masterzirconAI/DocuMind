"""Infrastructure & storage: Cloudflare R2 (S3 API mocked with moto), multi-tenant versioned layout, admin module."""

from __future__ import annotations

import hashlib
import io
import os

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.stub import Stubber
from fastapi.testclient import TestClient

from app.security.crypto import decode_access_token
from tests.conftest import PASSWORD, auth, login
from tests.test_documents import text_pdf

ENDPOINT = "https://testaccount.r2.cloudflarestorage.com"
BUCKET = "documind-ai-storage"


@pytest.fixture
def r2():
    os.environ["MOTO_S3_CUSTOM_ENDPOINTS"] = ENDPOINT
    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    from moto import mock_aws

    from app.services import infrastructure_service
    from app.storage import providers

    with mock_aws():
        s3 = boto3.client("s3", endpoint_url=ENDPOINT, region_name="us-east-1",
                          aws_access_key_id="testing", aws_secret_access_key="testing")
        s3.create_bucket(Bucket=BUCKET)
        infrastructure_service.invalidate()
        providers._r2_cache.clear()
        yield s3
    infrastructure_service.invalidate()
    providers._r2_cache.clear()


def provider(**kw):
    from app.storage.r2 import CloudflareR2StorageProvider

    return CloudflareR2StorageProvider(endpoint_url=ENDPOINT, bucket=kw.get("bucket", BUCKET), region="auto",
                                       access_key_id="AKIDTEST1234", secret_access_key="secret-test")


# ------------------------------------------------------------------ provider
def test_provider_operations_and_connection_statuses(r2) -> None:
    p = provider()
    res = p.test_connection(write_test=True)
    assert res["status"] == "CONNECTED" and res["write_ok"] and isinstance(res["latency_ms"], int)
    # the write test leaves nothing behind
    assert "Contents" not in r2.list_objects_v2(Bucket=BUCKET)

    data = b"%PDF-1.4 facture"
    key = "tenants/t/services/_global/documents/d/versions/v000001.pdf"
    p.upload_document(key, io.BytesIO(data), content_type="application/pdf", sha256=hashlib.sha256(data).hexdigest())
    assert p.document_exists(key) and p.get_document_metadata(key)["sha256"] == hashlib.sha256(data).hexdigest()
    assert p.download_document(key).read() == data
    url = p.generate_presigned_download_url(key, file_name="facture.pdf", expires_in=300)
    assert url.startswith(ENDPOINT) and "X-Amz-Signature" in url and "X-Amz-Expires=300" in url
    assert p.generate_presigned_upload_url(key, content_type="application/pdf")
    assert [o["key"] for o in p.list_document_versions("tenants/t/")] == [key]
    with pytest.raises(Exception, match="Checksum"):
        p.upload_document(key + "x", io.BytesIO(data), content_type="application/pdf", sha256="0" * 64)
    p.delete_document(key)
    assert not p.document_exists(key)

    assert provider(bucket="missing-bucket").test_connection()["status"] == "BUCKET_NOT_FOUND"

    for code, expected in (("InvalidAccessKeyId", "INVALID_CREDENTIALS"), ("SignatureDoesNotMatch", "INVALID_CREDENTIALS"),
                           ("AccessDenied", "ACCESS_DENIED")):
        stubbed = provider()
        with Stubber(stubbed.client) as stub:
            stub.add_client_error("head_bucket", service_error_code=code, http_status_code=403)
            assert stubbed.test_connection()["status"] == expected
    from app.storage.r2 import classify

    assert classify(EndpointConnectionError(endpoint_url=ENDPOINT))[0] == "ENDPOINT_UNREACHABLE"
    assert classify(ClientError({"Error": {"Code": "Weird"}}, "HeadBucket"))[0] == "CONFIGURATION_ERROR"


def test_versioned_key_layout() -> None:
    from app.storage.base import versioned_object_key

    assert versioned_object_key("T", "S", "D", 3, "PDF") == "tenants/T/services/S/documents/D/versions/v000003.pdf"
    assert versioned_object_key("T", None, "D", 1, "") == "tenants/T/services/_global/documents/D/versions/v000001"


# ------------------------------------------------------------------ admin module
def configure(client: TestClient, root: dict, *, enable: bool = True) -> dict:
    cfg = client.get("/api/v1/platform/infrastructure/storage/config", headers=root).json()
    assert cfg["bucket"] == BUCKET and cfg["region"] == "auto" and cfg["enabled"] is False and not cfg["configured"]
    r = client.put("/api/v1/platform/infrastructure/storage/config", headers=root, json={
        "account_id": "testaccount", "bucket": BUCKET, "region": "auto",
        "access_key_id": "AKIDTEST1234", "secret_access_key": "super-secret-value"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["endpoint_url"] == ENDPOINT and out["access_key_id_hint"] == "…1234" and out["secret_access_key_set"]
    assert "super-secret-value" not in r.text and "AKIDTEST1234" not in r.text
    assert client.post("/api/v1/platform/infrastructure/storage/enable", headers=root).json()["error"]["code"] == "test_required"
    t = client.post("/api/v1/platform/infrastructure/storage/test-connection", headers=root, json={"write_test": True}).json()
    assert t["status"] == "CONNECTED" and t["config"]["ready_to_enable"]
    if enable:
        assert client.post("/api/v1/platform/infrastructure/storage/enable", headers=root).json()["enabled"]
    return out


def test_admin_module_is_platform_only_and_never_leaks_secrets(client: TestClient, root_token: str, two_tenants: dict, r2) -> None:
    root = auth(root_token)
    assert client.get("/api/v1/platform/infrastructure/storage/config", headers=auth(two_tenants["token_a"])).status_code == 403
    assert client.post("/api/v1/platform/infrastructure/database-health/test", headers=auth(two_tenants["token_a"])).status_code == 403
    configure(client, root)
    assert "super-secret" not in client.get("/api/v1/platform/infrastructure/storage/config", headers=root).text

    # Changing the bucket disables R2 for new documents until a new successful test.
    r = client.put("/api/v1/platform/infrastructure/storage/config", headers=root,
                   json={"account_id": "testaccount", "bucket": "other-bucket", "region": "auto"})
    assert r.json()["enabled"] is False and r.json()["access_key_id_hint"] == "…1234"  # credentials kept
    t = client.post("/api/v1/platform/infrastructure/storage/test-connection", headers=root, json={"write_test": True}).json()
    assert t["status"] == "BUCKET_NOT_FOUND" and not t["config"]["ready_to_enable"]
    assert client.post("/api/v1/platform/infrastructure/storage/enable", headers=root).status_code == 422

    # Database health: real check, credentials never in the answer.
    h = client.post("/api/v1/platform/infrastructure/database-health/test", headers=root).json()
    assert h["status"] == "CONNECTED" and h["version"].startswith("PostgreSQL") and h["latency_ms"] >= 0
    assert "password" not in str(h).lower()
    assert client.get("/api/v1/platform/infrastructure/database-health", headers=root).json()["last"]["status"] == "CONNECTED"


def test_database_health_failures_are_classified() -> None:
    from app.services.infrastructure_service import database_health

    down = database_health(url="postgresql://u:secretpw@127.0.0.1:1/x", timeout=2)
    assert down["status"] == "DISCONNECTED" and down["error_code"] == "UNAVAILABLE" and "secretpw" not in str(down)


# ------------------------------------------------------------------ multi-tenant versioned storage
def _service(client: TestClient, token: str, code: str, members: list[str]) -> str:
    sid = client.post("/api/v1/services", headers=auth(token), json={"code": code, "name": code}).json()["id"]
    client.put(f"/api/v1/services/{sid}/members", headers=auth(token), json={"user_ids": members})
    return sid


def test_multi_tenant_versioned_r2_storage(client: TestClient, root_token: str, two_tenants: dict, r2) -> None:
    configure(client, auth(root_token))
    ta, tb = two_tenants["token_a"], two_tenants["token_b"]
    me_a, me_b = str(decode_access_token(ta).user_id), str(decode_access_token(tb).user_id)
    a1, a2 = _service(client, ta, "A1", [me_a]), _service(client, ta, "A2", [me_a])
    b1 = _service(client, tb, "B1", [me_b])
    h_a1, h_a2, h_b1 = ({**auth(ta), "X-Service-ID": a1}, {**auth(ta), "X-Service-ID": a2},
                        {**auth(tb), "X-Service-ID": b1})

    def upload(h: dict, name: str, text: str) -> dict:
        r = client.post("/api/v1/documents", headers=h, files={"file": (name, text_pdf([text]), "application/pdf")})
        assert r.status_code == 201, r.text
        return r.json()

    doc = upload(h_a1, "contrat.pdf", "Contrat A1 v1")
    other = upload(h_a2, "note.pdf", "Note A2")
    doc_b = upload(h_b1, "facture.pdf", "Facture B1")
    tid_a, tid_b = two_tenants["a"]["id"], two_tenants["b"]["id"]
    for i, text in enumerate(["Contrat A1 v2", "Contrat A1 v3"], start=2):
        r = client.post(f"/api/v1/documents/{doc['id']}/versions", headers=h_a1,
                        files={"file": ("contrat.pdf", text_pdf([text]), "application/pdf")})
        assert r.status_code == 201 and r.json()["current_version"] == i, r.text

    keys = sorted(o["Key"] for o in r2.list_objects_v2(Bucket=BUCKET)["Contents"])
    prefix = f"tenants/{tid_a}/services/{a1}/documents/{doc['id']}/versions/"
    assert [k for k in keys if k.startswith(prefix)] == [prefix + f"v00000{n}.pdf" for n in (1, 2, 3)]
    assert f"tenants/{tid_a}/services/{a2}/documents/{other['id']}/versions/v000001.pdf" in keys
    assert f"tenants/{tid_b}/services/{b1}/documents/{doc_b['id']}/versions/v000001.pdf" in keys

    versions = client.get(f"/api/v1/documents/{doc['id']}/versions", headers=h_a1).json()
    assert [v["version_number"] for v in versions] == [3, 2, 1] and {v["status"] for v in versions} == {"available"}
    v1 = next(v for v in versions if v["version_number"] == 1)
    stored = r2.get_object(Bucket=BUCKET, Key=prefix + "v000001.pdf")["Body"].read()
    assert hashlib.sha256(stored).hexdigest() == v1["sha256"]  # checksum verified end to end

    # Presigned, short-lived download link; streaming download still works.
    link = client.get(f"/api/v1/documents/{doc['id']}/versions/1/download-url", headers=h_a1).json()
    assert link["mode"] == "presigned" and link["expires_in"] == 300 and "X-Amz-Signature" in link["url"]
    assert client.get(f"/api/v1/documents/{doc['id']}/download?version=1", headers=h_a1).content == stored

    # Restoring v1 creates v4 (same content), history untouched.
    r = client.post(f"/api/v1/documents/{doc['id']}/versions/1/restore", headers=h_a1)
    assert r.status_code == 201 and r.json()["current_version"] == 4, r.text
    v4 = client.get(f"/api/v1/documents/{doc['id']}/versions", headers=h_a1).json()[0]
    assert v4["version_number"] == 4 and v4["sha256"] == v1["sha256"]
    assert len([k for o in r2.list_objects_v2(Bucket=BUCKET)["Contents"] if (k := o["Key"]).startswith(prefix)]) == 4

    # Isolation: other tenant, other service, or a swapped GUID never reach the document.
    for h in (auth(tb), h_b1, h_a2, auth(ta)):
        assert client.get(f"/api/v1/documents/{doc['id']}/versions/1/download-url", headers=h).status_code in (403, 404)
        assert client.get(f"/api/v1/documents/{doc['id']}/versions", headers=h).status_code in (403, 404)
    assert client.get(f"/api/v1/documents/{doc_b['id']}/download", headers=h_a1).status_code == 404
    assert client.post(f"/api/v1/documents/{doc_b['id']}/versions/1/restore", headers=h_a1).status_code == 404
    # A colleague outside A1 cannot use A1's context either.
    r = client.post("/api/v1/users", headers=auth(ta), json={"email": "zoe@acme.example.com", "full_name": "Zoé",
                                                             "password": PASSWORD, "role_codes": ["standard_user"]})
    zoe = auth(login(client, "zoe@acme.example.com")["access_token"])
    assert client.get(f"/api/v1/documents/{doc['id']}", headers={**zoe, "X-Service-ID": a1}).status_code == 403

    # Reconciliation: an orphan object is reported, never deleted.
    r2.put_object(Bucket=BUCKET, Key=f"tenants/{tid_a}/services/{a1}/documents/ghost/versions/v000001.pdf", Body=b"x")
    rec = client.post("/api/v1/platform/infrastructure/storage/reconcile", headers=auth(root_token)).json()
    assert rec["status"] == "INCONSISTENT" and rec["orphans"] == 1 and rec["missing"] == 0
    assert any("ghost" in k for k in rec["orphan_samples"])
    assert any("ghost" in o["Key"] for o in r2.list_objects_v2(Bucket=BUCKET)["Contents"])

    ops = client.get("/api/v1/platform/infrastructure/storage/operations", headers=auth(root_token)).json()
    assert len([o for o in ops if o["status"] == "available"]) == 6  # 3 docs + v2 + v3 + restored v4


def test_failed_upload_creates_no_version(client: TestClient, root_token: str, two_tenants: dict, r2, monkeypatch) -> None:
    configure(client, auth(root_token))
    ta = two_tenants["token_a"]
    doc = client.post("/api/v1/documents", headers=auth(ta),
                      files={"file": ("a.pdf", text_pdf(["Version 1"]), "application/pdf")}).json()
    from app.storage.r2 import CloudflareR2StorageProvider

    def boom(self, *a, **k):  # noqa: ANN001
        raise ConnectionError("network down")

    monkeypatch.setattr(CloudflareR2StorageProvider, "upload_document", boom)
    r = client.post(f"/api/v1/documents/{doc['id']}/versions", headers=auth(ta),
                    files={"file": ("a.pdf", text_pdf(["Version 2"]), "application/pdf")})
    assert r.status_code == 502 and r.json()["error"]["code"] == "storage_unavailable"
    assert client.get(f"/api/v1/documents/{doc['id']}", headers=auth(ta)).json()["current_version"] == 1
    assert [v["version_number"] for v in client.get(f"/api/v1/documents/{doc['id']}/versions", headers=auth(ta)).json()] == [1]
    failed = client.get("/api/v1/platform/infrastructure/storage/operations?status=failed", headers=auth(root_token)).json()
    assert failed and failed[0]["version"] == 2 and "network down" in failed[0]["error"]

    # Disabling R2 sends new documents back to the default storage; R2 documents remain readable.
    monkeypatch.undo()
    assert client.post("/api/v1/platform/infrastructure/storage/disable", headers=auth(root_token)).json()["enabled"] is False
    new = client.post("/api/v1/documents", headers=auth(ta),
                      files={"file": ("b.pdf", text_pdf(["Local"]), "application/pdf")}).json()
    assert client.get(f"/api/v1/documents/{new['id']}/versions/1/download-url", headers=auth(ta)).json()["mode"] == "proxy"
    assert client.get(f"/api/v1/documents/{doc['id']}/download", headers=auth(ta)).status_code == 200


def test_pilot_browses_the_bucket(client: TestClient, root_token: str, two_tenants: dict, r2) -> None:
    root = auth(root_token)
    assert client.get("/api/v1/platform/infrastructure/storage/browse", headers=root).status_code == 422  # not configured yet
    configure(client, root)
    h = auth(two_tenants["token_a"])
    doc = client.post("/api/v1/documents", headers=h, files={"file": ("bail.pdf", text_pdf(["Bail"]), "application/pdf")}).json()
    top = client.get("/api/v1/platform/infrastructure/storage/browse", headers=root).json()
    assert top["bucket"] == BUCKET and [f["prefix"] for f in top["folders"]] == ["tenants/"]
    tenants = client.get("/api/v1/platform/infrastructure/storage/browse", headers=root, params={"prefix": "tenants/"}).json()
    org = next(f for f in tenants["folders"] if f["name"] == two_tenants["a"]["id"])
    assert org["label"].startswith("Organisation · ")
    # walk down to the stored file: the object is linked to its document
    prefix, obj = org["prefix"], None
    for _ in range(8):
        level = client.get("/api/v1/platform/infrastructure/storage/browse", headers=root, params={"prefix": prefix}).json()
        if level["objects"]:
            obj = level["objects"][0]
            break
        prefix = level["folders"][0]["prefix"]
    assert obj is not None and obj["document"]["id"] == doc["id"] and obj["size"] > 0
    link = client.get("/api/v1/platform/infrastructure/storage/object", headers=root, params={"key": obj["key"]}).json()
    assert link["url"].startswith(ENDPOINT) and "X-Amz-Signature" in link["url"] and link["expires_in"] == 120
    assert client.get("/api/v1/platform/infrastructure/storage/object", headers=root, params={"key": "nope/none"}).status_code == 422
    assert client.get("/api/v1/platform/infrastructure/storage/browse", headers=h).status_code == 403  # Pilot only


# ------------------------------------------------------------------ Amazon S3 / Azure as the platform storage
def test_pilot_switches_platform_storage_to_amazon_s3_and_back(client: TestClient, root_token: str, two_tenants: dict, r2) -> None:
    from app.services import platform_storage_service

    platform_storage_service.invalidate()
    r2.create_bucket(Bucket="filewit-s3")  # moto serves AWS S3 too (default endpoint)
    root = auth(root_token)
    base = "/api/v1/platform/infrastructure/storage/providers"
    ov = client.get(base, headers=root).json()
    assert [p["code"] for p in ov["providers"]] == ["s3", "azure_blob", "azure_files"] and ov["active"] is None
    configure(client, root)  # R2 receives new documents first
    h = auth(two_tenants["token_a"])
    on_r2 = client.post("/api/v1/documents", headers=h, files={"file": ("a.pdf", text_pdf(["Sur R2"]), "application/pdf")}).json()

    bad = client.put(f"{base}/azure_blob", headers=root, json={"settings": {"account_name": "Bad_Name!", "container": "docs"},
                                                                "secrets": {"account_key": "x"}})
    assert bad.status_code == 422
    r = client.put(f"{base}/s3", headers=root, json={"settings": {"region": "us-east-1", "bucket": "filewit-s3"},
                                                     "secrets": {"access_key_id": "AKIAS3TEST9876", "secret_access_key": "s3-very-secret"}})
    assert r.status_code == 200, r.text
    assert "s3-very-secret" not in r.text and "AKIAS3TEST9876" not in r.text and r.json()["secret_hint"] == "…9876"
    assert client.post(f"{base}/s3/enable", headers=root).json()["error"]["code"] == "test_required"
    t = client.post(f"{base}/s3/test", headers=root, json={"write_test": True}).json()
    assert t["status"] == "CONNECTED" and t["provider"]["ready_to_enable"], t
    ov = client.post(f"{base}/s3/enable", headers=root).json()
    assert ov["active"] == "s3" and not ov["r2"]["enabled"]

    on_s3 = client.post("/api/v1/documents", headers=h, files={"file": ("b.pdf", text_pdf(["Sur S3"]), "application/pdf")}).json()
    from app.database.session import session_scope
    from app.models import Document

    with session_scope(bypass_rls=True) as db:
        assert db.get(Document, on_s3["id"]).storage_provider == "ps:s3"
        assert db.get(Document, on_r2["id"]).storage_provider == "r2"
    assert r2.list_objects_v2(Bucket="filewit-s3").get("KeyCount", 0) >= 1
    top = client.get("/api/v1/platform/infrastructure/storage/browse", headers=root).json()
    assert top["provider"] == "s3" and top["bucket"] == "filewit-s3"
    assert client.get("/api/v1/platform/infrastructure/storage/browse", headers=root, params={"provider": "r2"}).json()["bucket"] == BUCKET

    # back to R2: S3 stops receiving documents, both documents stay readable
    assert client.post("/api/v1/platform/infrastructure/storage/enable", headers=root).json()["enabled"]
    assert client.get(base, headers=root).json()["active"] == "r2"
    for d in (on_r2, on_s3):
        assert client.get(f"/api/v1/documents/{d['id']}/download", headers=h).status_code == 200
    assert client.get(base, headers=h).status_code == 403
