"""Tenant admin user management: Excel import (template, detection of existing users and role changes, background
progress), sessions, account lock-out and unlock, per-user module licences."""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from tests.conftest import PASSWORD, auth, login
from tests.test_pilot import add_user


def _xlsx(rows: list[list[str]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Utilisateurs"
    ws.append(["Nom de l'utilisateur", "E-mail", "Fonction", "Rôle"])
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_excel_import_creates_updates_and_reports_progress(client: TestClient, two_tenants: dict) -> None:
    a = auth(two_tenants["token_a"])
    t = client.get("/api/v1/users/import/template", headers=a)
    assert t.status_code == 200 and t.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(t.content))
    assert [c.value for c in wb["Utilisateurs"][1]] == ["Nom de l'utilisateur", "E-mail", "Fonction", "Rôle"]
    role_names = [r[0].value for r in wb["Rôles"].iter_rows(min_row=2)]
    assert role_names

    add_user(client, two_tenants["token_a"], "deja@acme.example.com")  # standard user already in the organisation
    data = _xlsx([
        ["Léa Durand", "lea@acme.example.com", "Comptable", "Utilisateur standard"],
        ["Déjà Là", "deja@acme.example.com", "", ""],                               # unchanged
        ["Déjà Là", "DEJA2@acme.example.com", "Juriste", "standard_user"],
        ["Sans Mail", "pas-un-email", "", ""],
        ["Rôle Faux", "faux@acme.example.com", "", "Astronaute"],
    ])
    r = client.post("/api/v1/users/import", headers=a, files={"file": ("liste.xlsx", data, "application/vnd.ms-excel")},
                    data={"send_invitations": "true"})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["status"] == "pending_review" and job["total"] == 5
    assert job["planned"] == {"create": 2, "update": 0, "unchanged": 1, "error": 2}
    plan = {x["email"]: x for x in job["plan"]}
    assert plan["deja@acme.example.com"]["action"] == "unchanged" and plan["pas-un-email"]["message"] == "Adresse e-mail invalide"
    # Nothing is written before the administrator confirms.
    assert "lea@acme.example.com" not in {m["user"]["email"] for m in client.get("/api/v1/users", headers=a).json()}
    r = client.post(f"/api/v1/users/import/jobs/{job['id']}/confirm", headers=a)
    assert r.status_code == 202
    assert client.post(f"/api/v1/users/import/jobs/{job['id']}/confirm", headers=a).json()["error"]["code"] == "import_not_pending"
    done = client.get(f"/api/v1/users/import/jobs/{job['id']}", headers=a).json()  # TestClient ran the background task
    assert done["status"] == "done" and done["processed"] == 5 and done["percent"] == 100
    assert (done["created"], done["skipped"], done["failed"]) == (2, 1, 2)
    by_mail = {x["email"]: x for x in done["results"]}
    assert by_mail["pas-un-email"]["message"] == "Adresse e-mail invalide" and by_mail["faux@acme.example.com"]["message"] == "Rôle inconnu"
    members = {m["user"]["email"]: m for m in client.get("/api/v1/users", headers=a).json()}
    assert members["lea@acme.example.com"]["job_title"] == "Comptable" and members["lea@acme.example.com"]["status"] == "invited"

    # Re-import with a changed role and function: detected beforehand, then applied.
    admin_label = "Tenant Admin"
    assert admin_label in role_names
    r = client.post("/api/v1/users/import", headers=a, files={"file": ("v2.xlsx", _xlsx([["Léa Durand", "lea@acme.example.com", "Cheffe comptable", admin_label]]), "x")})
    job2 = r.json()
    assert job2["planned"]["update"] == 1 and "Rôle" in job2["plan"][0]["changes"][0]
    client.post(f"/api/v1/users/import/jobs/{job2['id']}/confirm", headers=a)
    done2 = client.get(f"/api/v1/users/import/jobs/{job2['id']}", headers=a).json()
    assert done2["updated"] == 1 and "Rôle" in done2["results"][0]["message"] and "Fonction" in done2["results"][0]["message"]
    lea = next(m for m in client.get("/api/v1/users", headers=a).json() if m["user"]["email"] == "lea@acme.example.com")
    assert lea["job_title"] == "Cheffe comptable" and [x["code"] for x in lea["roles"]] == ["tenant_admin"]
    assert len(client.get("/api/v1/users/import/jobs", headers=a).json()) >= 2
    # The importer cannot change their own role through a file.
    own = client.post("/api/v1/users/import", headers=a, files={"file": ("own.xlsx", _xlsx([["Admin", "admin@acme.example.com", "", "Standard User"]]), "x")}).json()
    assert own["planned"]["error"] == 1 and own["plan"][0]["message"].startswith("Votre propre rôle")
    # An analysed import can be cancelled instead.
    j3 = client.post("/api/v1/users/import", headers=a, files={"file": ("v3.csv", "Nom;E-mail;Fonction;Rôle\nZoé;zoe@acme.example.com;;Utilisateur\n".encode(), "text/csv")}).json()
    assert j3["planned"]["create"] == 1 and j3["plan"][0]["role"] == "Utilisateur"
    assert client.post(f"/api/v1/users/import/jobs/{j3['id']}/cancel", headers=a).json()["status"] == "cancelled"
    # A wrong file is refused at once.
    bad = client.post("/api/v1/users/import", headers=a, files={"file": ("x.xlsx", _xlsx([]), "x")})
    assert bad.json()["error"]["code"] == "empty_file"


def test_lockout_unlock_and_sessions(client: TestClient, two_tenants: dict) -> None:
    a = auth(two_tenants["token_a"])
    uid = add_user(client, two_tenants["token_a"], "bob@acme.example.com")
    login(client, "bob@acme.example.com")
    login(client, "bob@acme.example.com")
    sess = client.get(f"/api/v1/users/{uid}/sessions", headers=a).json()
    assert len(sess) == 2
    assert next(m for m in client.get("/api/v1/users", headers=a).json() if m["user"]["id"] == uid)["active_sessions"] == 2
    assert client.delete(f"/api/v1/users/{uid}/sessions/{sess[0]['id']}", headers=a).json()["revoked"] == 1
    assert client.delete(f"/api/v1/users/{uid}/sessions", headers=a).json()["revoked"] == 1

    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": "bob@acme.example.com", "password": "wrong-password-1"})
    r = client.post("/api/v1/auth/login", json={"email": "bob@acme.example.com", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_locked"
    assert next(m for m in client.get("/api/v1/users", headers=a).json() if m["user"]["id"] == uid)["locked_until"]
    assert client.post(f"/api/v1/users/{uid}/unlock", headers=a).json()["unlocked"] is True
    assert login(client, "bob@acme.example.com")["user"]["email"] == "bob@acme.example.com"


def test_per_user_licences(client: TestClient, root_token: str, two_tenants: dict) -> None:
    import uuid
    from datetime import date, timedelta

    from app.database.session import session_scope
    from app.models import BillingEntry, LicenceRequest, ModulePrice

    a, tid = auth(two_tenants["token_a"]), uuid.UUID(two_tenants["a"]["id"])
    uid = add_user(client, two_tenants["token_a"], "carla@acme.example.com")
    admin_id = login(client, "admin@acme.example.com")["user"]["id"]
    with session_scope(bypass_rls=True) as db:
        db.add(ModulePrice(module="reporting", billing_mode="per_user", unit_price_cents=6000, currency="EUR", is_active=True))
        req = LicenceRequest(tenant_id=tid, requested_by=uuid.UUID(admin_id), module="reporting", quantity=1, billing_mode="per_user",
                             unit_price_cents=6000, annual_amount_cents=6000, currency="EUR", status="approved")
        db.add(req)
        db.flush()
        db.add(BillingEntry(tenant_id=tid, request_id=req.id, module="reporting", description="Reporting", quantity=1,
                            unit_price_cents=6000, amount_cents=6000, currency="EUR", period_start=date.today(),
                            period_end=date.today() + timedelta(days=364)))
    seats = {s["module"]: s for s in client.get("/api/v1/licences/seats", headers=a).json()}
    assert seats["reporting"]["purchased"] == 1 and seats["reporting"]["assigned"] == 0
    # Without a seat, Carla can no longer use the module; the admin assigns the only seat to her.
    carla = auth(login(client, "carla@acme.example.com")["access_token"])
    assert client.get("/api/v1/reports", headers=carla).json()["error"]["code"] == "module_licence_required"
    assert client.put(f"/api/v1/users/{uid}/licences", headers=a, json={"modules": ["reporting"]}).json()["licences"] == ["reporting"]
    assert client.get("/api/v1/reports", headers=carla).status_code == 200
    # No seat left for anyone else; unknown modules refused.
    other = add_user(client, two_tenants["token_a"], "dan@acme.example.com")
    assert client.put(f"/api/v1/users/{other}/licences", headers=a, json={"modules": ["reporting"]}).json()["error"]["code"] == "no_seat_left"
    assert client.put(f"/api/v1/users/{other}/licences", headers=a, json={"modules": ["ocr"]}).json()["error"]["code"] == "module_not_per_user"
    assert next(m for m in client.get("/api/v1/users", headers=a).json() if m["user"]["id"] == uid)["licences"] == ["reporting"]
