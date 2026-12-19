"""Cloud and file-transfer import sources: Amazon S3 (and compatible), Azure Blob Storage, Google Drive, SFTP.

Implemented over plain HTTP (signed requests) to stay vendor-neutral and testable, like the SharePoint source.
Each source yields :class:`IncomingFile` objects whose ``external_id`` changes when the remote file changes
(ETag / md5 / modification time), so a file is imported once per version and never twice.
Credentials are least-privilege and read-only: S3 access key limited to the bucket/prefix, an Azure SAS token
with read + list, a Google service account the folder is shared with, an SFTP account. The SFTP host key
fingerprint is mandatory: an unknown or changed server key aborts the run (no trust-on-first-use).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlencode, urlparse

import httpx
from defusedxml import ElementTree as ET  # remote XML is untrusted: no entities, no bombs

MAX_ITEMS_PER_RUN = 100
MAX_FILE_BYTES = 200 * 1024 * 1024

# Test hooks
http_transport: httpx.BaseTransport | None = None
sftp_factory: Callable[[dict[str, Any], dict[str, Any]], Any] | None = None


def _client() -> httpx.Client:
    return httpx.Client(timeout=120, transport=http_transport, follow_redirects=False)


def _error(msg: str):  # type: ignore[no-untyped-def]
    from app.services.connector_service import ConnectorError

    return ConnectorError(msg)


def _incoming(**kw: Any):  # type: ignore[no-untyped-def]
    from app.services.connector_service import IncomingFile

    return IncomingFile(**kw)


# ====================================================================== Amazon S3 (Signature V4)
def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def sigv4_headers(method: str, url: str, *, region: str, access_key: str, secret_key: str,
                  headers: dict[str, str] | None = None, payload_hash: str = "UNSIGNED-PAYLOAD",
                  now: datetime | None = None, service: str = "s3") -> dict[str, str]:
    """AWS Signature Version 4 for a request without body. Returns the headers to send (incl. Authorization)."""
    now = now or datetime.now(UTC)
    amz_date, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    parsed = urlparse(url)
    host = parsed.netloc
    canonical_uri = quote(parsed.path or "/", safe="/-_.~%")
    query_pairs = sorted((k, v) for k, v in (p.split("=", 1) if "=" in p else (p, "") for p in parsed.query.split("&") if p))
    canonical_query = "&".join(f"{quote(k, safe='-_.~%')}={quote(v, safe='-_.~%')}" for k, v in query_pairs)
    all_headers = {"host": host, "x-amz-date": amz_date, "x-amz-content-sha256": payload_hash,
                   **{k.lower(): v for k, v in (headers or {}).items()}}
    signed = ";".join(sorted(all_headers))
    canonical_headers = "".join(f"{k}:{' '.join(str(all_headers[k]).split())}\n" for k in sorted(all_headers))
    canonical_request = "\n".join([method, canonical_uri, canonical_query, canonical_headers, signed, payload_hash])
    scope = f"{day}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical_request.encode()).hexdigest()])
    k = _sign(_sign(_sign(_sign(("AWS4" + secret_key).encode(), day), region), service), "aws4_request")
    signature = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    out = {k2: v for k2, v in all_headers.items() if k2 != "host"}
    out["Authorization"] = f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed}, Signature={signature}"
    return out


def _s3_base(cfg: dict[str, Any]) -> str:
    bucket = cfg["bucket"]
    endpoint = (cfg.get("endpoint") or "").rstrip("/")
    if endpoint:  # S3-compatible (MinIO, OVH, Scaleway, Wasabi…): path-style addressing
        return f"{endpoint}/{bucket}"
    return f"https://{bucket}.s3.{cfg.get('region') or 'us-east-1'}.amazonaws.com"


def fetch_s3(c: Any) -> Iterator[Any]:
    from app.services.connector_service import unseal

    cfg, sec = c.config, unseal(c)
    region = cfg.get("region") or "us-east-1"
    base = _s3_base(cfg)
    prefix = str(cfg.get("prefix") or "").lstrip("/")
    ns = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
    token: str | None = None
    count = 0
    with _client() as client:
        while count < MAX_ITEMS_PER_RUN:
            params = {"list-type": "2", "max-keys": "200", **({"prefix": prefix} if prefix else {}),
                      **({"continuation-token": token} if token else {})}
            url = f"{base}/?{urlencode(sorted(params.items()), quote_via=quote)}"
            r = client.get(url, headers=sigv4_headers("GET", url, region=region, access_key=sec["access_key_id"],
                                                      secret_key=sec["secret_access_key"]))
            if r.status_code != 200:
                raise _error(f"S3 refused the listing (HTTP {r.status_code}): {r.text[:200]}")
            root = ET.fromstring(r.content)
            for item in root.findall("s3:Contents", ns):
                key = item.findtext("s3:Key", default="", namespaces=ns)
                size = int(item.findtext("s3:Size", default="0", namespaces=ns))
                if key.endswith("/") or size == 0 or size > MAX_FILE_BYTES:
                    continue
                etag = item.findtext("s3:ETag", default="", namespaces=ns).strip('"')
                obj_url = f"{base}/{quote(key, safe='/-_.~')}"
                dl = client.get(obj_url, headers=sigv4_headers("GET", obj_url, region=region,
                                                               access_key=sec["access_key_id"],
                                                               secret_key=sec["secret_access_key"]))
                if dl.status_code != 200:
                    raise _error(f"Cannot download s3://{cfg['bucket']}/{key} (HTTP {dl.status_code})")
                count += 1
                yield _incoming(external_id=f"s3:{key}@{etag}", name=key.rsplit("/", 1)[-1], data=dl.content)
                if count >= MAX_ITEMS_PER_RUN:
                    return
            if root.findtext("s3:IsTruncated", default="false", namespaces=ns) != "true":
                return
            token = root.findtext("s3:NextContinuationToken", default=None, namespaces=ns)


# ====================================================================== Azure Blob Storage (SAS)
def fetch_azure_blob(c: Any) -> Iterator[Any]:
    from app.services.connector_service import unseal

    cfg, sec = c.config, unseal(c)
    sas = sec["sas_token"].lstrip("?")
    base = f"https://{cfg['account']}.blob.core.windows.net/{cfg['container']}"
    prefix = str(cfg.get("prefix") or "").lstrip("/")
    marker = ""
    count = 0
    with _client() as client:
        while count < MAX_ITEMS_PER_RUN:
            q = {"restype": "container", "comp": "list", "maxresults": "200", **({"prefix": prefix} if prefix else {}),
                 **({"marker": marker} if marker else {})}
            r = client.get(f"{base}?{urlencode(q)}&{sas}", headers={"x-ms-version": "2021-08-06"})
            if r.status_code != 200:
                raise _error(f"Azure Blob refused the listing (HTTP {r.status_code}): {r.text[:200]}")
            root = ET.fromstring(r.content)
            for blob in root.iter("Blob"):
                name = blob.findtext("Name", default="")
                props = blob.find("Properties")
                size = int(props.findtext("Content-Length", default="0")) if props is not None else 0
                if not name or name.endswith("/") or size == 0 or size > MAX_FILE_BYTES:
                    continue
                etag = (props.findtext("Etag", default="") if props is not None else "").strip('"')
                dl = client.get(f"{base}/{quote(name, safe='/-_.~')}?{sas}", headers={"x-ms-version": "2021-08-06"})
                if dl.status_code != 200:
                    raise _error(f"Cannot download blob {name} (HTTP {dl.status_code})")
                count += 1
                yield _incoming(external_id=f"blob:{name}@{etag}", name=name.rsplit("/", 1)[-1], data=dl.content)
                if count >= MAX_ITEMS_PER_RUN:
                    return
            marker = root.findtext("NextMarker", default="") or ""
            if not marker:
                return


# ====================================================================== Google Drive (service account)
GOOGLE_EXPORT = {  # native Google formats have no binary content: export them as PDF
    "application/vnd.google-apps.document": "application/pdf",
    "application/vnd.google-apps.spreadsheet": "application/pdf",
    "application/vnd.google-apps.presentation": "application/pdf",
}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def google_token(service_account: dict[str, Any], client: httpx.Client) -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = _b64url(json.dumps({"iss": service_account["client_email"],
                                 "scope": "https://www.googleapis.com/auth/drive.readonly",
                                 "aud": "https://oauth2.googleapis.com/token", "iat": now, "exp": now + 3600}).encode())
    try:
        key = serialization.load_pem_private_key(service_account["private_key"].encode(), password=None)
    except (ValueError, KeyError) as exc:
        raise _error("The service account private key is invalid") from exc
    signature = key.sign(f"{header}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())  # type: ignore[union-attr,call-arg]
    assertion = f"{header}.{claims}.{_b64url(signature)}"
    r = client.post("https://oauth2.googleapis.com/token",
                    data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
    if r.status_code != 200:
        raise _error(f"Google refused the service account (HTTP {r.status_code})")
    return r.json()["access_token"]


def fetch_google_drive(c: Any) -> Iterator[Any]:
    from app.services.connector_service import unseal

    cfg, sec = c.config, unseal(c)
    try:
        account = json.loads(sec["service_account_json"])
    except (ValueError, TypeError) as exc:
        raise _error("The service account JSON key is not valid JSON") from exc
    folder = str(cfg["folder_id"]).replace("'", "")
    api = "https://www.googleapis.com/drive/v3/files"
    with _client() as client:
        headers = {"Authorization": f"Bearer {google_token(account, client)}"}
        page: str | None = None
        count = 0
        while count < MAX_ITEMS_PER_RUN:
            params = {"q": f"'{folder}' in parents and trashed = false and mimeType != 'application/vnd.google-apps.folder'",
                      "fields": "nextPageToken, files(id, name, mimeType, md5Checksum, modifiedTime, size)",
                      "pageSize": "100", "supportsAllDrives": "true", "includeItemsFromAllDrives": "true",
                      **({"pageToken": page} if page else {})}
            r = client.get(api, params=params, headers=headers)
            if r.status_code != 200:
                raise _error(f"Google Drive refused the listing (HTTP {r.status_code}): {r.text[:200]}")
            body = r.json()
            for f in body.get("files", []):
                mime = f.get("mimeType", "")
                if int(f.get("size") or 0) > MAX_FILE_BYTES:
                    continue
                if mime in GOOGLE_EXPORT:
                    dl = client.get(f"{api}/{f['id']}/export", params={"mimeType": GOOGLE_EXPORT[mime]}, headers=headers)
                    name = f"{f['name']}.pdf"
                elif mime.startswith("application/vnd.google-apps."):
                    continue  # forms, shortcuts, maps…: nothing to import
                else:
                    dl = client.get(f"{api}/{f['id']}", params={"alt": "media", "supportsAllDrives": "true"}, headers=headers)
                    name = f["name"]
                if dl.status_code != 200:
                    raise _error(f"Cannot download {f.get('name')} (HTTP {dl.status_code})")
                version = f.get("md5Checksum") or f.get("modifiedTime", "")
                count += 1
                yield _incoming(external_id=f"gdrive:{f['id']}@{version}", name=name, data=dl.content)
                if count >= MAX_ITEMS_PER_RUN:
                    return
            page = body.get("nextPageToken")
            if not page:
                return


# ====================================================================== SFTP
def host_key_fingerprint(key_bytes: bytes) -> str:
    """OpenSSH-style fingerprint: ``SHA256:<base64 without padding>``."""
    return "SHA256:" + base64.b64encode(hashlib.sha256(key_bytes).digest()).decode().rstrip("=")


def _paramiko_session(cfg: dict[str, Any], sec: dict[str, Any]):  # type: ignore[no-untyped-def]
    import io

    import paramiko

    sock = paramiko.Transport((cfg["host"], int(cfg.get("port") or 22)))
    try:
        sock.start_client(timeout=30)
        server_key = sock.get_remote_server_key()
        if host_key_fingerprint(server_key.asbytes()) != cfg["host_key_fingerprint"].strip():
            raise _error("The SFTP server key does not match the configured fingerprint — connection refused")
        if sec.get("private_key"):
            pkey = None
            for kind in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
                try:
                    pkey = kind.from_private_key(io.StringIO(sec["private_key"]), password=sec.get("passphrase") or None)
                    break
                except paramiko.SSHException:
                    continue
            if pkey is None:
                raise _error("The SFTP private key could not be read")
            sock.auth_publickey(cfg["username"], pkey)
        else:
            sock.auth_password(cfg["username"], sec["password"])
        return sock, paramiko.SFTPClient.from_transport(sock)
    except Exception:
        sock.close()
        raise


def fetch_sftp(c: Any) -> Iterator[Any]:
    import stat as stat_mod

    from app.services.connector_service import unseal

    cfg, sec = c.config, unseal(c)
    transport, sftp = (sftp_factory or _paramiko_session)(cfg, sec)
    remote = str(cfg.get("path") or ".").rstrip("/") or "/"
    processed = str(cfg.get("move_to") or "").rstrip("/")
    try:
        count = 0
        for entry in sorted(sftp.listdir_attr(remote), key=lambda e: e.filename):
            if count >= MAX_ITEMS_PER_RUN:
                break
            if entry.filename.startswith(".") or not stat_mod.S_ISREG(entry.st_mode or 0):
                continue
            if not entry.st_size or entry.st_size > MAX_FILE_BYTES:
                continue
            path = f"{remote}/{entry.filename}"
            with sftp.open(path, "rb") as fh:
                data = fh.read()

            def move(p: str = path, name: str = entry.filename) -> None:
                if processed:
                    sftp.rename(p, f"{processed}/{name}")

            count += 1
            yield _incoming(external_id=f"sftp:{path}:{entry.st_size}:{int(entry.st_mtime or 0)}",
                            name=entry.filename, data=data, finalize=move if processed else None)
    finally:
        sftp.close()
        transport.close()
