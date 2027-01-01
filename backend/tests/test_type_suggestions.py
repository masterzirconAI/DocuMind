from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth
from tests.test_workflows import add_user


def _upload(client: TestClient, token: str, name: str, text: str) -> dict:
    r = client.post("/api/v1/documents", headers=auth(token), files={"file": (name, text.encode(), "text/plain")})
    assert r.status_code == 201, r.text
    return r.json()


def test_type_is_recommended_from_the_text_or_created_by_the_user(client: TestClient, two_tenants: dict) -> None:
    admin = two_tenants["token_a"]
    h = auth(admin)
    r = client.post("/api/v1/document-types", headers=h, json={
        "code": "bulletin_paie", "name": "Bulletin de paie", "classification_hints": "salaire brut, net à payer, cotisations",
        "fields": [{"technical_name": "salaire_net", "display_name": "Net à payer", "data_type": "currency"}]})
    assert r.status_code == 201, r.text
    doc = _upload(client, admin, "janvier.txt", "BULLETIN DE PAIE Janvier 2027\nSalaire brut 3 200\nCotisations 700\nNet à payer 2 500")
    doc = client.get(f"/api/v1/documents/{doc['id']}", headers=h).json()
    sug = client.get(f"/api/v1/documents/{doc['id']}/type-suggestions", headers=h).json()
    top = sug["suggestions"][0]
    assert top["name"] == "Bulletin de paie" and top["confidence"] >= 40 and sug["best"]["id"] == top["id"]
    assert any("Net à payer" in r for r in top["reasons"]) or any("bulletin" in r.lower() for r in top["reasons"])

    _, user = add_user(client, admin, "agent.typage@acme.example.com", "standard_user")
    other = _upload(client, user, "attestation.txt", "Attestation de formation sécurité incendie")
    created = client.post(f"/api/v1/documents/{other['id']}/new-type", headers=auth(user),
                          json={"name": "Attestation de formation", "description": "formation, sécurité"})
    assert created.status_code == 201, created.text
    assert created.json()["code"] == "attestation_de_formation"
    assert client.get(f"/api/v1/documents/{other['id']}", headers=auth(user)).json()["document_type"]["name"] == "Attestation de formation"
    again = client.post(f"/api/v1/documents/{other['id']}/new-type", headers=auth(user), json={"name": "Attestation de formation"})
    assert again.json()["code"] == "attestation_de_formation_2"
    # isolation
    assert client.get(f"/api/v1/documents/{doc['id']}/type-suggestions", headers=auth(two_tenants["token_b"])).status_code == 404
