"""Cloudflare R2 (S3-compatible API, AWS Signature V4). All Cloudflare/boto3 specifics live in this module."""

from __future__ import annotations

import base64
import hashlib
import logging
import time
import uuid
from typing import Any, BinaryIO

from app.storage.base import StorageBackend, StorageError, key_metadata

log = logging.getLogger(__name__)

TEST_PREFIX = "_documind-healthcheck/"  # technical prefix, never a business document path

# Connection test outcomes (specification §4.4)
CONNECTED = "CONNECTED"
INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
BUCKET_NOT_FOUND = "BUCKET_NOT_FOUND"
ACCESS_DENIED = "ACCESS_DENIED"
ENDPOINT_UNREACHABLE = "ENDPOINT_UNREACHABLE"
CONFIGURATION_ERROR = "CONFIGURATION_ERROR"

_CREDENTIAL_CODES = {"InvalidAccessKeyId", "SignatureDoesNotMatch", "InvalidToken", "Unauthorized",
                     "AuthorizationHeaderMalformed", "InvalidArgument"}
_DENIED_CODES = {"AccessDenied", "Forbidden", "403", "AllAccessDisabled"}
_MISSING_BUCKET = {"NoSuchBucket", "404", "NotFound"}


def endpoint_for(account_id: str) -> str:
    return f"https://{account_id}.r2.cloudflarestorage.com"


