from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.security.crypto import decode_access_token
from tests.conftest import auth
from tests.test_documents import text_pdf


def test_my_space_groups_documents_by_department_type_year_month(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    me = str(decode_access_token(two_tenants["token_a"]).user_id)
    sid = client.post("/api/v1/services", headers=h, json={"code": "rh", "name": "Ressources humaines"}).json()["id"]
    client.put(f"/api/v1/services/{sid}/members", headers=h, json={"user_ids": [me]})
    in_hr = client.post("/api/v1/documents", headers={**h, "X-Service-Id": sid},
                        files={"file": ("paie.pdf", text_pdf(["Bulletin de paie"]), "application/pdf")})
    assert in_hr.status_code in (200, 201), in_hr.text
    general = client.post("/api/v1/documents", headers=h, files={"file": ("note.pdf", text_pdf(["Note"]), "application/pdf")}).json()

    space = client.get("/api/v1/me/space", headers=h).json()
    assert [d["name"] for d in space["departments"]] == ["Ressources humaines"]
    hr = space["tree"][0]
    assert hr["name"] == "Ressources humaines" and hr["mine"] and hr["count"] == 1  # my departments first
    today = datetime.now(UTC).date()
    ty = hr["types"][0]
    assert ty["years"][0]["year"] == today.year and ty["years"][0]["months"][0] == {"month": today.month, "count": 1}

    docs = client.get("/api/v1/me/space/documents", headers=h,
                      params={"service": sid, "type": ty["id"], "year": today.year, "month": today.month}).json()
    assert [d["id"] for d in docs] == [in_hr.json()["id"]] and docs[0]["period"] == today.isoformat()
    other = next(d for d in space["tree"] if d["id"] == "none")
    assert not other["mine"] and other["count"] >= 1
    assert general["id"] in [d["id"] for d in client.get("/api/v1/me/space/documents", headers=h,
                                                          params={"service": "none", "type": other["types"][0]["id"]}).json()]
    # another organisation sees none of it
    hb = auth(two_tenants["token_b"])
    assert all(d["count"] == 0 or d["id"] != sid for d in client.get("/api/v1/me/space", headers=hb).json()["tree"])
