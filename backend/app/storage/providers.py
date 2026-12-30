"""Storage providers: local filesystem (dev only), S3 / S3-compatible, Azure Blob."""

from __future__ import annotations

import io
import os
import shutil
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO

from app.core.config import get_settings
from app.storage.base import StorageBackend, StorageError


class LocalStorage(StorageBackend):
    name = "local"

    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root not in path.parents:
            raise StorageError("Invalid storage key")  # path traversal guard
        return path

    def put(self, key: str, data: BinaryIO, *, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".part")
        with open(tmp, "wb") as fh:
            shutil.copyfileobj(data, fh, length=1024 * 1024)
        os.replace(tmp, path)

    def open(self, key: str) -> BinaryIO:
        path = self._path(key)
        if not path.exists():
            raise StorageError(f"Object not found: {key}")
        return open(path, "rb")

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


class S3Storage(StorageBackend):
    name = "s3"

    def __init__(self, bucket: str, endpoint_url: str | None, region: str | None) -> None:
        try:
            import boto3
        except ImportError as exc:  # pragma: no cover
            raise StorageError("boto3 is required for the S3 storage provider") from exc
        self.bucket = bucket
        self.client = boto3.client("s3", endpoint_url=endpoint_url, region_name=region)

    def put(self, key: str, data: BinaryIO, *, content_type: str) -> None:
        from app.storage.base import key_metadata

        self.client.upload_fileobj(data, self.bucket, key, ExtraArgs={
            "ContentType": content_type, "ServerSideEncryption": "AES256", "Metadata": key_metadata(key)})

    def open(self, key: str) -> BinaryIO:
        obj = self.client.get_object(Bucket=self.bucket, Key=key)
        return obj["Body"]  # type: ignore[no-any-return]

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:  # noqa: BLE001
            return False


class AzureBlobStorage(StorageBackend):
    name = "azure_blob"

    def __init__(self, connection_string: str, container: str) -> None:
        try:
            from azure.storage.blob import BlobServiceClient
        except ImportError as exc:  # pragma: no cover
            raise StorageError("azure-storage-blob is required for the Azure Blob provider") from exc
        self.container = BlobServiceClient.from_connection_string(connection_string).get_container_client(container)

    def put(self, key: str, data: BinaryIO, *, content_type: str) -> None:
        from azure.storage.blob import ContentSettings

        from app.storage.base import key_metadata

        self.container.upload_blob(key, data, overwrite=True, metadata=_azure_meta(key_metadata(key)),
                                   content_settings=ContentSettings(content_type=content_type))

    def open(self, key: str) -> BinaryIO:
        return io.BytesIO(self.container.download_blob(key).readall())

    def delete(self, key: str) -> None:
        self.container.delete_blob(key)

    def exists(self, key: str) -> bool:
        return bool(self.container.get_blob_client(key).exists())


def _azure_meta(meta: dict[str, str]) -> dict[str, str]:
    """Azure metadata names must be C# identifiers: filewit-document-id → filewit_document_id."""
    return {k.replace("-", "_"): v for k, v in meta.items()}


_r2_cache: dict[str, StorageBackend] = {}


def _r2() -> StorageBackend:
    """Cloudflare R2 configured from the Pilot console (system_storage_config). Reads keep working when R2 is
    disabled for new uploads, so documents already stored there stay reachable."""
    from app.services import infrastructure_service

    cfg = infrastructure_service.load_r2_runtime()
    if cfg is None:
        raise StorageError("Cloudflare R2 is not configured")
    cached = _r2_cache.get(cfg["fingerprint"])
    if cached is None:
        from app.storage.r2 import CloudflareR2StorageProvider

        _r2_cache.clear()
        cached = _r2_cache[cfg["fingerprint"]] = CloudflareR2StorageProvider(
            endpoint_url=cfg["endpoint_url"], bucket=cfg["bucket"], region=cfg["region"],
            access_key_id=cfg["access_key_id"], secret_access_key=cfg["secret_access_key"])
    return cached


def get_storage(provider: str | None = None) -> StorageBackend:
    if provider == "r2":
        return _r2()
    if provider and provider.startswith("ps:"):
        from app.services import platform_storage_service

        return platform_storage_service.resolve(provider)
    if provider and provider.startswith("tp:"):
        from app.services import storage_profile_service

        return storage_profile_service.resolve(provider)
    return _env_storage(provider)


def platform_storage() -> StorageBackend:
    """R2 when enabled by the Pilot, else the S3 / Azure storage the Pilot enabled, else the deployment default."""
    from app.services import infrastructure_service, platform_storage_service

    if infrastructure_service.r2_enabled():
        return _r2()
    code = platform_storage_service.enabled_code()
    return platform_storage_service.resolve(platform_storage_service.provider_key(code)) if code else _env_storage(None)


def platform_storage_label() -> str:
    from app.services import infrastructure_service, platform_storage_service

    if infrastructure_service.r2_enabled():
        return "Cloudflare R2 de la plateforme"
    code = platform_storage_service.enabled_code()
    if code:
        return {"s3": "Amazon S3 de la plateforme", "azure_blob": "Azure Blob de la plateforme",
                "azure_files": "Azure Files de la plateforme"}[code]
    return {"local": "Disque du serveur", "s3": "Amazon S3 de la plateforme",
            "azure_blob": "Azure Blob de la plateforme"}.get(get_settings().storage_provider, "Stockage de la plateforme")


def storage_for_new_document(tenant_id: object | None = None) -> StorageBackend:
    """Where new documents go: the organisation's chosen storage if its administrator picked one, else the
    platform's (Cloudflare R2 once enabled by the Pilot, otherwise the deployment default)."""
    if tenant_id is not None:
        import uuid as _uuid

        from app.services import storage_profile_service

        chosen = storage_profile_service.active_for(tenant_id if isinstance(tenant_id, _uuid.UUID) else _uuid.UUID(str(tenant_id)))
        if chosen is not None:
            return chosen
    return platform_storage()


def key_for(storage: StorageBackend, *, tenant_id: object, service_id: object | None, document_id: object,
            version: int, sha256: str, extension: str) -> str:
    """Object key for a new version. R2 and the organisation storages (S3, Azure Blob, Azure Files) use the
    hierarchical tenant/service/document/version layout; the deployment's own providers keep their historical layout."""
    from app.storage.base import object_key, versioned_object_key

    if storage.name == "r2" or getattr(storage, "hierarchical_keys", False):
        return versioned_object_key(tenant_id, service_id, document_id, version, extension)
    return object_key(tenant_id, document_id, version, sha256, extension)


@lru_cache
def _env_storage(provider: str | None = None) -> StorageBackend:
    settings = get_settings()
    provider = provider or settings.storage_provider
    if provider == "local":
        if settings.environment == "prod":
            raise StorageError("Local storage is not allowed in production")
        return LocalStorage(settings.storage_local_root)
    if provider == "s3":
        if not settings.s3_bucket:
            raise StorageError("S3 storage selected but DOCUMIND_S3_BUCKET is not configured")
        return S3Storage(settings.s3_bucket, settings.s3_endpoint_url, settings.s3_region)
    if provider == "azure_blob":
        if not (settings.azure_blob_connection_string and settings.azure_blob_container):
            raise StorageError("Azure Blob storage selected but not configured")
        return AzureBlobStorage(settings.azure_blob_connection_string, settings.azure_blob_container)
    raise StorageError(f"Unknown storage provider '{provider}'")
