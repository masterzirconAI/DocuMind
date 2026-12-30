"""Organisation storage choice: the tenant admin adds R2 / Amazon S3 / Azure Blob / Azure Files, tests, then picks
where new documents go. Documents stay readable where they were written."""

from __future__ import annotations

import hashlib
import io
import os
from types import SimpleNamespace

import boto3
import pytest
from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_documents import text_pdf

R2_ENDPOINT = "https://acct42.r2.cloudflarestorage.com"


@pytest.fixture
def clouds():
    os.environ["MOTO_S3_CUSTOM_ENDPOINTS"] = R2_ENDPOINT
    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    from moto import mock_aws

    from app.services import storage_profile_service

    with mock_aws():
        aws = boto3.client("s3", region_name="eu-west-3", aws_access_key_id="x", aws_secret_access_key="y")
        aws.create_bucket(Bucket="acme-ged", CreateBucketConfiguration={"LocationConstraint": "eu-west-3"})
        r2 = boto3.client("s3", endpoint_url=R2_ENDPOINT, region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="y")
        r2.create_bucket(Bucket="acme-r2")
        storage_profile_service._cache.clear()
        yield SimpleNamespace(aws=aws, r2=r2)
    storage_profile_service._cache.clear()


def _upload(client: TestClient, h: dict, name: str) -> dict:
    r = client.post("/api/v1/documents", headers=h, files={"file": (name, text_pdf([name]), "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()


def test_admin_arbitrates_between_platform_and_own_storages(client: TestClient, two_tenants: dict, clouds) -> None:
    a, b = auth(two_tenants["token_a"]), auth(two_tenants["token_b"])
    ov = client.get("/api/v1/tenant/storage", headers=a).json()
    assert ov["active_profile_id"] is None and {p["code"] for p in ov["providers"]} == {"r2", "s3", "azure_blob", "azure_files"}
    before = _upload(client, a, "avant.pdf")

    # Validation: missing secret, bad bucket.
    r = client.post("/api/v1/tenant/storage/profiles", headers=a, json={"provider": "s3", "settings": {"region": "eu-west-3", "bucket": "acme-ged"}})
    assert r.json()["error"]["code"] == "missing_field"
    r = client.post("/api/v1/tenant/storage/profiles", headers=a, json={"provider": "s3", "settings": {"region": "eu-west-3", "bucket": "A_B"},
                                                                        "secrets": {"access_key_id": "AKIA1234", "secret_access_key": "s"}})
    assert r.json()["error"]["code"] == "invalid_bucket"

    s3 = client.post("/api/v1/tenant/storage/profiles", headers=a, json={
        "name": "AWS Paris", "provider": "s3", "settings": {"region": "eu-west-3", "bucket": "acme-ged"},
        "secrets": {"access_key_id": "AKIAEXAMPLE9876", "secret_access_key": "very-secret"}}).json()
    assert s3["secret_hint"] == "…9876" and "very-secret" not in str(s3) and not s3["tested"]
    # Not tested → cannot be chosen.
    assert client.post("/api/v1/tenant/storage/choice", headers=a, json={"profile_id": s3["id"]}).json()["error"]["code"] == "profile_not_tested"
    t = client.post(f"/api/v1/tenant/storage/profiles/{s3['id']}/test", headers=a).json()
    assert t["status"] == "CONNECTED" and t["write_ok"] and t["profile"]["tested"]
    ov = client.post("/api/v1/tenant/storage/choice", headers=a, json={"profile_id": s3["id"]}).json()
    assert ov["active_profile_id"] == s3["id"]

    doc = _upload(client, a, "contrat.pdf")
    keys = [o["Key"] for o in clouds.aws.list_objects_v2(Bucket="acme-ged").get("Contents", []) if not o["Key"].startswith("_documind")]
    tid = two_tenants["a"]["id"]
    assert len(keys) == 1 and keys[0].startswith(f"tenants/{tid}/services/_global/documents/{doc['id']}/versions/v000001")
    # Both documents stay downloadable: the old one from the platform storage, the new one from S3.
    for d in (before, doc):
        r = client.get(f"/api/v1/documents/{d['id']}/download", headers=a, follow_redirects=False)
        assert r.status_code in (200, 307), r.text
    # Another organisation is not affected and cannot see the profile.
    assert client.get("/api/v1/tenant/storage", headers=b).json()["profiles"] == []
    other = _upload(client, b, "b.pdf")
    assert not other.get("storage_provider", "").startswith("tp:")

    # The profile holds a document: cannot be deleted, and cannot be edited while active.
    assert client.delete(f"/api/v1/tenant/storage/profiles/{s3['id']}", headers=a).json()["error"]["code"] == "profile_active"
    r = client.patch(f"/api/v1/tenant/storage/profiles/{s3['id']}", headers=a, json={"settings": {"region": "eu-west-1", "bucket": "acme-ged"}})
    assert r.json()["error"]["code"] == "profile_active"
    client.post("/api/v1/tenant/storage/choice", headers=a, json={"profile_id": None})
    assert client.delete(f"/api/v1/tenant/storage/profiles/{s3['id']}", headers=a).json()["error"]["code"] == "profile_in_use"
    r = client.get(f"/api/v1/documents/{doc['id']}/download", headers=a, follow_redirects=False)
    assert r.status_code in (200, 307)  # still readable after switching back to the platform

    # R2 as a second choice; editing it resets the test.
    r2 = client.post("/api/v1/tenant/storage/profiles", headers=a, json={
        "provider": "r2", "settings": {"account_id": "acct42", "bucket": "acme-r2"},
        "secrets": {"access_key_id": "R2KEY5555", "secret_access_key": "r2-secret"}}).json()
    assert client.post(f"/api/v1/tenant/storage/profiles/{r2['id']}/test", headers=a).json()["status"] == "CONNECTED"
    client.patch(f"/api/v1/tenant/storage/profiles/{r2['id']}", headers=a, json={"settings": {"account_id": "acct42", "bucket": "acme-r2"},
                                                                                   "secrets": {"secret_access_key": "rotated"}})
    assert client.get("/api/v1/tenant/storage", headers=a).json()["profiles"][1]["tested"] is False


class _Props(SimpleNamespace):
    pass


class FakeAzure:
    """Just enough of the Azure container / share clients for the provider contract."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, dict, str]] = {}

    # blob container API
    def upload_blob(self, key, body, overwrite, metadata, content_settings):  # noqa: ANN001
        self.objects[key] = (body, metadata, content_settings.content_type)

    def get_blob_client(self, key):  # noqa: ANN001
        return SimpleNamespace(get_blob_properties=lambda: self._props(key))

    def download_blob(self, key):  # noqa: ANN001
        return SimpleNamespace(readall=lambda: self.objects[key][0])

    def delete_blob(self, key):  # noqa: ANN001
        self.objects.pop(key)

    def get_container_properties(self):
        return {}

    def list_blobs(self, results_per_page=None, name_starts_with=""):  # noqa: ANN001
        return [SimpleNamespace(name=k, size=len(v[0])) for k, v in self.objects.items() if k.startswith(name_starts_with)]

    # file share API
    def get_directory_client(self, path):  # noqa: ANN001
        return SimpleNamespace(create_directory=lambda: None, list_directories_and_files=lambda: [])

    def get_file_client(self, key):  # noqa: ANN001
        return SimpleNamespace(
            upload_file=lambda body, metadata, content_settings: self.objects.__setitem__(key, (body, metadata, content_settings.content_type)),
            get_file_properties=lambda: self._props(key), download_file=lambda: SimpleNamespace(readall=lambda: self.objects[key][0]),
            delete_file=lambda: self.objects.pop(key))

    def get_share_properties(self):
        return {}

    def list_directories_and_files(self, results_per_page=None):  # noqa: ANN001
        return []

    def _props(self, key: str):  # noqa: ANN202
        from azure.core.exceptions import ResourceNotFoundError

        if key not in self.objects:
            raise ResourceNotFoundError("missing")
        body, meta, ctype = self.objects[key]
        return _Props(size=len(body), metadata=meta, content_settings=SimpleNamespace(content_type=ctype), etag="e", last_modified=None)


@pytest.mark.parametrize("kind", ["blob", "files"])
def test_azure_providers_contract(kind: str) -> None:
    from app.storage.azure import AzureBlobStorageProvider, AzureFilesStorageProvider

    fake = FakeAzure()
    p = (AzureBlobStorageProvider(account_name="acmestore", container="ged", account_key="a2V5", client=fake) if kind == "blob"
         else AzureFilesStorageProvider(account_name="acmestore", share="ged", account_key="a2V5", client=fake))
    body = b"%PDF-1.4 test"
    key = "tenants/t/services/_global/documents/d/versions/v000001.pdf"
    p.upload_document(key, io.BytesIO(body), content_type="application/pdf", sha256=hashlib.sha256(body).hexdigest())
    assert p.exists(key) and p.open(key).read() == body
    assert p.get_document_metadata(key)["sha256"] == hashlib.sha256(body).hexdigest()
    url = p.generate_presigned_download_url(key, file_name="contrat.pdf")
    assert url and url.startswith(f"https://acmestore.{'blob' if kind == 'blob' else 'file'}.core.windows.net/ged/") and "sig=" in url
    t = p.test_connection(write_test=True)
    assert t["status"] == "CONNECTED" and t["write_ok"]
    p.delete(key)
    assert not p.exists(key)
    # SAS-token configuration: no new links minted (the API streams the file instead).
    sas = (AzureBlobStorageProvider(account_name="acmestore", container="ged", sas_token="?sv=x&sig=y", client=fake) if kind == "blob"
           else AzureFilesStorageProvider(account_name="acmestore", share="ged", sas_token="sv=x&sig=y", client=fake))
    assert sas.generate_presigned_download_url(key, file_name="x.pdf") is None


def test_azure_profile_validation(client: TestClient, two_tenants: dict) -> None:
    a = auth(two_tenants["token_a"])
    r = client.post("/api/v1/tenant/storage/profiles", headers=a, json={"provider": "azure_files", "settings": {"account_name": "Bad_Name", "share": "ged"},
                                                                        "secrets": {"account_key": "k"}})
    assert r.json()["error"]["code"] == "invalid_account"
    r = client.post("/api/v1/tenant/storage/profiles", headers=a, json={"provider": "azure_blob", "settings": {"account_name": "acmestore", "container": "ged"}})
    assert r.json()["error"]["code"] == "missing_field"
    ok = client.post("/api/v1/tenant/storage/profiles", headers=a, json={"provider": "azure_files", "name": "Partage RH",
                                                                         "settings": {"account_name": "acmestore", "share": "ged"},
                                                                         "secrets": {"account_key": "a2V5LWV4YW1wbGU="}})
    assert ok.status_code == 201 and ok.json()["provider_label"].startswith("Azure Files")


def test_azure_blob_browse_lists_one_level() -> None:
    from datetime import UTC, datetime

    from azure.storage.blob import BlobPrefix

    from app.storage.azure import AzureBlobStorageProvider

    class Pages:
        continuation_token = "next-1"

        def __init__(self, items):  # noqa: ANN001
            self.items = items

        def __iter__(self):
            return iter([self.items])

        def __next__(self):
            return self.items

    class Blob:
        def __init__(self, name: str) -> None:
            self.name, self.size, self.last_modified = name, 12, datetime(2026, 12, 30, tzinfo=UTC)

    class Walk:
        def by_page(self, token):  # noqa: ANN001
            assert token is None
            return Pages([BlobPrefix(prefix="tenants/a/"), Blob("tenants/readme.txt")])

    class Container:
        def walk_blobs(self, **kw):  # noqa: ANN003
            assert kw["name_starts_with"] == "tenants/" and kw["delimiter"] == "/"
            return Walk()

    p = AzureBlobStorageProvider(account_name="filewit", container="docs", account_key="a2V5", client=Container())
    out = p.browse("tenants/")
    assert out["folders"] == ["tenants/a/"] and out["objects"][0]["key"] == "tenants/readme.txt" and out["next_token"] == "next-1"
