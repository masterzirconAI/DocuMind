"""Videos and audio recordings: the speech is transcribed, the transcript becomes the document's text (searchable, read by
Lina, used to classify the document and fill its metadata), and the AI writes a short synthesis kept as a note.

Transcription needs ffmpeg (audio extraction) and a speech-to-text model reachable through an OpenAI-compatible
``/audio/transcriptions`` endpoint: OpenAI (whisper-1), Azure OpenAI, Groq (whisper-large-v3), a local Whisper server…
The administrator chooses the provider and the model in Intelligence IA (setting ``media.transcription``); without it the
step is recorded « not configured » — nothing is invented.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AIProvider, Document

MEDIA_PREFIXES = ("video/", "audio/")
KEY = "media.transcription"
MAX_AUDIO_BYTES = 24 * 1024 * 1024  # OpenAI-style limit (25 MB)
transport: httpx.BaseTransport | None = None  # tests


class TranscriptionUnavailable(Exception):
    pass


def is_media(mime: str | None) -> bool:
    return bool(mime) and mime.startswith(MEDIA_PREFIXES)


def config(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    from app.services.ai_service import get_setting

    v = get_setting(db, tenant_id, KEY, {}) or {}
    return v if isinstance(v, dict) else {}


def _provider(db: Session, tenant_id: uuid.UUID) -> tuple[AIProvider, str]:
    cfg = config(db, tenant_id)
    q = select(AIProvider).where(AIProvider.tenant_id == tenant_id, AIProvider.is_active.is_(True))
    from app.services import openrouter_service as orr

    rows = [p for p in db.scalars(q) if not orr.is_managed(p)]  # OpenRouter has no speech-to-text endpoint
    chosen = next((p for p in rows if str(p.id) == str(cfg.get("provider_id"))), None)
    if chosen is None:
        chosen = next((p for p in rows if p.kind.value in ("openai", "azure_openai", "openai_compatible")), None)
    if chosen is None:
        raise TranscriptionUnavailable("Aucun fournisseur de transcription (OpenAI, Azure OpenAI ou compatible) n'est configuré")
    return chosen, str(cfg.get("model") or ("whisper-large-v3" if "groq" in (chosen.base_url or "") else "whisper-1"))


def _audio(path: Path, workdir: Path) -> Path:
    if shutil.which("ffmpeg") is None:
        raise TranscriptionUnavailable("ffmpeg n'est pas installé sur le serveur")
    out = workdir / "audio.mp3"
    # mono 16 kHz at 32 kb/s: about 14 MB per hour, under the usual 25 MB limit up to ~1 h 40
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "32k", str(out)],
                   check=True, timeout=1800)
    if out.stat().st_size > MAX_AUDIO_BYTES:
        trimmed = workdir / "audio-trim.mp3"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-t", "5400", "-c", "copy", str(trimmed)], check=True, timeout=600)
        return trimmed
    return out


def transcribe(db: Session, doc: Document, path: Path) -> dict[str, Any]:
    from app.services.ai_service import provider_config

    provider, model = _provider(db, doc.tenant_id)
    cfg = provider_config(provider)
    with tempfile.TemporaryDirectory(prefix="documind-media-") as tmp:
        audio = _audio(path, Path(tmp))
        if cfg.kind == "azure_openai":
            url = f"{(cfg.base_url or '').rstrip('/')}/openai/deployments/{model}/audio/transcriptions?api-version={cfg.api_version or '2024-06-01'}"
            headers = {"api-key": cfg.api_key or ""}
        else:
            url = f"{(cfg.base_url or 'https://api.openai.com/v1').rstrip('/')}/audio/transcriptions"
            headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
        with httpx.Client(timeout=600.0, transport=transport) as cli, audio.open("rb") as fh:
            r = cli.post(url, headers=headers, data={"model": model, "response_format": "verbose_json"},
                         files={"file": (audio.name, fh, "audio/mpeg")})
    if r.status_code >= 400:
        raise TranscriptionUnavailable(f"Transcription refusée par le fournisseur ({r.status_code}) : {r.text[:200]}")
    data = r.json()
    segments = [{"start": round(float(s.get("start", 0)), 1), "end": round(float(s.get("end", 0)), 1), "text": str(s.get("text", "")).strip()}
                for s in data.get("segments") or []]
    text = str(data.get("text") or " ".join(s["text"] for s in segments)).strip()
    return {"text": text, "segments": segments[:5000], "duration": data.get("duration"), "language": data.get("language"),
            "provider": provider.name, "model": model}


def _ts(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def transcript_pages(result: dict[str, Any]) -> list[tuple[int, str]]:
    """Transcript split into « pages » of about 3 000 characters, each line prefixed with its time code."""
    lines = [f"[{_ts(s['start'])}] {s['text']}" for s in result["segments"]] or [result["text"]]
    pages, cur = [], ""
    for line in lines:
        if len(cur) + len(line) > 3000 and cur:
            pages.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        pages.append(cur)
    return list(enumerate(pages, start=1)) or [(1, "")]


def write_synthesis(db: Session, doc: Document) -> str | None:
    """A short synthesis of the recording, kept as a shared note on the document (when an AI provider answers)."""
    from app.ai.document_ai import summarize
    from app.models import DocumentComment

    author = doc.owner_id
    if author is None:
        return None
    try:
        out = summarize(db, doc, user_id=author)
    except Exception:  # noqa: BLE001 — the transcript is kept even if the synthesis fails
        return None
    data = out.get("result") if isinstance(out.get("result"), dict) else {}
    parts = [str(data.get("summary") or out.get("raw") or "").strip()]
    if isinstance(data.get("key_points"), list):
        parts += [f"• {x}" for x in data["key_points"][:10]]
    text = "\n".join(p for p in parts if p).strip()
    if not text:
        return None
    db.add(DocumentComment(tenant_id=doc.tenant_id, document_id=doc.id, author_id=author, kind="note", private=False,
                           body=f"Synthèse de l'enregistrement (IA)\n\n{text}", mentions=[]))
    return text
