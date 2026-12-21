"""Pilot: packs, extra licences, modules per tenant, user access & password resets, connectors for tenants."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.conftest import PASSWORD, auth, login


def add_user(client: TestClient, admin: str, email: str) -> str:
    r = client.post("/api/v1/users", headers=auth(admin), json={"email": email, "full_name": "U", "password": PASSWORD,
                                                                 "role_codes": ["standard_user"]})
    assert r.status_code == 201, r.text
    return r.json()["user"]["id"]


def test_pack_and_extra_licences(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, tid = auth(root_token), two_tenants["a"]["id"]
    pack = client.post("/api/v1/platform/plans", headers=root, json={
        "code": "pme", "name": "PME", "max_users": 2, "max_storage_gb": 5, "monthly_ai_credits": 500,
        "modules": ["ged", "ocr", "sharing"]})
    assert pack.status_code == 201, pack.text
    assert client.post("/api/v1/platform/plans", headers=root, json={**pack.json(), "max_storage_gb": 5,
                                                                    "modules": ["nope"]}).status_code in (409, 422)
    lic = client.put(f"/api/v1/platform/tenants/{tid}/plan", headers=root, json={"plan_code": "pme"}).json()
    users = next(m for m in lic["metrics"] if m["metric"] == "users")
    assert lic["plan"]["code"] == "pme" and users["limit"] == 2 and users["used"] == 1

    admin = two_tenants["token_a"]
    add_user(client, admin, "u1@acme.example.com")
    r = client.post("/api/v1/users", headers=auth(admin), json={"email": "u2@acme.example.com", "full_name": "U2",
                                                                 "password": PASSWORD, "role_codes": ["standard_user"]})
    assert r.status_code == 402  # seat limit of the pack reached
    lic = client.post(f"/api/v1/platform/tenants/{tid}/licenses", headers=root,
                      json={"metric": "users", "quantity": 3, "reason": "Renfort saisonnier"}).json()
    users = next(m for m in lic["metrics"] if m["metric"] == "users")
    assert users["included"] == 2 and users["extra"] == 3 and users["limit"] == 5
    assert add_user(client, admin, "u2@acme.example.com")
    grant_id = lic["grants"][0]["id"]
    lic = client.post(f"/api/v1/platform/tenants/{tid}/licenses/{grant_id}/revoke", headers=root).json()
    assert next(m for m in lic["metrics"] if m["metric"] == "users")["limit"] == 2
    assert client.post(f"/api/v1/platform/tenants/{tid}/licenses", headers=root,
                       json={"metric": "unicorns", "quantity": 1}).status_code == 422
    # tenant admins cannot touch licences
    assert client.post(f"/api/v1/platform/tenants/{tid}/licenses", headers=auth(admin),
                       json={"metric": "users", "quantity": 100}).status_code == 403


def test_modules_per_tenant_gate_features(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, tid, admin = auth(root_token), two_tenants["a"]["id"], two_tenants["token_a"]
    mods = client.get(f"/api/v1/platform/tenants/{tid}/modules", headers=root).json()
    assert mods["workflows"] and mods["connector.imap"] and mods["lina"]  # inherited from the pack families
    off = client.put(f"/api/v1/platform/tenants/{tid}/modules", headers=root,
                     json={"modules": {"workflows": False, "connector.imap": False, "sharing": False}}).json()
    assert off["workflows"] is False and off["connector.sharepoint"] is True and off["connector.imap"] is False
    assert client.get("/api/v1/tenant/features", headers=auth(admin)).json()["modules"]["workflows"] is False
    r = client.post("/api/v1/workflows/definitions", headers=auth(admin), json={"name": "X", "steps": [
        {"name": "A", "assignee": {"kind": "user", "id": two_tenants["a"]["id"]}}]})
    assert r.status_code == 403 and r.json()["error"]["code"] == "module_disabled"
    r = client.post("/api/v1/integrations/connectors", headers=auth(admin), json={
        "name": "Mails", "kind": "imap", "secrets": {"password": "x"}, "config": {"host": "h", "username": "u"}})
    assert r.status_code == 403
    doc = client.post("/api/v1/documents", headers=auth(admin), files={"file": ("a.txt", b"texte", "text/plain")}).json()
    assert client.post("/api/v1/shares", headers=auth(admin), json={
        "recipient_email": "x@y.example.org", "document_ids": [doc["id"]]}).status_code == 403
    # the other tenant is not affected
    assert client.get("/api/v1/tenant/features", headers=auth(two_tenants["token_b"])).json()["modules"]["workflows"]
    assert client.put(f"/api/v1/platform/tenants/{tid}/modules", headers=root,
                      json={"modules": {"teleportation": True}}).status_code == 422


def test_pilot_and_admin_manage_access(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, tid, admin = auth(root_token), two_tenants["a"]["id"], two_tenants["token_a"]
    uid = add_user(client, admin, "marc@acme.example.com")
    login(client, "marc@acme.example.com")
    listing = client.get(f"/api/v1/platform/tenants/{tid}/users", headers=root).json()
    assert {u["email"] for u in listing} >= {"admin@acme.example.com", "marc@acme.example.com"}

    r = client.post(f"/api/v1/platform/tenants/{tid}/users/{uid}/reset-password", headers=root, json={})
    temp = r.json()["temporary_password"]
    assert r.status_code == 200 and len(temp) == 16
    assert client.post("/api/v1/auth/login", json={"email": "marc@acme.example.com", "password": PASSWORD}).status_code == 401
    session = login(client, "marc@acme.example.com", temp)
    me = client.get("/api/v1/auth/me", headers=auth(session["access_token"])).json()
    assert me["must_change_password"] is True
    client.post("/api/v1/auth/change-password", headers=auth(session["access_token"]),
                json={"current_password": temp, "new_password": "N0uveau-Mot-de-passe!"})
    session = login(client, "marc@acme.example.com", "N0uveau-Mot-de-passe!")
    assert client.get("/api/v1/auth/me", headers=auth(session["access_token"])).json()["must_change_password"] is False

    # the tenant administrator can reset too
    r = client.post(f"/api/v1/users/{uid}/reset-password", headers=auth(admin))
    assert r.status_code == 200 and r.json()["temporary_password"]
    # Pilot disables the account: login refused
    client.put(f"/api/v1/platform/tenants/{tid}/users/{uid}/access", headers=root, json={"status": "disabled"})
    assert client.post("/api/v1/auth/login", json={"email": "marc@acme.example.com",
                                                   "password": r.json()["temporary_password"]}).status_code in (401, 403)
    # tenant admins of another tenant cannot reset this user
    assert client.post(f"/api/v1/users/{uid}/reset-password", headers=auth(two_tenants["token_b"])).status_code == 404


def test_pilot_configures_connectors_for_all_tenants(client: TestClient, root_token: str, two_tenants: dict,
                                                     tmp_path: Path, monkeypatch) -> None:
    root = auth(root_token)
    monkeypatch.setattr(get_settings(), "connector_folder_root", str(tmp_path))
    (tmp_path / "depot").mkdir()
    r = client.post("/api/v1/platform/connectors", headers=root, json={
        "all_tenants": True, "name": "Dépôt scanner", "kind": "watched_folder", "config": {"path": str(tmp_path / "depot")}})
    assert r.status_code == 201, r.text
    assert len(r.json()["created"]) == 2
    for token in (two_tenants["token_a"], two_tenants["token_b"]):
        names = [c["name"] for c in client.get("/api/v1/integrations/connectors", headers=auth(token)).json()]
        assert names == ["Dépôt scanner"]
    tid = two_tenants["a"]["id"]
    only = client.post("/api/v1/platform/connectors", headers=root, json={
        "tenant_ids": [tid], "name": "Factures", "kind": "imap", "secrets": {"password": "p"},
        "config": {"host": "imap.example.com", "username": "factures"}})
    assert [c["tenant_id"] for c in only.json()["created"]] == [tid]
    listed = client.get(f"/api/v1/platform/tenants/{tid}/connectors", headers=root).json()
    assert {c["kind"] for c in listed} == {"watched_folder", "imap"}
    assert all("password" not in str(c["config"]) for c in listed)
    assert client.post("/api/v1/platform/connectors", headers=auth(two_tenants["token_a"]), json={
        "all_tenants": True, "name": "x", "kind": "watched_folder", "config": {"path": str(tmp_path)}}).status_code == 403


def test_pilot_creates_and_promotes_tenant_admins(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, tid = auth(root_token), two_tenants["a"]["id"]
    # New admin with an invitation link (no SMTP in tests → link returned to the Pilot).
    r = client.post(f"/api/v1/platform/tenants/{tid}/admins", headers=root,
                    json={"email": "Nouvel.Admin@acme.example.com", "full_name": "Nouvel Admin"})
    assert r.status_code == 201, r.text
    assert r.json()["created"] and r.json()["invitation_link"]
    # New admin with a temporary password → can sign in, must change it.
    r = client.post(f"/api/v1/platform/tenants/{tid}/admins", headers=root, json={
        "email": "tmp.admin@acme.example.com", "full_name": "Tmp", "temporary_password": "Temp-Pass-2026!x"})
    assert r.status_code == 201 and r.json()["must_change_password"]
    s = client.post("/api/v1/auth/login", json={"email": "tmp.admin@acme.example.com", "password": "Temp-Pass-2026!x"})
    assert s.status_code == 200 and "user:administer" in s.json()["permissions"]
    # Promote an existing member, then withdraw the role.
    uid = add_user(client, two_tenants["token_a"], "promu@acme.example.com")
    r = client.post(f"/api/v1/platform/tenants/{tid}/admins", headers=root,
                    json={"email": "promu@acme.example.com", "full_name": "Promu"})
    assert r.status_code == 201 and r.json()["promoted"]
    assert client.post(f"/api/v1/platform/tenants/{tid}/admins", headers=root,
                       json={"email": "promu@acme.example.com", "full_name": "P"}).json()["error"]["code"] == "already_admin"
    rows = {u["email"]: u for u in client.get(f"/api/v1/platform/tenants/{tid}/users", headers=root).json()}
    assert rows["promu@acme.example.com"]["is_tenant_admin"] and rows["nouvel.admin@acme.example.com"]["is_tenant_admin"]
    r = client.delete(f"/api/v1/platform/tenants/{tid}/admins/{uid}", headers=root)
    assert r.status_code == 200 and "tenant_admin" not in r.json()["roles"]
    # Tenant admins cannot use the Pilot route; audit is visible in the organisation.
    assert client.post(f"/api/v1/platform/tenants/{tid}/admins", headers=auth(two_tenants["token_a"]),
                       json={"email": "x@acme.example.com", "full_name": "X"}).status_code == 403
    audit = client.get("/api/v1/audit?action=platform.tenant_admin_added", headers=auth(two_tenants["token_a"])).json()
    assert len(audit["items"] if isinstance(audit, dict) else audit) == 3


def test_pilot_creates_many_users_at_once(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, tid = auth(root_token), two_tenants["a"]["id"]
    roles = {r["code"] for r in client.get(f"/api/v1/platform/tenants/{tid}/roles", headers=root).json()}
    assert {"tenant_admin", "standard_user", "read_only"} <= roles
    add_user(client, two_tenants["token_a"], "deja@acme.example.com")
    r = client.post(f"/api/v1/platform/tenants/{tid}/users/bulk", headers=root, json={"users": [
        {"email": "u1@acme.example.com", "full_name": "Un", "role_code": "standard_user", "job_title": "Comptable"},
        {"email": "u2@acme.example.com", "full_name": "Deux", "role_code": "read_only"},
        {"email": "boss@acme.example.com", "full_name": "Boss", "role_code": "tenant_admin"},
        {"email": "deja@acme.example.com", "full_name": "Déjà", "role_code": "standard_user"},
        {"email": "u1@acme.example.com", "full_name": "Doublon"},
        {"email": "x@acme.example.com", "full_name": "Rôle inconnu", "role_code": "nope"},
    ], "temporary_password": "Bulk-Temp-2026!x"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["created"] == 3 and out["errors"] == 3
    by = {x["email"]: x for x in out["results"]}
    assert by["deja@acme.example.com"]["code"] == "already_member" and by["x@acme.example.com"]["status"] == "error"
    s = client.post("/api/v1/auth/login", json={"email": "boss@acme.example.com", "password": "Bulk-Temp-2026!x"}).json()
    assert s["user"]["must_change_password"] and "user:administer" in s["permissions"]
    rows = {u["email"]: u for u in client.get(f"/api/v1/platform/tenants/{tid}/users", headers=root).json()}
    assert rows["u1@acme.example.com"]["job_title"] == "Comptable" and rows["boss@acme.example.com"]["is_tenant_admin"]
    assert "x@acme.example.com" not in rows
    # Without a temporary password: invitation links.
    r = client.post(f"/api/v1/platform/tenants/{tid}/users/bulk", headers=root,
                    json={"users": [{"email": "inv@acme.example.com", "full_name": "Invité"}]}).json()
    assert r["results"][0]["invitation_link"]
    assert client.post(f"/api/v1/platform/tenants/{tid}/users/bulk", headers=auth(two_tenants["token_a"]),
                       json={"users": [{"email": "z@acme.example.com", "full_name": "Z"}]}).status_code == 403


def test_pilot_activates_sectors_with_default_and_extra_socles(client: TestClient, root_token: str, two_tenants: dict) -> None:
    root, tid = auth(root_token), two_tenants["a"]["id"]
    cat = {c["code"]: c for c in client.get("/api/v1/platform/socles", headers=root).json()}
    assert cat["ged-generique"]["is_base"] and cat["cabinet-comptable"]["dependencies"] == ["ged-generique", "administration-finance-pme"]

    # Sector 1: accounting firm → default socle pulls its dependencies, plus an additional HR socle.
    r = client.post(f"/api/v1/platform/tenants/{tid}/sectors", headers=root, json={
        "service_code": "compta", "service_name": "Comptabilité", "socles": ["cabinet-comptable", "rh-paie-formation"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["ok"] and out["service"]["code"] == "COMPTA" and out["service"]["created"], out
    assert [s["socle"] for s in out["steps"]] == ["ged-generique", "administration-finance-pme", "cabinet-comptable", "rh-paie-formation"]
    assert {s["status"] for s in out["steps"]} <= {"completed", "completed_with_warnings"}

    # Sector 2 in the same organisation: the base socle is shared, not installed twice.
    r = client.post(f"/api/v1/platform/tenants/{tid}/sectors", headers=root, json={
        "service_code": "TRANSPORT", "service_name": "Transit", "socles": ["transit-transport"]}).json()
    assert r["ok"], r
    steps = {s["socle"]: s for s in r["steps"]}
    assert steps["ged-generique"]["status"] == "shared" and steps["ged-generique"]["from_service"] == "Comptabilité"
    assert steps["transit-transport"]["status"] in ("completed", "completed_with_warnings")

    # Re-running is harmless (idempotent).
    again = client.post(f"/api/v1/platform/tenants/{tid}/sectors", headers=root, json={
        "service_code": "COMPTA", "service_name": "Comptabilité", "socles": ["cabinet-comptable"]}).json()
    assert again["ok"] and not again["service"]["created"] and {s["status"] for s in again["steps"]} == {"already_installed"}

    view = {s["code"]: s for s in client.get(f"/api/v1/platform/tenants/{tid}/sectors", headers=root).json()}
    assert {x["code"] for x in view["COMPTA"]["socles"]} == {"ged-generique", "administration-finance-pme", "cabinet-comptable", "rh-paie-formation"}
    assert view["TRANSPORT"]["shared_resources"] > 0
    assert client.post(f"/api/v1/platform/tenants/{tid}/sectors", headers=root, json={
        "service_code": "X1", "service_name": "X", "socles": ["inconnu"]}).json()["error"]["code"] == "unknown_socle"
    assert client.post(f"/api/v1/platform/tenants/{tid}/sectors", headers=auth(two_tenants["token_a"]), json={
        "service_code": "X2", "service_name": "X", "socles": ["ged-generique"]}).status_code == 403


def test_sector_overlapping_codes_are_shared(client: TestClient, root_token: str, two_tenants: dict) -> None:
    """Finance (owns "customer") then Transport (also uses "customer"): shared instead of a blocking conflict."""
    root, tid = auth(root_token), two_tenants["b"]["id"]
    a = client.post(f"/api/v1/platform/tenants/{tid}/sectors", headers=root, json={
        "service_code": "FIN", "service_name": "Finance", "socles": ["administration-finance-pme"]}).json()
    assert a["ok"], a
    b = client.post(f"/api/v1/platform/tenants/{tid}/sectors", headers=root, json={
        "service_code": "TRP", "service_name": "Transport", "socles": ["transit-transport", "rh-paie-formation"]}).json()
    assert b["ok"], b
