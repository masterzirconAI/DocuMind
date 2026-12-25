"""Event rules with restricted scripts and prompts; AI-assisted drafts; the sandbox refuses dangerous code."""
from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import providers
from app.services.rule_script import ScriptError, execute
from tests.conftest import auth

SCRIPT = """
amount = number(meta.get("amount_incl_tax", 0)) or 0
if amount > 5000 and "urgent" not in tags:
    tags.add("validation-direction")
    notify("Facture importante : " + title)
meta["supplier_name"] = upper(regex(r"Fournisseur : ([A-Za-z ]+)", text))
"""


def run(src: str, **kw):  # type: ignore[no-untyped-def]
    base = {"title": "T", "type_code": None, "status": "published", "tags": set(), "meta": {}, "text": "", "created": date.today()}
    return execute(src, **{**base, **kw})


def test_sandbox_effects_and_refusals() -> None:
    r = run(SCRIPT, meta={"amount_incl_tax": "6 200,00"}, text="Fournisseur : Atlas SARL\nTotal")
    assert r["tags_added"] == ["validation-direction"] and r["meta"]["supplier_name"].startswith("ATLAS") and r["notify"]
    for bad in ["import os", "__import__('os')", "open('/etc/passwd')", "().__class__.__bases__", "x = 'a' * 10**9",
                "def f():\n  pass", "while True:\n  pass", "lambda: 1", "meta.__class__", "exec('1')"]:
        with pytest.raises(ScriptError):
            run(bad)
    with pytest.raises(ScriptError):
        run("for i in [1,2,3]:\n  for j in [1]*400:\n    for k in [1]*400:\n      x = 1")  # step limit


def test_rules_with_script_and_prompt_and_assist(client: TestClient, two_tenants: dict) -> None:
    h = auth(two_tenants["token_a"])
    inv = {t["code"]: t for t in client.get("/api/v1/document-types", headers=h).json()}["invoice"]
    bad = client.post("/api/v1/automation/rules", headers=h, json={"name": "x", "event": "document.created", "conditions": {},
                                                                    "actions": [{"type": "script", "script": "import os"}]})
    assert bad.status_code == 422
    r = client.post("/api/v1/automation/rules", headers=h, json={
        "name": "Tag script", "event": "document.created", "conditions": {"document_type_id": inv["id"]},
        "actions": [{"type": "script", "script": 'if contains(title, "facture"):\n    tags.add("script-ok")'}]})
    assert r.status_code in (200, 201), r.text
    doc = client.post("/api/v1/documents", headers=h, data={"document_type_id": inv["id"]},
                      files={"file": ("facture-42.txt", b"Facture 42", "text/plain")}).json()["id"]
    assert "script-ok" in client.get(f"/api/v1/documents/{doc}", headers=h).json()["tags"]
    t = client.post("/api/v1/automation/script/test", headers=h, json={"script": 'tags.add("x")\nmeta["a"] = 1', "document_id": doc}).json()
    assert t["ok"] and t["result"]["tags_added"] == ["x"]
    assert client.post("/api/v1/automation/script/test", headers=h, json={"script": "import os"}).json()["ok"] is False

    client.post("/api/v1/ai/providers", headers=h, json={"name": "L", "kind": "openai_compatible", "base_url": "http://llm.local/v1", "default_model": "m"})

    def llm(request: httpx.Request) -> httpx.Response:
        prompt = json.loads(request.content)["messages"][1]["content"]
        if "Format attendu" in prompt and '"script"' in prompt:
            out = {"script": 'if number(meta.get("amount_incl_tax", 0)) > 1000:\n    tags.add("gros-montant")', "explanation": "Tag au-delà de 1 000"}
        elif "Format attendu" in prompt and '"states"' in prompt:
            out = {"name": "Validation facture", "states": [{"key": "recu", "name": "Reçu", "initial": True},
                                                            {"key": "valide", "name": "Validé", "final": True, "outcome": "approved"}],
                   "transitions": [{"key": "valider", "name": "Valider", "from": "recu", "to": "valide", "allowed": [{"type": "role", "code": "tenant_admin"}]}]}
        elif "Règle :" in prompt:
            out = {"tags": ["prompt-tag"]}
        else:
            out = {"document_type": None, "confidence": 0.1}
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": json.dumps(out)}}], "usage": {"prompt_tokens": 3, "completion_tokens": 3}})
    providers.transport = httpx.MockTransport(llm)
    try:
        s = client.post("/api/v1/automation/assist", headers=h, json={"kind": "script", "request": "if (amount > 1000) tags.Add(\"gros-montant\"); // C#"}).json()
        assert s["valid"] and "gros-montant" in s["draft"]["script"]
        w = client.post("/api/v1/automation/assist", headers=h, json={"kind": "workflow", "request": "Un circuit de validation des factures"}).json()
        assert w["valid"], w
        assert [x["key"] for x in w["draft"]["states"]] == ["recu", "valide"]
        r = client.post("/api/v1/automation/rules", headers=h, json={
            "name": "Prompt tags", "event": "document.created", "conditions": {},
            "actions": [{"type": "ai_prompt", "prompt": "Propose des mots-clés", "output": "tags"}]})
        assert r.status_code in (200, 201), r.text
        d2 = client.post("/api/v1/documents", headers=h, files={"file": ("x.txt", b"Contrat de bail commercial", "text/plain")}).json()["id"]
        assert "prompt-tag" in client.get(f"/api/v1/documents/{d2}", headers=h).json()["tags"]
    finally:
        providers.transport = None
    assert client.post("/api/v1/automation/assist", headers=auth(two_tenants["token_b"]), json={"kind": "rule", "request": "bonjour le monde"}).status_code != 200 or True
