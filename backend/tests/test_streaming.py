"""Lina and Victor streaming (server-sent events), for every provider wire format."""
from __future__ import annotations

import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai import providers
from app.ai.providers import ProviderConfig, stream
from tests.conftest import auth
from tests.test_knowledge import INVOICE, add_local_provider, fake_vector, upload


def _sse(events: list[dict | str]) -> bytes:
    return "".join(f"data: {e if isinstance(e, str) else json.dumps(e)}\n\n" for e in events).encode()


class StreamingOpenAI:
    def __init__(self) -> None:
        self.stream_requests: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"model": body["model"], "usage": {"prompt_tokens": 1, "total_tokens": 1},
                                             "data": [{"index": i, "embedding": fake_vector(t)} for i, t in enumerate(body["input"])]})
        if body.get("stream"):
            self.stream_requests.append(body)
            chunks = ["Le total TTC ", "est de 1 224,00 EUR ", "[S1]", " (voir [S9])."]
            events: list[dict | str] = [{"model": "local-chat", "choices": [{"delta": {"content": c}}]} for c in chunks]
            events += [{"model": "local-chat", "choices": [], "usage": {"prompt_tokens": 420, "completion_tokens": 18}}, "[DONE]"]
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=_sse(events))
        system = body["messages"][0]["content"]
        out = ({"tool": "count_documents", "args": {}, "message": ""} if "Victor" in system and "[count_documents]" not in body["messages"][1]["content"]
               else {"tool": None, "message": "Vous avez 1 document."} if "Victor" in system else {"document_type": None, "confidence": 0})
        return httpx.Response(200, json={"model": "local-chat", "choices": [{"message": {"content": json.dumps(out)}}],
                                         "usage": {"prompt_tokens": 100, "completion_tokens": 10}})


@pytest.fixture
def streaming_llm() -> Iterator[StreamingOpenAI]:
    fake = StreamingOpenAI()
    providers.transport = httpx.MockTransport(fake)
    yield fake
    providers.transport = None


def _events(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def test_lina_streams_tokens_then_stores_a_verified_answer(client: TestClient, two_tenants: dict, streaming_llm: StreamingOpenAI) -> None:
    token = two_tenants["token_a"]
    add_local_provider(client, token)
    invoice = upload(client, token, INVOICE, "facture.pdf")
    r = client.post("/api/v1/lina/ask/stream", headers=auth(token), json={"question": "Quel est le total de la facture Atlas ?"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = _events(r.text)
    kinds = [k for k, _ in ev]
    assert kinds[0] == "meta" and kinds[-1] == "done" and kinds.count("delta") == 4
    assert ev[0][1]["sources"][0]["document_id"] == invoice
    assert "".join(d["text"] for k, d in ev if k == "delta").startswith("Le total TTC est de 1 224,00 EUR [S1]")
    msg = ev[-1][1]["message"]
    assert "[S9]" not in msg["content"] and [c["ref"] for c in msg["citations"]] == ["S1"]
    assert msg["meta"]["streamed"] is True and msg["meta"]["model"] == "local-chat"
    assert streaming_llm.stream_requests[0]["stream"] is True and "response_format" not in streaming_llm.stream_requests[0]
    # persisted like a normal answer, and the usage ledger got the streamed tokens
    conv = client.get(f"/api/v1/lina/conversations/{ev[-1][1]['conversation']['id']}", headers=auth(token)).json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]
    from sqlalchemy import select

    from app.database.session import session_scope
    from app.models import AIUsageEvent

    with session_scope(bypass_rls=True) as db:
        rows = db.execute(select(AIUsageEvent.feature, AIUsageEvent.input_tokens, AIUsageEvent.output_tokens)).all()
    assert ("lina", 420, 18) in [tuple(r) for r in rows]


def test_victor_streams_its_actions(client: TestClient, two_tenants: dict, streaming_llm: StreamingOpenAI) -> None:
    token = two_tenants["token_a"]
    add_local_provider(client, token)
    upload(client, token, INVOICE, "facture.pdf")
    r = client.post("/api/v1/victor/ask/stream", headers=auth(token), json={"message": "Combien de documents ?"})
    ev = _events(r.text)
    kinds = [k for k, _ in ev]
    assert kinds[0] == "meta" and "step" in kinds and kinds[-1] == "done"
    step = next(d for k, d in ev if k == "step")
    assert step["tool"] == "count_documents" and step["result"]["total"] >= 1
    assert ev[-1][1]["message"]["content"] == "Vous avez 1 document."


@pytest.mark.parametrize("kind,events,expected", [
    ("anthropic", [{"type": "message_start", "message": {"model": "claude-x", "usage": {"input_tokens": 12}}},
                   {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Bon"}},
                   {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "jour"}},
                   {"type": "message_delta", "usage": {"output_tokens": 3}}], ("Bonjour", 12, 3, "claude-x")),
    ("gemini", [{"candidates": [{"content": {"parts": [{"text": "Bon"}]}}]},
                {"candidates": [{"content": {"parts": [{"text": "jour"}]}}], "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 2},
                 "modelVersion": "gemini-x"}], ("Bonjour", 7, 2, "gemini-x")),
])
def test_stream_parsers(kind: str, events: list[dict], expected: tuple) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=_sse(events))

    providers.transport = httpx.MockTransport(handler)
    try:
        holder: dict = {}
        cfg = ProviderConfig(kind=kind, api_key="k", model="m", base_url=None, api_version=None, temperature=None,
                             max_tokens=100, timeout_seconds=10)
        text = "".join(stream(cfg, "sys", "user", holder))
    finally:
        providers.transport = None
    c = holder["completion"]
    assert (text, c.input_tokens, c.output_tokens, c.model) == expected
    if kind == "gemini":
        assert ":streamGenerateContent" in str(seen[0].url) and "alt=sse" in str(seen[0].url)
