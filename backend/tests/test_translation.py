"""Translation: manual, automatic on arrival, and as a workflow step."""
from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from app.ai import providers
from tests.conftest import auth
from tests.test_documents import text_pdf


def _llm(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    prompt = body["messages"][1]["content"]
    if "Langue cible" in prompt:
        out = "TRANSLATED: " + prompt.split("<texte>")[1].split("</texte>")[0].strip()[:60]
    else:
        out = json.dumps({"document_type": None, "confidence": 0.1})
    return httpx.Response(200, json={"model": "local", "choices": [{"message": {"content": out}}], "usage": {"prompt_tokens": 5, "completion_tokens": 5}})


def test_translation_manual_auto_and_workflow(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    client.post("/api/v1/ai/providers", headers=h, json={"name": "L", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "m"})
    providers.transport = httpx.MockTransport(_llm)
    try:
        doc = client.post("/api/v1/documents", headers=h, files={"file": ("c.pdf", text_pdf(["Contrat de prestation", "Article 1 : objet"]), "application/pdf")}).json()["id"]
        r = client.post("/api/v1/documents/translate", headers=h, json={"ids": [doc], "languages": ["en", "xx"]})
        assert r.status_code == 200 and r.json()["documents"] == 1
        lst = client.get(f"/api/v1/documents/{doc}/translations", headers=h).json()
        assert [x["language"] for x in lst] == ["en"] and lst[0]["status"] == "completed"
        tr = client.get(f"/api/v1/documents/{doc}/translations/en", headers=h).json()
        assert tr["pages"][0]["text"].startswith("TRANSLATED: Contrat")

        cfg = client.put("/api/v1/translation/config", headers=h, json={"enabled": True, "languages": ["es"], "skip_same_language": True}).json()
        assert cfg["enabled"] and cfg["languages"] == ["es"]
        auto = client.post("/api/v1/documents", headers=h, files={"file": ("d.pdf", text_pdf(["Facture numero 7", "Total 10 EUR"]), "application/pdf")}).json()["id"]
        assert any(x["language"] == "es" and x["status"] == "completed" for x in client.get(f"/api/v1/documents/{auto}/translations", headers=h).json())

        wf = client.post("/api/v1/workflows/definitions", headers=h, json={
            "name": "Avec traduction", "kind": "state_machine",
            "states": [{"key": "in", "name": "Réception", "initial": True}, {"key": "tr", "name": "Traduction", "translate_to": ["de"]},
                       {"key": "ok", "name": "Clos", "final": True, "outcome": "approved"}],
            "transitions": [{"key": "go", "name": "Traduire", "from": "in", "to": "tr"}, {"key": "end", "name": "Clore", "from": "tr", "to": "ok"}]}).json()
        assert wf["states"][1]["translate_to"] == ["de"]
        inst = client.post(f"/api/v1/documents/{doc}/workflows", headers=h, json={"definition_id": wf["id"]}).json()
        client.post(f"/api/v1/workflows/instances/{inst['id']}/transitions/go", headers=h, json={})
        assert any(x["language"] == "de" and x["status"] == "completed" for x in client.get(f"/api/v1/documents/{doc}/translations", headers=h).json())
        # members cannot change the organisation setting
    finally:
        providers.transport = None
    assert client.get("/api/v1/documents/" + doc + "/translations", headers=auth(two_tenants["token_b"])).status_code == 404


def test_magic_translation_creates_a_word_document(client: TestClient, two_tenants: dict) -> None:
    import io
    import zipfile

    h = auth(two_tenants["token_a"])
    client.post("/api/v1/ai/providers", headers=h, json={"name": "L", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "m"})
    providers.transport = httpx.MockTransport(_llm)
    try:
        doc = client.post("/api/v1/documents", headers=h, files={"file": ("bail.pdf", text_pdf(["Contrat de bail", "Loyer 900 EUR"]), "application/pdf")}).json()["id"]
        assert client.get("/api/v1/translation/magic-languages", headers=h).json() == {"en": "English", "de": "Deutsch", "fr": "Français", "ar": "العربية", "zh": "中文"}
        assert client.post(f"/api/v1/documents/{doc}/magic-translate", headers=h, json={"language": "es"}).status_code == 422
        r = client.post(f"/api/v1/documents/{doc}/magic-translate", headers=h, json={"language": "ar"}).json()
        assert r["status"] == "queued"  # translated in the background, then delivered
        rel = client.get(f"/api/v1/documents/{doc}/relations", headers=h).json()
        tr = next(x for x in (rel if isinstance(rel, list) else rel.get("items", [])) if x.get("relation_type") == "translated_to")
        new_id = tr.get("document_id") or tr.get("target_id") or tr["document"]["id"]
        new = client.get(f"/api/v1/documents/{new_id}", headers=h).json()
        assert new["title"].endswith("(AR)") and new["extension"] in ("docx", ".docx") and "traduction-ar" in new["tags"]
        raw = client.get(f"/api/v1/documents/{new_id}/download", headers=h).content
        xml = zipfile.ZipFile(io.BytesIO(raw)).read("word/document.xml").decode()
        assert "TRANSLATED: Contrat de bail" in xml and "<w:bidi/>" in xml  # right-to-left paragraphs for Arabic
        notes = client.get("/api/v1/notifications", headers=h).json()
        items = notes if isinstance(notes, list) else notes.get("items", [])
        assert any("Traduction prête" in n["title"] for n in items)
        # already translated: the same Word document comes back at once
        again = client.post(f"/api/v1/documents/{doc}/magic-translate", headers=h, json={"language": "ar"}).json()
        assert again == {"status": "ready", "document_id": new_id, "created": False, "language": "ar", "label": "arabe"}
        zh = client.post(f"/api/v1/documents/{doc}/magic-translate", headers=h, json={"language": "zh"}).json()
        assert zh["status"] == "queued"
    finally:
        providers.transport = None
    assert client.post(f"/api/v1/documents/{doc}/magic-translate", headers=auth(two_tenants["token_b"]), json={"language": "en"}).status_code == 404
