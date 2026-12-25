"""Provider adapters. Each one turns (system, user) into a completion with token usage.

Raw HTTP (httpx) keeps the engine vendor-neutral and free of SDK lock-in. Retries with
exponential backoff on 408/409/429/5xx and network errors; authentication and validation
errors are surfaced immediately.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass

import httpx

from app.core.config import get_settings

ANTHROPIC_VERSION = "2026-10-21"
AZURE_DEFAULT_API_VERSION = "2024-10-21"

# Tests inject an httpx.MockTransport here; production uses the real network.
transport: httpx.BaseTransport | None = None


class AIProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool = False, status: int | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status = status


@dataclass
class ProviderConfig:
    kind: str
    api_key: str | None
    model: str
    base_url: str | None = None
    api_version: str | None = None
    temperature: float | None = None
    max_tokens: int = 2048
    timeout_seconds: int = 60
    # OpenRouter and other gateways: extra request fields (e.g. the `models` fallback list), extra headers,
    # and spare keys tried in turn when a key is refused, out of credit or rate-limited.
    extra_body: dict | None = None
    extra_headers: dict | None = None
    alt_keys: tuple[str, ...] = ()


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    model: str


def _request(cfg: ProviderConfig, system: str, user: str, json_mode: bool) -> tuple[str, dict, dict]:
    """Return (url, headers, body) for the provider."""
    if cfg.kind in ("openai", "openai_compatible"):
        base = (cfg.base_url or "https://api.openai.com/v1").rstrip("/")
        headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
        body: dict = {"model": cfg.model, "messages": [{"role": "system", "content": system},
                                                        {"role": "user", "content": user}]}
        body["max_completion_tokens" if cfg.kind == "openai" else "max_tokens"] = cfg.max_tokens
        if cfg.temperature is not None:
            body["temperature"] = cfg.temperature
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if cfg.extra_headers:
            headers = {**headers, **cfg.extra_headers}
        for k, v in (cfg.extra_body or {}).items():
            if v is None:
                body.pop(k, None)  # e.g. response_format unsupported by some free models
            else:
                body[k] = v
        return f"{base}/chat/completions", headers, body
    if cfg.kind == "azure_openai":
        if not cfg.base_url:
            raise AIProviderError("Azure OpenAI requires the resource endpoint (base URL)")
        version = cfg.api_version or AZURE_DEFAULT_API_VERSION
        url = f"{cfg.base_url.rstrip('/')}/openai/deployments/{cfg.model}/chat/completions?api-version={version}"
        body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "max_tokens": cfg.max_tokens}
        if cfg.temperature is not None:
            body["temperature"] = cfg.temperature
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        return url, {"api-key": cfg.api_key or ""}, body
    if cfg.kind == "anthropic":
        base = (cfg.base_url or "https://api.anthropic.com").rstrip("/")
        body = {"model": cfg.model, "system": system, "max_tokens": cfg.max_tokens,
                "messages": [{"role": "user", "content": user}]}
        if cfg.temperature is not None:
            body["temperature"] = cfg.temperature
        return f"{base}/v1/messages", {"x-api-key": cfg.api_key or "", "anthropic-version": ANTHROPIC_VERSION}, body
    if cfg.kind == "gemini":
        base = (cfg.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        gen: dict = {"maxOutputTokens": cfg.max_tokens}
        if cfg.temperature is not None:
            gen["temperature"] = cfg.temperature
        if json_mode:
            gen["responseMimeType"] = "application/json"
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}], "generationConfig": gen}
        return f"{base}/models/{cfg.model}:generateContent", {"x-goog-api-key": cfg.api_key or ""}, body
    raise AIProviderError(f"Unknown provider kind '{cfg.kind}'")


def _parse(cfg: ProviderConfig, data: dict) -> tuple[str, int, int, str]:
    try:
        if cfg.kind in ("openai", "openai_compatible", "azure_openai"):
            usage = data.get("usage") or {}
            return (data["choices"][0]["message"].get("content") or "", int(usage.get("prompt_tokens", 0)),
                    int(usage.get("completion_tokens", 0)), data.get("model", cfg.model))
        if cfg.kind == "anthropic":
            usage = data.get("usage") or {}
            text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
            return text, int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0)), data.get("model", cfg.model)
        if cfg.kind == "gemini":
            usage = data.get("usageMetadata") or {}
            parts = data["candidates"][0]["content"].get("parts", [])
            return ("".join(p.get("text", "") for p in parts), int(usage.get("promptTokenCount", 0)),
                    int(usage.get("candidatesTokenCount", 0)), data.get("modelVersion", cfg.model))
    except (KeyError, IndexError, TypeError) as exc:
        raise AIProviderError(f"Unexpected response format from {cfg.kind}") from exc
    raise AIProviderError(f"Unknown provider kind '{cfg.kind}'")


def _post(cfg: ProviderConfig, url: str, headers: dict, body: dict) -> tuple[dict, int]:
    """POST with retries on network errors, timeouts, 408/409/429/5xx. Returns (json, latency_ms)."""
    settings = get_settings()
    last: AIProviderError | None = None
    for attempt in range(settings.ai_max_retries):
        if attempt:
            time.sleep(settings.ai_retry_base_seconds * (2 ** (attempt - 1)))
        started = time.perf_counter()
        try:
            with httpx.Client(timeout=cfg.timeout_seconds, transport=transport) as client:
                resp = client.post(url, headers={**headers, "content-type": "application/json"}, json=body)
        except httpx.TimeoutException:
            last = AIProviderError("Provider timeout", retryable=True)
            continue
        except httpx.HTTPError as exc:
            last = AIProviderError(f"Network error: {exc}", retryable=True)
            continue
        latency = int((time.perf_counter() - started) * 1000)
        if resp.status_code >= 400:
            detail = resp.text[:300]
            retryable = resp.status_code in (408, 409, 429) or resp.status_code >= 500
            last = AIProviderError(f"{cfg.kind} HTTP {resp.status_code}: {detail}", retryable=retryable,
                                   status=resp.status_code)
            if retryable:
                continue
            raise last
        return resp.json(), latency
    assert last is not None
    raise last


KEY_ROTATION_STATUSES = (401, 402, 403, 429)


def _with_keys(cfg: ProviderConfig) -> list[ProviderConfig]:
    """The configuration once per usable key (the main key first, then the spare ones)."""
    from dataclasses import replace

    return [cfg, *(replace(cfg, api_key=k, alt_keys=()) for k in cfg.alt_keys if k and k != cfg.api_key)]


def complete(cfg: ProviderConfig, system: str, user: str, *, json_mode: bool = True) -> Completion:
    last: AIProviderError | None = None
    for current in _with_keys(cfg):
        url, headers, body = _request(current, system, user, json_mode)
        try:
            data, latency = _post(current, url, headers, body)
        except AIProviderError as exc:
            last = exc
            if exc.status in KEY_ROTATION_STATUSES:
                continue  # refused / out of credit / rate-limited key: try the next one
            raise
        text, tin, tout, model = _parse(current, data)
        if isinstance(data.get("error"), dict) and not text:
            raise AIProviderError(f"{cfg.kind}: {data['error'].get('message', 'error')}", retryable=True)
        return Completion(text=text, input_tokens=tin, output_tokens=tout, latency_ms=latency, model=model)
    assert last is not None
    raise last


@dataclass
class Embeddings:
    vectors: list[list[float]]
    input_tokens: int
    latency_ms: int
    model: str


EMBEDDING_KINDS = ("openai", "openai_compatible", "azure_openai", "gemini")


def embed(cfg: ProviderConfig, texts: list[str]) -> Embeddings:
    """Embed a batch of texts with the provider's embeddings endpoint (``cfg.model`` = embedding model)."""
    if cfg.kind not in EMBEDDING_KINDS:
        raise AIProviderError(f"{cfg.kind} has no embeddings API: configure an OpenAI, Azure OpenAI, Gemini or "
                              "OpenAI-compatible provider for semantic search")
    if cfg.kind in ("openai", "openai_compatible"):
        base = (cfg.base_url or "https://api.openai.com/v1").rstrip("/")
        headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
        data, latency = _post(cfg, f"{base}/embeddings", headers, {"model": cfg.model, "input": texts})
    elif cfg.kind == "azure_openai":
        if not cfg.base_url:
            raise AIProviderError("Azure OpenAI requires the resource endpoint (base URL)")
        version = cfg.api_version or AZURE_DEFAULT_API_VERSION
        url = f"{cfg.base_url.rstrip('/')}/openai/deployments/{cfg.model}/embeddings?api-version={version}"
        data, latency = _post(cfg, url, {"api-key": cfg.api_key or ""}, {"input": texts})
    else:  # gemini
        base = (cfg.base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        body = {"requests": [{"model": f"models/{cfg.model}", "content": {"parts": [{"text": t}]}} for t in texts]}
        data, latency = _post(cfg, f"{base}/models/{cfg.model}:batchEmbedContents",
                              {"x-goog-api-key": cfg.api_key or ""}, body)
        try:
            vectors = [list(map(float, e["values"])) for e in data["embeddings"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise AIProviderError(f"Unexpected embeddings response: {exc}") from exc
        return Embeddings(vectors=vectors, input_tokens=sum(len(t) for t in texts) // 4, latency_ms=latency,
                          model=cfg.model)
    try:
        items = sorted(data["data"], key=lambda d: d.get("index", 0))
        vectors = [list(map(float, d["embedding"])) for d in items]
    except (KeyError, TypeError, ValueError) as exc:
        raise AIProviderError(f"Unexpected embeddings response: {exc}") from exc
    usage = data.get("usage") or {}
    tokens = int(usage.get("prompt_tokens") or usage.get("total_tokens") or sum(len(t) for t in texts) // 4)
    if len(vectors) != len(texts):
        raise AIProviderError("Embeddings response does not match the number of inputs")
    return Embeddings(vectors=vectors, input_tokens=tokens, latency_ms=latency, model=str(data.get("model") or cfg.model))


# ------------------------------------------------------------------ streaming (server-sent events from the provider)
def _stream_request(cfg: ProviderConfig, system: str, user: str) -> tuple[str, dict, dict]:
    url, headers, body = _request(cfg, system, user, json_mode=False)
    if cfg.kind in ("openai", "openai_compatible", "azure_openai"):
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
    elif cfg.kind == "anthropic":
        body["stream"] = True
    elif cfg.kind == "gemini":
        url = url.replace(":generateContent", ":streamGenerateContent") + ("&" if "?" in url else "?") + "alt=sse"
    return url, headers, body


def _stream_delta(cfg: ProviderConfig, event: dict, usage: dict) -> str:
    """Extract the text delta of one SSE event and accumulate usage."""
    if cfg.kind in ("openai", "openai_compatible", "azure_openai"):
        if event.get("usage"):
            usage["in"] = int(event["usage"].get("prompt_tokens", 0))
            usage["out"] = int(event["usage"].get("completion_tokens", 0))
        if event.get("model"):
            usage["model"] = event["model"]
        choices = event.get("choices") or []
        return (choices[0].get("delta") or {}).get("content") or "" if choices else ""
    if cfg.kind == "anthropic":
        t = event.get("type")
        if t == "message_start":
            msg = event.get("message") or {}
            usage["in"] = int((msg.get("usage") or {}).get("input_tokens", 0))
            usage["model"] = msg.get("model", cfg.model)
        elif t == "message_delta":
            usage["out"] = int((event.get("usage") or {}).get("output_tokens", 0))
        elif t == "content_block_delta" and (event.get("delta") or {}).get("type") == "text_delta":
            return event["delta"].get("text", "")
        elif t == "error":
            raise AIProviderError(f"anthropic stream error: {(event.get('error') or {}).get('message', '')}")
        return ""
    if cfg.kind == "gemini":
        meta = event.get("usageMetadata") or {}
        if meta:
            usage["in"] = int(meta.get("promptTokenCount", usage.get("in", 0)))
            usage["out"] = int(meta.get("candidatesTokenCount", usage.get("out", 0)))
        if event.get("modelVersion"):
            usage["model"] = event["modelVersion"]
        cands = event.get("candidates") or []
        parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
        return "".join(p.get("text", "") for p in parts)
    return ""


def stream(cfg: ProviderConfig, system: str, user: str, holder: dict) -> Iterator[str]:
    """Like ``_stream_once`` but tries the spare keys when a key is refused before anything was produced."""
    keys = _with_keys(cfg)
    for i, current in enumerate(keys):
        started = False
        try:
            for delta in _stream_once(current, system, user, holder):
                started = True
                yield delta
            return
        except AIProviderError as exc:
            if started or exc.status not in KEY_ROTATION_STATUSES or i == len(keys) - 1:
                raise


def _stream_once(cfg: ProviderConfig, system: str, user: str, holder: dict) -> Iterator[str]:
    """Yield text deltas; ``holder['completion']`` receives the final Completion (text + usage).
    Providers that answer with a plain JSON body instead of SSE are handled transparently (single delta)."""
    import json as _json

    url, headers, body = _stream_request(cfg, system, user)
    usage: dict = {"in": 0, "out": 0, "model": cfg.model}
    parts: list[str] = []
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=cfg.timeout_seconds, transport=transport) as client:
            with client.stream("POST", url, headers={**headers, "content-type": "application/json",
                                                     "accept": "text/event-stream"}, json=body) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    raise AIProviderError(f"{cfg.kind} HTTP {resp.status_code}: {resp.text[:300]}",
                                          retryable=resp.status_code in (408, 409, 429) or resp.status_code >= 500,
                                          status=resp.status_code)
                if "text/event-stream" not in resp.headers.get("content-type", ""):
                    resp.read()
                    text, tin, tout, model = _parse(cfg, resp.json())
                    holder["completion"] = Completion(text=text, input_tokens=tin, output_tokens=tout,
                                                      latency_ms=int((time.perf_counter() - started) * 1000), model=model)
                    if text:
                        yield text
                    return
                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        continue
                    try:
                        event = _json.loads(data)
                    except ValueError:
                        continue
                    delta = _stream_delta(cfg, event, usage)
                    if delta:
                        parts.append(delta)
                        yield delta
    except httpx.TimeoutException as exc:
        raise AIProviderError("Provider timeout", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise AIProviderError(f"Network error: {exc}", retryable=True) from exc
    holder["completion"] = Completion(text="".join(parts), input_tokens=usage["in"], output_tokens=usage["out"],
                                      latency_ms=int((time.perf_counter() - started) * 1000), model=usage["model"])
