"""Azure Blob Storage and Azure Files (SMB file share) providers. All Azure SDK specifics live in this module.

Authentication: storage account name + account key (preferred: allows short-lived SAS download links) or a SAS
token. Both providers write under the same hierarchical layout as R2 and verify each upload (size + SHA-256)."""

from __future__ import annotations

import hashlib
import io
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, BinaryIO

from app.storage.base import StorageBackend, StorageError, key_metadata
from app.storage.providers import _azure_meta
from app.storage.r2 import (
    ACCESS_DENIED,
    BUCKET_NOT_FOUND,
    CONFIGURATION_ERROR,
    CONNECTED,
    ENDPOINT_UNREACHABLE,
    INVALID_CREDENTIALS,
    TEST_PREFIX,
)

log = logging.getLogger(__name__)


def classify(exc: BaseException) -> tuple[str, str]:
    """Azure SDK error → status + sanitised message (no keys, no SAS)."""
    try:
        from azure.core.exceptions import (
            ClientAuthenticationError,
            HttpResponseError,
            ResourceNotFoundError,
            ServiceRequestError,
        )
    except ImportError:  # pragma: no cover
        return CONFIGURATION_ERROR, type(exc).__name__
    if isinstance(exc, ClientAuthenticationError):
        return INVALID_CREDENTIALS, "Clé ou jeton SAS refusé par Azure"
    if isinstance(exc, ResourceNotFoundError):
        return BUCKET_NOT_FOUND, "Le conteneur ou le partage n'existe pas sur ce compte"
    if isinstance(exc, HttpResponseError):
        code = str(getattr(exc, "error_code", "") or getattr(exc, "status_code", ""))
        if code in {"AuthorizationFailure", "AuthorizationPermissionMismatch", "403", "AuthenticationFailed"}:
            return ACCESS_DENIED, "Accès refusé : vérifiez les droits de la clé ou du SAS"
        return CONFIGURATION_ERROR, f"Erreur Azure ({code or exc.__class__.__name__})"
    if isinstance(exc, ServiceRequestError):
        return ENDPOINT_UNREACHABLE, "Compte de stockage injoignable (nom, réseau ou pare-feu)"
    if isinstance(exc, ValueError):
        return CONFIGURATION_ERROR, "Configuration invalide"
    return CONFIGURATION_ERROR, type(exc).__name__


def _credential(account_key: str | None, sas_token: str | None) -> Any:
    if account_key:
        return account_key
    if sas_token:
        return sas_token.lstrip("?")
    raise StorageError("An account key or a SAS token is required")


class _AzureBase(StorageBackend):
    supports_presigned_urls = True
    hierarchical_keys = True

    def __init__(self, account_name: str, account_key: str | None, sas_token: str | None, endpoint_suffix: str) -> None:
        self.account_name, self.account_key, self.endpoint_suffix = account_name, account_key, endpoint_suffix or "core.windows.net"
        self.credential = _credential(account_key, sas_token)

    def put(self, key: str, data: BinaryIO, *, content_type: str) -> None:
        self.upload_document(key, data, content_type=content_type)

    def exists(self, key: str) -> bool:
        return self.get_document_metadata(key) is not None

    def _verify(self, key: str, size: int, digest: str) -> None:
        meta = self.get_document_metadata(key)
        if meta is None or int(meta.get("size") or -1) != size:
            raise StorageError("Upload could not be verified")
        if meta.get("sha256") and meta["sha256"] != digest:
            raise StorageError("Checksum mismatch after upload")

    def test_connection(self, *, write_test: bool = False) -> dict[str, object]:
        started = time.perf_counter()
        result: dict[str, object] = {"provider": self.name, "bucket": self.target, "write_tested": write_test}
        try:
            self._probe()
            result["read_ok"] = True
            if write_test:
                key = f"{TEST_PREFIX}{uuid.uuid4()}.txt"
                self.upload_document(key, io.BytesIO(b"documind connectivity test"), content_type="text/plain")
                self.delete(key)
                result["write_ok"] = True
            result.update(status=CONNECTED, detail="Connexion réussie")
        except Exception as exc:  # noqa: BLE001
            status, detail = classify(exc)
            result.update(status=status, detail=detail)
            log.warning("azure_connection_test_failed", extra={"status": status, "provider": self.name})
        result["latency_ms"] = round((time.perf_counter() - started) * 1000)
        return result

    target: str

    def _probe(self) -> None:  # pragma: no cover - overridden
        raise NotImplementedError


