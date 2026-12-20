"""Object storage abstraction. Binaries never go into PostgreSQL; only their keys do."""

from __future__ import annotations

import abc
from collections.abc import Iterator
from typing import BinaryIO


class StorageError(RuntimeError):
    pass


class StorageBackend(abc.ABC):
    """Provider-independent storage interface (a.k.a. ``StorageProvider``).

    The four abstract primitives are what every provider must implement; the document-level methods below are the
    contract used by business code and have safe defaults, overridden by providers that can do better (checksums,
    presigned URLs, listings). Business modules never import a provider SDK (boto3, azure…) directly."""

    name: str
    supports_presigned_urls: bool = False

    @abc.abstractmethod
    def put(self, key: str, data: BinaryIO, *, content_type: str) -> None: ...

    @abc.abstractmethod
    def open(self, key: str) -> BinaryIO: ...

    @abc.abstractmethod
    def delete(self, key: str) -> None: ...

    @abc.abstractmethod
    def exists(self, key: str) -> bool: ...

    def iter_chunks(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        with self.open(key) as fh:
            while chunk := fh.read(chunk_size):
                yield chunk

    def health(self) -> dict[str, object]:
        return {"provider": self.name, "status": "ok"}

    # ---------------------------------------------------------------- document-level contract
    def test_connection(self, *, write_test: bool = False) -> dict[str, object]:
        return {"status": "CONNECTED", **self.health()}

    def upload_document(self, key: str, data: BinaryIO, *, content_type: str, sha256: str | None = None) -> None:
        self.put(key, data, content_type=content_type)

    def download_document(self, key: str) -> BinaryIO:
        return self.open(key)

    def delete_document(self, key: str) -> None:
        self.delete(key)

    def document_exists(self, key: str) -> bool:
        return self.exists(key)

    def get_document_metadata(self, key: str) -> dict[str, object] | None:
        return {"key": key} if self.exists(key) else None

    def generate_presigned_upload_url(self, key: str, *, content_type: str, expires_in: int = 300) -> str | None:
        return None  # not supported: the API streams the upload

    def generate_presigned_download_url(self, key: str, *, file_name: str, expires_in: int = 300) -> str | None:
        return None  # not supported: the API streams the download

    def list_document_versions(self, prefix: str) -> list[dict[str, object]]:
        return []


StorageProvider = StorageBackend  # name used by the infrastructure specification


def versioned_object_key(tenant_id: object, service_id: object | None, document_id: object, version: int,
                         extension: str) -> str:
    """Hierarchical key used by object stores such as Cloudflare R2:
    tenants/{tenant}/services/{service|_global}/documents/{document}/versions/v000001.pdf

    Every segment is a database GUID (never a name). Documents outside any service live under ``_global``."""
    if version < 1 or version > 999_999:
        raise StorageError("Invalid version number")
    ext = f".{extension.lower()}" if extension else ""
    service = str(service_id) if service_id else "_global"
    return f"tenants/{tenant_id}/services/{service}/documents/{document_id}/versions/v{version:06d}{ext}"


def object_key(tenant_id: object, document_id: object, version: int, sha256: str, extension: str) -> str:
    """Deterministic, tenant-partitioned key. Content-addressed per version for integrity checks."""
    ext = f".{extension}" if extension else ""
    return f"tenants/{tenant_id}/documents/{document_id}/v{version}/{sha256}{ext}"
