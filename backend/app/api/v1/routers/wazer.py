"""Wazer, the audit agent: anomalies on the documents and work the signed-in person can see."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.rate_limit import hit
from app.database.session import get_db
from app.security import doc_access
from app.security.context import Principal, require
from app.services import wazer_service

router = APIRouter(prefix="/wazer", tags=["Wazer"])


@router.post("/audit")
def run_audit(ai: bool = True, p: Principal = Depends(require("document:read")),
              db: Session = Depends(get_db, scope="function")) -> dict:
    """Run an audit now (a few per minute at most); the AI summary is added when a provider is available."""
    hit(f"wazer:{p.user.id}", 6, window_seconds=60)
    result = wazer_service.audit(db, p.tenant_id, p.user.id, doc_access.condition(db), ai=ai)
    p.audit(db, "wazer.audit", resource_type="tenant", details={"findings": len(result["findings"]), "score": result["score"]})
    return result


@router.get("/summary")
def summary(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict:
    """Light version for the floating icon badge: counts by severity, no AI."""
    r = wazer_service.audit(db, p.tenant_id, p.user.id, doc_access.condition(db), ai=False)
    by = {"high": 0, "medium": 0, "low": 0}
    for f in r["findings"]:
        by[f["severity"]] += 1
    return {"score": r["score"], "by_severity": by, "total": len(r["findings"])}
