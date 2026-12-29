"""AI router: model health, task profiles, and token optimisation for the platform gateway (OpenRouter).

* **Health** — every answer and every failure updates a per-model record (successes, failures, consecutive
  failures, latency moving average, last error). A model that fails three times in a row, or is rate-limited,
  is put in *cooldown* (2 min → 4 → 8 … up to 1 h) and skipped by the router until it expires. Records live in
  Redis so that the API processes and the workers share them; without Redis, in the process memory.
* **Profiles** — each feature maps to a profile: ``extract`` (JSON answers: classification, extraction,
  splitting), ``long`` (summaries, translation: large context), ``chat`` (assistants). The router ranks the
  candidate models for the profile: base quality score + profile bonus + measured reliability, and skips models
  whose window is too small for the request (no truncation when a larger model can take it).
* **Token optimisation** — document text is compacted before sending (blank runs, dot leaders, page headers and
  footers repeated on every page), the answer length is capped per feature, and deterministic JSON answers of
  processing features are cached per organisation (same prompt version + same text → no new call).
  Savings are counted per day.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)

PREFIX = "orr:"
COOLDOWN_BASE_S = 120
COOLDOWN_MAX_S = 3600
FAILS_BEFORE_COOLDOWN = 3
CHARS_PER_TOKEN = 3.5

PROFILES: dict[str, str] = {
    "classification": "extract", "metadata_extraction": "extract", "document_splitting": "extract",
    "connection_test": "extract", "prompt_test": "extract",
    "document_summary": "long", "translation": "long",
}
PROFILE_LABELS = {"extract": "Extraction (JSON)", "long": "Textes longs", "chat": "Assistants"}
# answer length per feature (tokens); the tier cap still applies on top
FEATURE_CAPS: dict[str, int] = {
    "classification": 400, "metadata_extraction": 1200, "document_splitting": 1200, "document_summary": 900,
    "connection_test": 50, "prompt_test": 1200,
}
CACHEABLE = {"classification", "metadata_extraction", "document_splitting", "document_summary", "translation"}


def profile_of(feature: str | None) -> str:
    return PROFILES.get(feature or "", "chat")


def estimate_tokens(*texts: str) -> int:
    return int(sum(len(t) for t in texts) / CHARS_PER_TOKEN) + 1


# ------------------------------------------------------------------ shared store (Redis, else memory)
class _Store:
    def __init__(self) -> None:
        self._mem: dict[str, tuple[float | None, str]] = {}
        self._lock = threading.Lock()
        self._redis: Any = None
        self._redis_checked_at = 0.0

    def _client(self) -> Any:
        if self._redis is not None:
            return self._redis
        if time.monotonic() - self._redis_checked_at < 30:
            return None
        self._redis_checked_at = time.monotonic()
        try:
            import redis

            c = redis.Redis.from_url(get_settings().redis_url, socket_timeout=0.3, socket_connect_timeout=0.3)
            c.ping()
            self._redis = c
        except Exception:  # noqa: BLE001 - Redis is optional here
            self._redis = None
        return self._redis

    def get(self, key: str) -> str | None:
        c = self._client()
        if c is not None:
            try:
                v = c.get(PREFIX + key)
                return v.decode() if isinstance(v, bytes) else v
            except Exception:  # noqa: BLE001
                self._redis = None
        with self._lock:
            item = self._mem.get(key)
            if item is None:
                return None
            exp, value = item
            if exp is not None and exp < time.time():
                self._mem.pop(key, None)
                return None
            return value

    def set(self, key: str, value: str, ttl_s: int | None = None) -> None:
        c = self._client()
        if c is not None:
            try:
                c.set(PREFIX + key, value, ex=ttl_s)
                return
            except Exception:  # noqa: BLE001
                self._redis = None
        with self._lock:
            self._mem[key] = (time.time() + ttl_s if ttl_s else None, value)

    def incr(self, key: str, field: str, amount: int, ttl_s: int) -> None:
        c = self._client()
        if c is not None:
            try:
                pipe = c.pipeline()
                pipe.hincrby(PREFIX + key, field, int(amount))
                pipe.expire(PREFIX + key, ttl_s)
                pipe.execute()
                return
            except Exception:  # noqa: BLE001
                self._redis = None
        with self._lock:
            exp, raw = self._mem.get(key, (None, "{}"))
            data = json.loads(raw)
            data[field] = int(data.get(field, 0)) + int(amount)
            self._mem[key] = (time.time() + ttl_s, json.dumps(data))

    def hgetall(self, key: str) -> dict[str, int]:
        c = self._client()
        if c is not None:
            try:
                return {(k.decode() if isinstance(k, bytes) else k): int(v) for k, v in c.hgetall(PREFIX + key).items()}
            except Exception:  # noqa: BLE001
                self._redis = None
        raw = self.get(key)
        return {k: int(v) for k, v in json.loads(raw).items()} if raw else {}

    def keys(self, pattern: str) -> list[str]:
        c = self._client()
        if c is not None:
            try:
                return [(k.decode() if isinstance(k, bytes) else k)[len(PREFIX):] for k in c.scan_iter(PREFIX + pattern, count=500)]
            except Exception:  # noqa: BLE001
                self._redis = None
        rx = re.compile("^" + re.escape(pattern).replace(r"\*", ".*") + "$")
        with self._lock:
            return [k for k in self._mem if rx.match(k)]

    def reset(self) -> None:
        """Tests: forget everything this module stored."""
        c = self._client()
        if c is not None:
            try:
                for k in c.scan_iter(PREFIX + "*", count=500):
                    c.delete(k)
            except Exception:  # noqa: BLE001
                log.warning("ai_router_reset_failed")
        with self._lock:
            self._mem.clear()


store = _Store()


# ------------------------------------------------------------------ health
def _hkey(model: str) -> str:
    return f"health:{model}"


def health(model: str) -> dict[str, Any]:
    raw = store.get(_hkey(model))
    return json.loads(raw) if raw else {}


def _save_health(model: str, h: dict[str, Any]) -> None:
    store.set(_hkey(model), json.dumps(h), ttl_s=14 * 24 * 3600)


def record_success(model: str, latency_ms: int | None) -> None:
    if not model:
        return
    h = health(model)
    h["ok"] = int(h.get("ok", 0)) + 1
    h["consecutive"] = 0
    h["cooldown_until"] = None
    h["cooldown_s"] = 0
    if latency_ms:
        prev = h.get("latency_ms")
        h["latency_ms"] = int(latency_ms if prev is None else 0.7 * float(prev) + 0.3 * latency_ms)
    h["last_ok_at"] = datetime.now(UTC).isoformat()
    _save_health(model, h)


def record_failure(model: str, error: str, status: int | None = None, *, soft: bool = False) -> None:
    """A failed attempt. ``soft``: OpenRouter skipped this model before answering with another one."""
    if not model:
        return
    h = health(model)
    h["fail"] = int(h.get("fail", 0)) + 1
    h["consecutive"] = int(h.get("consecutive", 0)) + 1
    h["last_error"] = (error or "")[:200]
    h["last_error_at"] = datetime.now(UTC).isoformat()
    rate_limited = status == 429 or "rate" in (error or "").lower()
    if not soft and (rate_limited or h["consecutive"] >= FAILS_BEFORE_COOLDOWN):
        seconds = min(COOLDOWN_MAX_S, max(COOLDOWN_BASE_S, int(h.get("cooldown_s") or 0) * 2 or COOLDOWN_BASE_S))
        h["cooldown_s"] = seconds
        h["cooldown_until"] = (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()
    _save_health(model, h)


def cooling(model: str) -> bool:
    until = health(model).get("cooldown_until")
    if not until:
        return False
    try:
        return datetime.fromisoformat(until) > datetime.now(UTC)
    except ValueError:
        return False


def reliability(model: str) -> float:
    """0..1, Laplace-smoothed success rate (a new model starts at 0.75)."""
    h = health(model)
    ok, fail = int(h.get("ok", 0)), int(h.get("fail", 0))
    return (ok + 3) / (ok + fail + 4)


def health_table(models: list[str]) -> list[dict[str, Any]]:
    out = []
    for m in models:
        h = health(m)
        ok, fail = int(h.get("ok", 0)), int(h.get("fail", 0))
        out.append({"id": m, "ok": ok, "fail": fail, "success_rate": round(ok / (ok + fail), 3) if ok + fail else None,
                    "latency_ms": h.get("latency_ms"), "cooling": cooling(m), "cooldown_until": h.get("cooldown_until"),
                    "last_error": h.get("last_error"), "last_error_at": h.get("last_error_at"), "last_ok_at": h.get("last_ok_at")})
    return out


def known_models() -> list[str]:
    return sorted(k[len("health:"):] for k in store.keys("health:*"))


# ------------------------------------------------------------------ ranking
def rank(candidates: list[dict[str, Any]], profile: str, need_tokens: int = 0) -> list[dict[str, Any]]:
    """Order catalog entries for a profile. Entries: {id, score, context_length, json, ...}.
    Cooling models go last; models too small for the request are dropped unless nothing else fits."""
    def value(m: dict[str, Any]) -> float:
        s = float(m.get("score") or 0)
        ctx = int(m.get("context_length") or 0)
        if profile == "extract" and m.get("json"):
            s += 6
        if profile == "long":
            s += min(ctx, 400_000) / 25_000
        if profile == "chat":
            s += 2 if ctx >= 64_000 else 0
        r = reliability(m["id"])
        s = s * (0.4 + 0.6 * r)
        lat = health(m["id"]).get("latency_ms")
        if lat:
            s -= min(float(lat) / 4000, 3)
        return s

    fits = [m for m in candidates if not need_tokens or int(m.get("context_length") or 0) >= need_tokens]
    pool = fits or candidates
    ordered = sorted(pool, key=lambda m: -value(m))
    return [m for m in ordered if not cooling(m["id"])] + [m for m in ordered if cooling(m["id"])]


# ------------------------------------------------------------------ token optimisation
_DOTS = re.compile(r"([.·•_\-=*~])\1{4,}")
_SPACES = re.compile(r"[ \t\u00a0]{2,}")
_BLANKS = re.compile(r"\n{3,}")
_PAGE = re.compile(r"\[\[page \d+\]\]")


_PAGE_NO = re.compile(r"^(?:page\s*)?[-–]?\s*\d{1,4}\s*(?:(?:/|sur|of|de)\s*\d{1,4})?\s*[-–]?$", re.IGNORECASE)


def _edge_indexes(lines: list[str]) -> set[int]:
    nonempty = [i for i, ln in enumerate(lines) if ln.strip()]
    n = 2 if len(nonempty) >= 6 else 1
    return set(nonempty[:n] + nonempty[-n:]) if len(nonempty) > 1 else set()


def _strip_repeated_page_edges(text: str) -> tuple[str, int]:
    """Remove page headers / footers: an edge line (first or last lines of a page) repeated word for word on at
    least 3 pages, or a bare page number (« 3 », « Page 3 / 12 »). Body text is never touched."""
    parts = _PAGE.split(text)
    marks = _PAGE.findall(text)
    if len(marks) < 3:
        return text, 0
    pages = parts[1:]
    edges: Counter[str] = Counter()
    for p in pages:
        lines = p.strip("\n").splitlines()
        for ln in {lines[i].strip() for i in _edge_indexes(lines)}:
            if 4 <= len(ln) <= 140:
                edges[ln] += 1
    repeated = {k for k, n in edges.items() if n >= 3}
    removed = 0
    out = [parts[0]]
    for mark, p in zip(marks, pages, strict=False):
        lines = p.strip("\n").splitlines()
        edge_idx = _edge_indexes(lines)
        kept = []
        for i, ln in enumerate(lines):
            if i in edge_idx and (ln.strip() in repeated or _PAGE_NO.match(ln.strip())):
                removed += len(ln)
                continue
            kept.append(ln)
        out.append(mark + "\n" + "\n".join(kept) + "\n\n")
    return "".join(out), removed


def compact(text: str) -> tuple[str, int]:
    """Lossless-for-meaning compaction. Returns (text, characters saved)."""
    before = len(text)
    t = _DOTS.sub(lambda m: m.group(1) * 3, text)
    t = _SPACES.sub(" ", t)
    t = "\n".join(ln.rstrip() for ln in t.splitlines())
    t = _BLANKS.sub("\n\n", t)
    t, _ = _strip_repeated_page_edges(t)
    return t, max(0, before - len(t))


def output_cap(feature: str | None, tier_cap: int, overrides: dict[str, int] | None = None) -> int:
    caps = {**FEATURE_CAPS, **(overrides or {})}
    cap = caps.get(feature or "")
    return min(tier_cap, int(cap)) if cap else tier_cap


def cache_key(tenant_id: Any, version_id: Any, version: int, system: str, user: str) -> str:
    h = hashlib.sha256(f"{tenant_id}|{version_id}|{version}|{system}\x00{user}".encode()).hexdigest()
    return f"cache:{tenant_id}:{h}"


def cache_get(key: str) -> dict[str, Any] | None:
    raw = store.get(key)
    return json.loads(raw) if raw else None


def cache_put(key: str, text: str, tokens: int, model: str, ttl_hours: int, document_id: Any = None) -> None:
    store.set(key, json.dumps({"text": text, "tokens": tokens, "model": model,
                               "document_id": str(document_id) if document_id else None}), ttl_s=max(1, ttl_hours) * 3600)


# ------------------------------------------------------------------ savings counters
def _day(d: datetime | None = None) -> str:
    return (d or datetime.now(UTC)).strftime("%Y%m%d")


def count(field: str, amount: int = 1) -> None:
    if amount:
        store.incr(f"savings:{_day()}", field, amount, ttl_s=40 * 24 * 3600)


def savings(days: int = 30) -> dict[str, Any]:
    total: Counter[str] = Counter()
    series = []
    now = datetime.now(UTC)
    for i in range(days - 1, -1, -1):
        d = now - timedelta(days=i)
        row = store.hgetall(f"savings:{_day(d)}")
        total.update(row)
        series.append({"day": d.strftime("%Y-%m-%d"), **row})
    compact_tokens = int(total.get("compact_chars", 0) / CHARS_PER_TOKEN)
    return {"days": days, "cache_hits": total.get("cache_hits", 0), "cache_tokens": total.get("cache_tokens", 0),
            "compact_tokens": compact_tokens, "rerouted": total.get("rerouted", 0), "truncation_avoided": total.get("truncation_avoided", 0),
            "truncated": total.get("truncated", 0),
            "tokens_saved": total.get("cache_tokens", 0) + compact_tokens, "series": series}