def classify(exc: BaseException) -> tuple[str, str]:
    """Map an SDK error to a status and a sanitised message (never credentials or signed URLs)."""
    from botocore.exceptions import (
        ClientError,
        ConnectTimeoutError,
        EndpointConnectionError,
        NoCredentialsError,
        ParamValidationError,
        ReadTimeoutError,
    )

    if isinstance(exc, ClientError):
        err = exc.response.get("Error", {})
        code = str(err.get("Code") or exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", ""))
        if code in _CREDENTIAL_CODES:
            return INVALID_CREDENTIALS, f"Identifiants refusés par R2 ({code})"
        if code in _MISSING_BUCKET:
            return BUCKET_NOT_FOUND, "Le bucket n'existe pas sur ce compte"
        if code in _DENIED_CODES:
            return ACCESS_DENIED, "Accès refusé : vérifiez les permissions du jeton API R2"
        return CONFIGURATION_ERROR, f"Erreur R2 ({code})"
    if isinstance(exc, (EndpointConnectionError, ConnectTimeoutError, ReadTimeoutError)):
        return ENDPOINT_UNREACHABLE, "Point de terminaison injoignable (adresse, réseau ou pare-feu)"
    if isinstance(exc, NoCredentialsError):
        return INVALID_CREDENTIALS, "Identifiants manquants"
    if isinstance(exc, (ParamValidationError, ValueError)):
        return CONFIGURATION_ERROR, "Configuration invalide (bucket, adresse ou région)"
    return CONFIGURATION_ERROR, type(exc).__name__


class CloudflareR2StorageProvider(StorageBackend):
    """S3 API provider (Signature V4). Used as is for Cloudflare R2, and by AwsS3StorageProvider for Amazon S3."""

    name = "r2"
    supports_presigned_urls = True
    hierarchical_keys = True  # tenants/{t}/services/{s}/documents/{d}/versions/v000001.ext
    addressing_style = "path"

    def __init__(self, *, endpoint_url: str | None, bucket: str, access_key_id: str, secret_access_key: str,
                 region: str = "auto", client: Any = None) -> None:
        if endpoint_url is not None and not endpoint_url.startswith("https://"):
            raise StorageError("The storage endpoint must use HTTPS")
        if endpoint_url is None and self.name == "r2":
            raise StorageError("R2 requires an endpoint")
        self.bucket = bucket
        if client is not None:  # tests inject a stubbed / mocked client
            self.client = client
            return
        try:
            import boto3
            from botocore.config import Config
        except ImportError as exc:  # pragma: no cover
            raise StorageError("boto3 is required for the Cloudflare R2 provider") from exc
        self.client = boto3.client(
            "s3", endpoint_url=endpoint_url, region_name=region or ("auto" if self.name == "r2" else "eu-west-3"),
            aws_access_key_id=access_key_id, aws_secret_access_key=secret_access_key,
            config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=30,
                          retries={"max_attempts": 3, "mode": "standard"}, s3={"addressing_style": self.addressing_style}),
        )

    # ------------------------------------------------------------ primitives
    def put(self, key: str, data: BinaryIO, *, content_type: str) -> None:
        self.upload_document(key, data, content_type=content_type)

    def open(self, key: str) -> BinaryIO:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"]  # type: ignore[no-any-return]
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Object not readable: {classify(exc)[1]}") from exc

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def exists(self, key: str) -> bool:
        return self.get_document_metadata(key) is not None

    # ------------------------------------------------------------ document contract
    def upload_document(self, key: str, data: BinaryIO, *, content_type: str, sha256: str | None = None) -> None:
        """Single PUT with a SHA-256 checksum that R2 verifies server-side, then a HEAD to confirm the object."""
        body = data.read()
        digest = hashlib.sha256(body).hexdigest()
        if sha256 and digest != sha256:
            raise StorageError("Checksum mismatch before upload")
        extra: dict[str, Any] = {"ChecksumSHA256": base64.b64encode(bytes.fromhex(digest)).decode(),
                                 "Metadata": {"sha256": digest, **key_metadata(key)}}
        try:
            self.client.put_object(Bucket=self.bucket, Key=key, Body=body, ContentType=content_type, **extra)
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"Upload failed: {classify(exc)[1]}") from exc
        meta = self.get_document_metadata(key)
        if meta is None or int(meta.get("size") or -1) != len(body):
            raise StorageError("Upload could not be verified")
        stored = (meta.get("sha256") or "")
        if stored and stored != digest:
            raise StorageError("Checksum mismatch after upload")

    def get_document_metadata(self, key: str) -> dict[str, object] | None:
        from botocore.exceptions import ClientError

        try:
            head = self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if str(exc.response.get("Error", {}).get("Code")) in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise StorageError(classify(exc)[1]) from exc
        return {"key": key, "size": head.get("ContentLength"), "content_type": head.get("ContentType"),
                "sha256": (head.get("Metadata") or {}).get("sha256"), "etag": head.get("ETag"),
                "last_modified": head.get("LastModified").isoformat() if head.get("LastModified") else None}

    def generate_presigned_upload_url(self, key: str, *, content_type: str, expires_in: int = 300) -> str | None:
        return self.client.generate_presigned_url(  # type: ignore[no-any-return]
            "put_object", Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=min(expires_in, 900))

    def generate_presigned_download_url(self, key: str, *, file_name: str, expires_in: int = 300) -> str | None:
        from urllib.parse import quote

        return self.client.generate_presigned_url(  # type: ignore[no-any-return]
            "get_object", Params={"Bucket": self.bucket, "Key": key,
                                  "ResponseContentDisposition": f"attachment; filename*=UTF-8''{quote(file_name)}"},
            ExpiresIn=min(expires_in, 900))

    def list_document_versions(self, prefix: str) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                out.append({"key": obj["Key"], "size": obj.get("Size")})
        return out

    def browse(self, prefix: str = "", token: str | None = None, limit: int = 200) -> dict[str, object]:
        """One « folder » level of the bucket: sub-prefixes and objects (paged with ``token``)."""
        kw: dict[str, object] = {"Bucket": self.bucket, "Prefix": prefix, "Delimiter": "/", "MaxKeys": max(1, min(limit, 1000))}
        if token:
            kw["ContinuationToken"] = token
        page = self.client.list_objects_v2(**kw)
        return {"folders": [p["Prefix"] for p in page.get("CommonPrefixes", [])],
                "objects": [{"key": o["Key"], "size": o.get("Size"),
                             "last_modified": o["LastModified"].isoformat() if o.get("LastModified") else None}
                            for o in page.get("Contents", []) if o["Key"] != prefix],
                "next_token": page.get("NextContinuationToken") if page.get("IsTruncated") else None}

    def object_details(self, key: str) -> dict[str, object] | None:
        from botocore.exceptions import ClientError

        try:
            head = self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if str(exc.response.get("Error", {}).get("Code")) in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise StorageError(classify(exc)[1]) from exc
        return {"key": key, "size": head.get("ContentLength"), "content_type": head.get("ContentType"),
                "last_modified": head.get("LastModified").isoformat() if head.get("LastModified") else None,
                "metadata": dict(head.get("Metadata") or {})}

    def test_connection(self, *, write_test: bool = False) -> dict[str, object]:
        """Real S3 calls: HeadBucket (reachability + auth + bucket), ListObjectsV2 (read permission), then an
        optional PUT/HEAD/DELETE of a throw-away object under a technical prefix (write permission)."""
        started = time.perf_counter()
        result: dict[str, object] = {"provider": self.name, "bucket": self.bucket, "write_tested": write_test}
        try:
            self.client.head_bucket(Bucket=self.bucket)
            self.client.list_objects_v2(Bucket=self.bucket, MaxKeys=1)
            result["read_ok"] = True
            if write_test:
                key = f"{TEST_PREFIX}{uuid.uuid4()}.txt"
                body = b"documind connectivity test"
                self.client.put_object(Bucket=self.bucket, Key=key, Body=body, ContentType="text/plain")
                try:
                    self.client.head_object(Bucket=self.bucket, Key=key)
                finally:
                    self.client.delete_object(Bucket=self.bucket, Key=key)
                result["write_ok"] = True
            result["status"] = CONNECTED
            result["detail"] = "Connexion réussie"
        except Exception as exc:  # noqa: BLE001
            status, detail = classify(exc)
            result.update(status=status, detail=detail)
            log.warning("r2_connection_test_failed", extra={"status": status})
        result["latency_ms"] = round((time.perf_counter() - started) * 1000)
        return result


class AwsS3StorageProvider(CloudflareR2StorageProvider):
    """Amazon S3 (or any S3-compatible service when an endpoint is given)."""

    name = "s3"
    addressing_style = "virtual"
