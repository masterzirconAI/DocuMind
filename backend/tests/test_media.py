"""Videos / recordings: accepted by signature, transcribed (OpenAI-compatible speech-to-text), text searchable,
synthesis kept as a note; without a transcription provider the step is « not configured »."""
from __future__ import annotations

import json
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import providers
from app.services import media_service
from tests.conftest import auth


def _wav(tmp_path) -> bytes:  # noqa: ANN001
    out = tmp_path / "rec.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(out)], check=True)
    return out.read_bytes()


@pytest.mark.skipif(subprocess.run(["which", "ffmpeg"], capture_output=True).returncode != 0, reason="ffmpeg missing")
def test_video_transcription(client: TestClient, two_tenants: dict, tmp_path) -> None:  # noqa: ANN001
    admin = auth(two_tenants["token_a"])
    data = _wav(tmp_path)
    assert client.post("/api/v1/documents", headers=admin, files={"file": ("faux.mp4", b"not a video at all", "video/mp4")}).status_code == 422
    d0 = client.post("/api/v1/documents", headers=admin, files={"file": ("reunion0.wav", data, "audio/wav")}).json()
    assert d0["mime_type"] == "audio/wav"
    assert client.get(f"/api/v1/documents/{d0['id']}", headers=admin).json()["ocr_status"] == "not_configured"  # no provider yet

    client.post("/api/v1/ai/providers", headers=admin, json={"name": "STT", "kind": "openai_compatible", "base_url": "http://stt.local/v1", "default_model": "m"})

    def stt(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/audio/transcriptions") and b"whisper" in request.content
        return httpx.Response(200, json={"text": "Bonjour, le budget 2027 est validé pour le projet Atlas.", "language": "fr", "duration": 1.0,
                                         "segments": [{"start": 0, "end": 1, "text": "Bonjour, le budget 2027 est validé pour le projet Atlas."}]})

    def llm(request: httpx.Request) -> httpx.Response:
        prompt = json.loads(request.content)["messages"][1]["content"]
        out = {"summary": "Réunion : budget 2027 validé (projet Atlas).", "key_points": ["Budget validé"]} if "budget" in prompt.lower() else {"document_type": None, "confidence": 0}
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": json.dumps(out)}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
    media_service.transport = httpx.MockTransport(stt)
    providers.transport = httpx.MockTransport(llm)
    try:
        d = client.post("/api/v1/documents", headers=admin, files={"file": ("reunion.wav", data, "audio/wav")}).json()
    finally:
        media_service.transport = None
        providers.transport = None
    doc = client.get(f"/api/v1/documents/{d['id']}", headers=admin).json()
    assert doc["ocr_status"] == "completed"
    found = client.get("/api/v1/documents", headers=admin, params={"q": "budget Atlas"}).json()["items"]
    assert any(x["id"] == d["id"] for x in found)
    notes = client.get(f"/api/v1/documents/{d['id']}/comments", headers=admin).json()
    assert any("Synthèse de l'enregistrement" in n["body"] and "budget 2027" in n["body"] for n in notes)
