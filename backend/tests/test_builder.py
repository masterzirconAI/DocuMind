"""Smart Structure Builder and Smart Workflow Builder: drafts never touch production until publish, review shows errors,
changes and security recommendations, the Pilot can build for an organisation, files are understood with or without AI."""
from __future__ import annotations

import io
import json

import httpx
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.ai import providers
from tests.conftest import auth

B = "/api/v1/builder"


def _xlsx(rows_by_sheet: dict[str, list[list]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in rows_by_sheet.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_structure_builder_flow(client: TestClient, two_tenants: dict, root_token: str) -> None:
    h = auth(two_tenants["token_a"])
    live_before = {t["code"] for t in client.get("/api/v1/document-types", headers=h).json()}
    assert client.get(B + "/structure", headers=h).json()["draft"] is None

    # import a definition sheet without AI
    data = _xlsx({"Structure": [["Type de document", "Champ", "Format", "Obligatoire", "Valeurs"],
                                ["Note de frais", "Montant TTC", "montant", "oui", ""],
                                ["Note de frais", "Date de la dépense", "date", "oui", ""],
                                ["Note de frais", "Catégorie", "liste", "non", "Repas; Transport; Hôtel"],
                                ["Note de frais", "IBAN du salarié", "texte", "non", ""],
                                ["Salarié", "Nom", "texte", "oui", ""]]})
    r = client.post(B + "/structure/import", headers=h, files={"file": ("structure.xlsx", data)}, data={"use_ai": "false"})
    assert r.status_code == 200, r.text
    d = r.json()["draft"]
    assert d["mode"] == "additive" and not r.json()["import"]["used_ai"]
    nf = next(t for t in d["document_types"] if t["code"] == "note_de_frais")
    kinds = {f["technical_name"]: f["data_type"] for f in nf["fields"]}
    assert kinds == {"montant_ttc": "currency", "date_de_la_depense": "date", "categorie": "dropdown", "iban_du_salarie": "text"}
    assert any(o["code"] == "salarie" for o in d["object_types"])
    # nothing in production yet
    assert {t["code"] for t in client.get("/api/v1/document-types", headers=h).json()} == live_before

    rev = client.get(B + "/structure", headers=h).json()["review"]
    assert not rev["errors"] and rev["summary"]["add"] >= 2
    sec = {x["id"]: x for x in rev["security"]}
    assert "sens:note_de_frais:iban_du_salarie" in sec and sec["sens:note_de_frais:iban_du_salarie"]["fix"]["op"] == "set_sensitive"
    assert "prot:note_de_frais" in sec

    # manual edit: apply the fixes + a broken list to see validation
    nf_fields = [{**f, "sensitive": f["technical_name"] == "iban_du_salarie"} for f in nf["fields"]]
    broken = {**d, "document_types": [{**nf, "protect": True, "fields": nf_fields + [{"display_name": "Statut", "data_type": "dropdown"}]}]}
    rev = client.put(B + "/structure", headers=h, json=broken).json()["review"]
    assert any("valeurs" in e["message"] for e in rev["errors"])
    assert client.post(B + "/structure/publish", headers=h, json={"confirm": True}).status_code == 422
    fixed = {**broken, "document_types": [{**nf, "protect": True, "fields": nf_fields}]}
    res = client.put(B + "/structure", headers=h, json=fixed).json()
    assert not res["review"]["errors"] and "sens:note_de_frais:iban_du_salarie" not in {x["id"] for x in res["review"]["security"]}

    # publish requires the confirmation and the reviewed version
    assert client.post(B + "/structure/publish", headers=h, json={}).status_code == 422
    assert client.post(B + "/structure/publish", headers=h, json={"confirm": True, "expected_updated_at": "old"}).status_code == 409
    p = client.post(B + "/structure/publish", headers=h, json={"confirm": True, "expected_updated_at": res["draft"]["updated_at"]})
    assert p.status_code == 200, p.text
    types = {t["code"]: t for t in client.get("/api/v1/document-types", headers=h).json()}
    assert "note_de_frais" in types and next(f for f in types["note_de_frais"]["fields"] if f["technical_name"] == "iban_du_salarie")["sensitive"]
    assert live_before <= set(types)  # additive: nothing removed
    assert client.get("/api/v1/protection/types", headers=h).json().get(types["note_de_frais"]["id"], {}).get("anti_ocr")
    assert client.get(B + "/structure", headers=h).json()["draft"] is None

    # complete mode from production: removing a type deactivates it (reported first), previous can be restored
    cur = client.post(B + "/structure/start", headers=h, json={"origin": "current"}).json()["draft"]
    assert cur["mode"] == "complete"
    cur["document_types"] = [t for t in cur["document_types"] if t["code"] != "note_de_frais"]
    rev = client.put(B + "/structure", headers=h, json=cur).json()["review"]
    assert any(c["action"] == "deactivate" and c["code"] == "note_de_frais" for c in rev["changes"])
    client.post(B + "/structure/publish", headers=h, json={"confirm": True})
    assert not next(t for t in client.get("/api/v1/document-types", headers=h).json() if t["code"] == "note_de_frais")["is_active"]
    prev = client.post(B + "/structure/start", headers=h, json={"origin": "previous"}).json()["draft"]
    assert any(t["code"] == "note_de_frais" for t in prev["document_types"])
    assert client.delete(B + "/structure", headers=h).json()["draft"] is None

    # AI prompt
    client.post("/api/v1/ai/providers", headers=h, json={"name": "L", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "m"})

    def llm(request: httpx.Request) -> httpx.Response:
        prompt = json.loads(request.content)["messages"][1]["content"]
        if "Recommandations de sécurité" in prompt:
            out = {"recommendations": [{"severity": "high", "title": "Limiter les contrats aux juristes", "detail": "Restreindre l'accès."}]}
        else:
            out = {"document_types": [{"name": "Contrat client", "fields": [{"display_name": "Date de fin", "data_type": "date"},
                                                                          {"display_name": "Client", "data_type": "reference", "object_type_code": "client"}]}],
                   "object_types": [{"name": "Client", "fields": [{"display_name": "Raison sociale"}]}], "folders": ["Juridique/Contrats"],
                   "explanation": "J'ai créé le type Contrat client et le référentiel Client."}
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": json.dumps(out)}}], "usage": {"prompt_tokens": 3, "completion_tokens": 3}})
    providers.transport = httpx.MockTransport(llm)
    try:
        r = client.post(B + "/structure/prompt", headers=h, json={"request": "Ajoute les contrats clients avec un référentiel client"})
        assert r.status_code == 200, r.text
        ai_sec = client.post(B + "/structure/security-ai", headers=h).json()
    finally:
        providers.transport = None
    d = r.json()["draft"]
    assert d["source"]["kind"] == "prompt" and "Juridique/Contrats" in d["folders"] and d["notes"]
    assert not r.json()["review"]["errors"]
    assert ai_sec and ai_sec[0]["source"] == "ai" and ai_sec[0]["fix"] is None

    # tenant isolation, and the Pilot builds for the organisation
    assert client.get(B + "/structure", headers=auth(two_tenants["token_b"])).json()["draft"] is None
    pr = auth(root_token)
    tid = two_tenants["b"]["id"] if "id" in two_tenants["b"] else two_tenants["b"]["tenant"]["id"]
    assert client.get(B + "/structure", headers=pr).status_code in (400, 403)
    r = client.post(f"/api/v1/platform/tenants/{tid}/builder/structure/start", headers=pr, json={"origin": "empty"})
    assert r.status_code == 200, r.text
    r = client.post(f"/api/v1/platform/tenants/{tid}/builder/structure/import", headers=pr, data={"use_ai": "false"},
                    files={"file": ("fournisseurs.csv", "Nom;Ville;Date de création;Chiffre d'affaires\nAtlas;Lyon;2020-01-02;1200.5\nBeta;Paris;2021-03-04;80\n".encode())})
    assert r.status_code == 200, r.text
    assert any(o["code"] == "fournisseurs" for o in r.json()["draft"]["object_types"])
    assert "Pilote" in r.json()["draft"]["updated_by"]
    assert client.post(f"/api/v1/platform/tenants/{tid}/builder/structure/publish", headers=pr, json={"confirm": True}).status_code == 200
    assert client.get(B + "/structure", headers=auth(two_tenants["token_b"])).json()["draft"] is None
    assert any(t["code"] == "fournisseurs" for t in client.get("/api/v1/object-types", headers=auth(two_tenants["token_b"])).json())
    assert client.get(B + "/structure", headers=auth(two_tenants["token_a"])).json()["draft"]["source"]["kind"] == "prompt"


BPMN = """<?xml version="1.0" encoding="UTF-8"?>
<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL">
  <process id="p1" name="Validation facture">
    <laneSet><lane id="l1" name="tenant_admin"><flowNodeRef>t1</flowNodeRef></lane></laneSet>
    <startEvent id="s" name="Reçue"/>
    <userTask id="t1" name="Contrôle"/>
    <exclusiveGateway id="g"/>
    <endEvent id="ok" name="Payée"/>
    <endEvent id="ko" name="Refusée"/>
    <sequenceFlow id="f1" sourceRef="s" targetRef="t1" name="Envoyer au contrôle"/>
    <sequenceFlow id="f2" sourceRef="t1" targetRef="g"/>
    <sequenceFlow id="f3" sourceRef="g" targetRef="ok" name="Approuver"/>
    <sequenceFlow id="f4" sourceRef="g" targetRef="ko" name="Refuser"/>
  </process>
</definitions>""".encode()


def test_workflow_builder_flow(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    r = client.post(B + "/workflows/import", headers=h, files={"file": ("facture.bpmn", BPMN)})
    assert r.status_code == 200, r.text
    w = r.json()["draft"]["workflows"][0]
    assert w["name"] == "Validation facture" and len(w["states"]) == 4
    assert {s["name"] for s in w["states"] if s["final"]} == {"Payée", "Refusée"}
    rej = next(t for t in w["transitions"] if t["name"] == "Refuser")
    assert rej["require_comment"] and rej["allowed"][0]["kind"] == "role" and not rej["allowed"][0].get("unresolved")
    rev = r.json()["review"]["workflows"][0]
    sec = {x["id"] for x in rev["security"]}
    assert any(s.startswith("open:0:") for s in sec)  # the first transition has nobody allowed

    # step table (Excel) without AI
    data = _xlsx({"Achats": [["Étape", "Responsable"], ["Demande", "standard_user"], ["Validation manager", "tenant_admin"], ["Validation DAF", "Inconnu"]]})
    r = client.post(B + "/workflows/import", headers=h, files={"file": ("achats.xlsx", data)})
    assert r.status_code == 200, r.text
    rev = r.json()["review"]["workflows"][1]
    assert any("introuvable" in e for e in rev["errors"])
    assert client.post(B + "/workflows/publish", headers=h, json={"confirm": True}).status_code == 422
    # publish only the valid BPMN workflow
    p = client.post(B + "/workflows/publish", headers=h, json={"confirm": True, "indexes": [0]})
    assert p.status_code == 200, p.text
    defs = client.get("/api/v1/workflows/definitions", headers=h).json()
    pub = next(x for x in defs if x["name"] == "Validation facture")
    assert pub["kind"] == "state_machine"
    left = client.get(B + "/workflows", headers=h).json()["draft"]["workflows"]
    assert len(left) == 1 and left[0]["name"] == "Achats"
    # a written procedure needs the AI
    assert client.post(B + "/workflows/import", headers=h, files={"file": ("proc.txt", b"Le manager valide puis le DAF.")}).status_code == 409
    # modify a live workflow: new version on publish
    client.delete(B + "/workflows", headers=h)
    d = client.post(B + "/workflows/start", headers=h, json={"workflow_id": pub["id"]}).json()["draft"]
    d["workflows"][0]["name"] = "Validation facture v2"
    r = client.put(B + "/workflows", headers=h, json=d).json()
    assert r["review"]["workflows"][0]["action"] == "update" and "nom modifié" in r["review"]["workflows"][0]["changes"]
    client.post(B + "/workflows/publish", headers=h, json={"confirm": True})
    again = next(x for x in client.get("/api/v1/workflows/definitions", headers=h).json() if x["id"] == pub["id"])
    assert again["name"] == "Validation facture v2" and again["version"] == pub["version"] + 1