class AzureBlobStorageProvider(_AzureBase):
    name = "azure_blob"

    def __init__(self, *, account_name: str, container: str, account_key: str | None = None, sas_token: str | None = None,
                 endpoint_suffix: str = "core.windows.net", client: Any = None) -> None:
        super().__init__(account_name, account_key, sas_token, endpoint_suffix)
        self.target = container
        if client is not None:
            self.container = client
            return
        from azure.storage.blob import BlobServiceClient

        service = BlobServiceClient(f"https://{account_name}.blob.{self.endpoint_suffix}", credential=self.credential)
        self.container = service.get_container_client(container)

    def upload_document(self, key: str, data: BinaryIO, *, content_type: str, sha256: str | None = None) -> None:
        from azure.storage.blob import ContentSettings

        body = data.read()
        digest = hashlib.sha256(body).hexdigest()
        if sha256 and digest != sha256:
            raise StorageError("Checksum mismatch before upload")
        try:
            self.container.upload_blob(key, body, overwrite=False, metadata={"sha256": digest, **_azure_meta(key_metadata(key))},
                                       content_settings=ContentSettings(content_type=content_type))
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Upload failed: {classify(exc)[1]}") from exc
        self._verify(key, len(body), digest)

    def open(self, key: str) -> BinaryIO:
        try:
            return io.BytesIO(self.container.download_blob(key).readall())
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Object not readable: {classify(exc)[1]}") from exc

    def delete(self, key: str) -> None:
        self.container.delete_blob(key)

    def get_document_metadata(self, key: str) -> dict[str, object] | None:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            p = self.container.get_blob_client(key).get_blob_properties()
        except ResourceNotFoundError:
            return None
        except Exception as exc:  # noqa: BLE001
            raise StorageError(classify(exc)[1]) from exc
        return {"key": key, "size": p.size, "content_type": p.content_settings.content_type,
                "sha256": (p.metadata or {}).get("sha256"), "etag": p.etag,
                "last_modified": p.last_modified.isoformat() if p.last_modified else None}

    def generate_presigned_download_url(self, key: str, *, file_name: str, expires_in: int = 300) -> str | None:
        if not self.account_key:
            return None  # a SAS-token configuration cannot mint new SAS links: the API streams instead
        from urllib.parse import quote

        from azure.storage.blob import BlobSasPermissions, generate_blob_sas

        sas = generate_blob_sas(self.account_name, self.target, key, account_key=self.account_key,
                                permission=BlobSasPermissions(read=True),
                                expiry=datetime.now(UTC) + timedelta(seconds=min(expires_in, 900)),
                                content_disposition=f"attachment; filename*=UTF-8''{quote(file_name)}")
        return f"https://{self.account_name}.blob.{self.endpoint_suffix}/{self.target}/{quote(key)}?{sas}"

    def list_document_versions(self, prefix: str) -> list[dict[str, object]]:
        return [{"key": b.name, "size": b.size} for b in self.container.list_blobs(name_starts_with=prefix)]

    def browse(self, prefix: str = "", token: str | None = None, limit: int = 200) -> dict[str, object]:
        """One « folder » level of the container (virtual folders on "/")."""
        from azure.storage.blob import BlobPrefix

        pages = self.container.walk_blobs(name_starts_with=prefix or None, delimiter="/", results_per_page=max(1, min(limit, 1000))).by_page(token)
        page = next(pages, [])
        folders: list[str] = []
        objects: list[dict[str, object]] = []
        for item in page:
            if isinstance(item, BlobPrefix):
                folders.append(item.name)
            elif item.name != prefix:
                objects.append({"key": item.name, "size": item.size,
                                "last_modified": item.last_modified.isoformat() if item.last_modified else None})
        return {"folders": folders, "objects": objects, "next_token": getattr(pages, "continuation_token", None)}

    def object_details(self, key: str) -> dict[str, object] | None:
        return self.get_document_metadata(key)

    def _probe(self) -> None:
        self.container.get_container_properties()
        next(iter(self.container.list_blobs(results_per_page=1)), None)


