"""« Mon espace » — each person's departments and their documents by department, type, year and month."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.security.context import Principal, require
from app.services import my_space_service

router = APIRouter(prefix="/me/space", tags=["My space"])


@router.get("")
def my_space(p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    return my_space_service.overview(db, p.tenant_id, p.user.id)


@router.get("/documents")
def my_space_documents(service: str = Query(max_length=40), doc_type: str = Query(alias="type", max_length=40),
                       year: int | None = Query(default=None, ge=1900, le=2200), month: int | None = Query(default=None, ge=1, le=12),
                       p: Principal = Depends(require("document:read")), db: Session = Depends(get_db, scope="function")) -> list[dict[str, Any]]:
    return my_space_service.documents(db, p.tenant_id, service=service, doc_type=doc_type, year=year, month=month)
