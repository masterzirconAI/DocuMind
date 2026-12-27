"""Public side of external assignments: the person outside the platform opens their personal link, reads the documents,
comments and answers. Every access is logged on the assignment (time, action, IP)."""
from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.errors import Forbidden
from app.core.rate_limit import hit
from app.database.session import session_scope
from app.models import Assignment, StepStatus
from app.services import document_service
from app.services import external_assignment as ext
from app.storage.providers import get_storage

router = APIRouter(prefix="/public/assignments", tags=["Public"])


def _ip(request: Request) -> str | None:
    for h in ("x-vercel-forwarded-for", "x-real-ip", "x-forwarded-for"):
        v = request.headers.get(h)
        if v:
            return v.split(",")[0].strip()[:64]
    return request.client.host if request.client else None


def _tenant_of(token: str, request: Request) -> tuple[uuid.UUID, uuid.UUID]:
    hit(f"ext-assign-ip:{_ip(request)}", 120, 60)
    with session_scope(bypass_rls=True) as db:
        a = ext.resolve(db, token)
        return a.tenant_id, a.id


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approved|rejected|commented|acknowledged)$")
    comment: str | None = Field(default=None, max_length=4000)


@router.get("/{token}")
def open_assignment(token: str, request: Request) -> dict[str, Any]:
    tid, aid = _tenant_of(token, request)
    with session_scope(tenant_id=tid) as db:
        a = db.get(Assignment, aid)
        return ext.view(db, a, _ip(request))


@router.post("/{token}/comments")
def add_comment(token: str, body: CommentIn, request: Request) -> dict[str, Any]:
    tid, aid = _tenant_of(token, request)
    hit(f"ext-assign-comment:{aid}", 30, 3600)
    with session_scope(tenant_id=tid) as db:
        a = db.get(Assignment, aid)
        return ext.comment(db, a, body.text, _ip(request))


@router.post("/{token}/decision")
def decide(token: str, body: DecisionIn, request: Request) -> dict[str, Any]:
    tid, aid = _tenant_of(token, request)
    with session_scope(tenant_id=tid) as db:
        a = db.get(Assignment, aid)
        out = ext.decide(db, a, body.decision, body.comment, _ip(request))
        from app.services.audit_service import record

        for did in a.document_ids:
            record(db, tenant_id=tid, actor_user_id=None, actor_email=f"externe:{a.ai_result['external']['email']}", action="assignment.external_decided",
                   resource_type="document", resource_id=did, details={"assignment": str(a.id), **out}, ip_address=_ip(request))
        return out


@router.get("/{token}/documents/{document_id}/file")
def file(token: str, document_id: uuid.UUID, request: Request, download: bool = False) -> StreamingResponse:
    from app.services import protection_service

    tid, aid = _tenant_of(token, request)
    ip = _ip(request)
    with session_scope(tenant_id=tid) as db:
        a = db.get(Assignment, aid)
        doc = ext.document_for(db, a, document_id)
        if doc.scan_status == StepStatus.failed:
            raise Forbidden("Ce fichier a été mis en quarantaine par l'antivirus", code="quarantined")
        v = document_service.get_version(db, tid, doc.id, doc.current_version)
        rule = protection_service.rule_for(db, tid, doc.document_type_id)
        code = protection_service.new_code() if rule else None
        ext._log(a, "download" if download else "view", ip, {"document_id": str(doc.id)})
        if code is not None:
            from app.services.audit_service import record

            record(db, tenant_id=tid, actor_user_id=None, actor_email=f"externe:{a.ai_result['external']['email']}", action="document.shared_copy",
                   resource_type="document", resource_id=str(doc.id), details={"protected": True, "fingerprint": f"{code:012x}", "assignment": str(a.id)},
                   ip_address=ip)
        provider, path, mime, name, size = doc.storage_provider, v.storage_path, v.mime_type, v.file_name, v.file_size
    disposition = "attachment" if download else "inline"
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store", "X-Robots-Tag": "noindex"}
    if rule and code is not None and (mime == "application/pdf" or mime.startswith("image/")):
        data = protection_service.protect(b"".join(get_storage(provider).iter_chunks(path)), mime, rule, code)
        return StreamingResponse(iter([data]), media_type="application/pdf", headers={
            **headers, "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(name.rsplit('.', 1)[0] + '.pdf')}",
            "Content-Length": str(len(data)), "X-Document-Protected": "1"})
    return StreamingResponse(get_storage(provider).iter_chunks(path), media_type=mime, headers={
        **headers, "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(name)}", "Content-Length": str(size)})