class AzureFilesStorageProvider(_AzureBase):
    """Azure Files share. Directories are created on demand (a file share has real folders)."""

    name = "azure_files"

    def __init__(self, *, account_name: str, share: str, account_key: str | None = None, sas_token: str | None = None,
                 endpoint_suffix: str = "core.windows.net", client: Any = None) -> None:
        super().__init__(account_name, account_key, sas_token, endpoint_suffix)
        self.target = share
        if client is not None:
            self.share = client
            return
        from azure.storage.fileshare import ShareClient

        self.share = ShareClient(f"https://{account_name}.file.{self.endpoint_suffix}", share_name=share,
                                 credential=self.credential)

    def _ensure_dirs(self, key: str) -> None:
        from azure.core.exceptions import ResourceExistsError

        parts = key.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            try:
                self.share.get_directory_client("/".join(parts[:i])).create_directory()
            except ResourceExistsError:
                continue

    def upload_document(self, key: str, data: BinaryIO, *, content_type: str, sha256: str | None = None) -> None:
        from azure.storage.fileshare import ContentSettings

        body = data.read()
        digest = hashlib.sha256(body).hexdigest()
        if sha256 and digest != sha256:
            raise StorageError("Checksum mismatch before upload")
        try:
            self._ensure_dirs(key)
            self.share.get_file_client(key).upload_file(body, metadata={"sha256": digest, **_azure_meta(key_metadata(key))},
                                                        content_settings=ContentSettings(content_type=content_type))
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Upload failed: {classify(exc)[1]}") from exc
        self._verify(key, len(body), digest)

    def open(self, key: str) -> BinaryIO:
        try:
            return io.BytesIO(self.share.get_file_client(key).download_file().readall())
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Object not readable: {classify(exc)[1]}") from exc

    def delete(self, key: str) -> None:
        self.share.get_file_client(key).delete_file()

    def get_document_metadata(self, key: str) -> dict[str, object] | None:
        from azure.core.exceptions import ResourceNotFoundError

        try:
            p = self.share.get_file_client(key).get_file_properties()
        except ResourceNotFoundError:
            return None
        except Exception as exc:  # noqa: BLE001
            raise StorageError(classify(exc)[1]) from exc
        return {"key": key, "size": p.size, "content_type": p.content_settings.content_type,
                "sha256": (p.metadata or {}).get("sha256"), "etag": p.etag,
                "last_modified": p.last_modified.isoformat() if p.last_modified else None}

    def generate_presigned_download_url(self, key: str, *, file_name: str, expires_in: int = 300) -> str | None:
        if not self.account_key:
            return None
        from urllib.parse import quote

        from azure.storage.fileshare import FileSasPermissions, generate_file_sas

        parts = key.split("/")
        sas = generate_file_sas(self.account_name, self.target, parts, account_key=self.account_key,
                                permission=FileSasPermissions(read=True),
                                expiry=datetime.now(UTC) + timedelta(seconds=min(expires_in, 900)),
                                content_disposition=f"attachment; filename*=UTF-8''{quote(file_name)}")
        return f"https://{self.account_name}.file.{self.endpoint_suffix}/{self.target}/{quote(key)}?{sas}"

    def list_document_versions(self, prefix: str) -> list[dict[str, object]]:
        try:
            items = self.share.get_directory_client(prefix.rstrip("/")).list_directories_and_files()
            return [{"key": f"{prefix.rstrip('/')}/{i['name']}", "size": i.get("size")} for i in items if not i.get("is_directory")]
        except Exception:  # noqa: BLE001 - folder not created yet
            return []

    def browse(self, prefix: str = "", token: str | None = None, limit: int = 200) -> dict[str, object]:
        """One folder of the share (real directories)."""
        base = prefix.rstrip("/")
        pages = self.share.get_directory_client(base).list_directories_and_files(results_per_page=max(1, min(limit, 1000))).by_page(token)
        folders: list[str] = []
        objects: list[dict[str, object]] = []
        for item in next(pages, []):
            path = f"{base}/{item['name']}" if base else item["name"]
            if item.get("is_directory"):
                folders.append(path + "/")
            else:
                lm = item.get("last_modified")
                objects.append({"key": path, "size": item.get("size"), "last_modified": lm.isoformat() if lm else None})
        return {"folders": folders, "objects": objects, "next_token": getattr(pages, "continuation_token", None)}

    def object_details(self, key: str) -> dict[str, object] | None:
        return self.get_document_metadata(key)

    def _probe(self) -> None:
        self.share.get_share_properties()
        next(iter(self.share.list_directories_and_files(results_per_page=1)), None)
