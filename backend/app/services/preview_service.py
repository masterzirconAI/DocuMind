"""Browser previews for formats the browser cannot display natively.

* TIFF (single or multi-page) → one PNG per page.
* DOCX → HTML (mammoth), links and images sanitised; rendered client-side in a script-less sandboxed iframe.
* XLSX → one HTML table per sheet (values, not formulas), bounded in rows and columns.
* PPTX → the text of each slide.
* Every Office / OpenDocument / RTF file → a faithful PDF rendered by LibreOffice (headless) when it is installed
  (it is, in the Docker image): layout, fonts, tables, images, slides and sheets look as in Office. The lightweight
  converters above remain the fallback for OOXML when LibreOffice is absent or fails.

Results are cached on local disk, keyed by the tenant and the version's SHA-256 (content-addressed:
a new version gets a new key, identical content is converted once). The cache is only an optimisation —
each API instance rebuilds what it lacks.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from app.core.errors import NotFound, ValidationFailed
from app.core.logging import get_logger
from app.storage.providers import get_storage

log = get_logger(__name__)

TIFF = "image/tiff"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
LEGACY_OFFICE = {"application/msword": ".doc", "application/vnd.ms-excel": ".xls", "application/vnd.ms-powerpoint": ".ppt",
                 "application/vnd.oasis.opendocument.text": ".odt", "application/vnd.oasis.opendocument.spreadsheet": ".ods",
                 "application/vnd.oasis.opendocument.presentation": ".odp", "application/rtf": ".rtf"}
OFFICE = {DOCX: ".docx", XLSX: ".xlsx", PPTX: ".pptx", **LEGACY_OFFICE}
SUPPORTED = {TIFF, *OFFICE}
SOFFICE_TIMEOUT = 120

MAX_TIFF_PAGES = 200
MAX_PAGE_WIDTH = 1800
MAX_SHEETS = 20
MAX_ROWS = 1000
MAX_COLS = 50
CACHE_FORMAT = "2"  # bump to invalidate every cached preview after a converter change


def cache_root() -> Path:
    root = Path(tempfile.gettempdir()) / "documind-previews"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _cache_dir(tenant_id: uuid.UUID, sha256: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValidationFailed("Invalid checksum")
    return cache_root() / str(tenant_id) / f"{sha256}-{CACHE_FORMAT}"


def is_supported(mime_type: str) -> bool:
    return mime_type in SUPPORTED


# ----------------------------------------------------------------------------- converters
def _tiff_pages(src: Path, out: Path) -> dict[str, Any]:
    from PIL import Image, ImageSequence

    count = 0
    with Image.open(src) as im:
        for idx, frame in enumerate(ImageSequence.Iterator(im), start=1):
            if idx > MAX_TIFF_PAGES:
                break
            page = frame.convert("L" if frame.mode in ("1", "L", "I;16", "I") else "RGB")
            if page.width > MAX_PAGE_WIDTH:
                page = page.resize((MAX_PAGE_WIDTH, round(page.height * MAX_PAGE_WIDTH / page.width)))
            page.save(out / f"page-{idx}.png", format="PNG")
            count = idx
    if count == 0:
        raise ValidationFailed("The TIFF file contains no page", code="preview_failed")
    return {"kind": "pages", "pages": count, "truncated": count >= MAX_TIFF_PAGES}


_HREF = re.compile(r'href="([^"]*)"')
_SRC = re.compile(r'src="([^"]*)"')


def _sanitise_html(markup: str) -> str:
    def href(m: re.Match[str]) -> str:
        url = html.unescape(m.group(1)).strip()
        ok = url.lower().startswith(("http://", "https://", "mailto:", "#"))
        return f'href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer"' if ok else 'href="#"'

    def src(m: re.Match[str]) -> str:
        url = m.group(1)
        return m.group(0) if re.match(r"data:image/(png|jpe?g|gif|bmp|webp);base64,", url) else 'src=""'

    markup = re.sub(r"<\s*/?\s*(script|iframe|object|embed|style|link|meta)\b[^>]*>", "", markup, flags=re.I)
    markup = re.sub(r"\son\w+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", markup, flags=re.I)
    return _SRC.sub(src, _HREF.sub(href, markup))


def _docx_html(src: Path) -> dict[str, Any]:
    import mammoth

    with src.open("rb") as fh:
        result = mammoth.convert_to_html(fh)
    return {"kind": "html", "html": _sanitise_html(result.value),
            "warnings": len(result.messages)}


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        text = value.isoformat(sep=" ") if hasattr(value, "hour") else value.isoformat()
        return text.removesuffix(" 00:00:00")
    if isinstance(value, float):
        return f"{value:,.10g}".replace(",", " ") if abs(value) >= 1000 else f"{value:.10g}"
    return str(value)


def _xlsx_sheets(src: Path) -> dict[str, Any]:
    from openpyxl import load_workbook

    wb = load_workbook(src, read_only=True, data_only=True)
    sheets: list[dict[str, Any]] = []
    try:
        for ws in wb.worksheets[:MAX_SHEETS]:
            rows: list[list[str]] = []
            truncated = False
            for idx, row in enumerate(ws.iter_rows(values_only=True)):
                if idx >= MAX_ROWS:
                    truncated = True
                    break
                cells = [_cell(v) for v in row[:MAX_COLS]]
                truncated = truncated or len(row) > MAX_COLS
                rows.append(cells)
            while rows and not any(rows[-1]):
                rows.pop()
            width = max((max((i + 1 for i, c in enumerate(r) if c), default=0) for r in rows), default=0)
            head = "".join(f"<th>{_col_name(i)}</th>" for i in range(width))
            body = "".join(
                f"<tr><th>{n}</th>" + "".join(
                    f'<td class="{"num" if _is_num(c) else ""}">{html.escape(c)}</td>' for c in (r + [""] * width)[:width]
                ) + "</tr>"
                for n, r in enumerate(rows, start=1)
            )
            sheets.append({
                "name": ws.title,
                "rows": len(rows),
                "truncated": truncated,
                "html": f"<table><thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table>" if rows else "",
            })
    finally:
        wb.close()
    return {"kind": "sheets", "sheets": sheets, "truncated": len(wb.sheetnames) > MAX_SHEETS}


def _is_num(text: str) -> bool:
    return bool(re.fullmatch(r"-?[\d\s]+([.,]\d+)?(e[+-]?\d+)?%?", text.strip(), flags=re.I)) if text else False


def _col_name(i: int) -> str:
    name = ""
    i += 1
    while i:
        i, rem = divmod(i - 1, 26)
        name = chr(65 + rem) + name
    return name


def _pptx_slides(src: Path) -> dict[str, Any]:
    import zipfile

    slides: list[dict[str, Any]] = []
    with zipfile.ZipFile(src) as zf:
        names = sorted((n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                       key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
        for idx, name in enumerate(names, start=1):
            xml = zf.read(name).decode("utf-8", errors="replace")
            paragraphs = []
            for para in re.findall(r"<a:p>(.*?)</a:p>", xml, flags=re.S):
                text = "".join(html.unescape(t) for t in re.findall(r"<a:t>([^<]*)</a:t>", para)).strip()
                if text:
                    paragraphs.append(text)
            slides.append({"number": idx, "title": paragraphs[0] if paragraphs else "", "lines": paragraphs[1:]})
    return {"kind": "slides", "slides": slides}


def soffice_path() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice")


def _office_pdf(src: Path, out: Path) -> dict[str, Any]:
    """LibreOffice headless → PDF. A private profile per conversion lets several run at the same time."""
    import subprocess

    exe = soffice_path()
    if not exe:
        raise RuntimeError("LibreOffice not installed")
    profile = Path(tempfile.mkdtemp(prefix="lo-profile-"))
    try:
        subprocess.run([exe, f"-env:UserInstallation=file://{profile}", "--headless", "--norestore", "--nolockcheck",
                        "--convert-to", "pdf", "--outdir", str(out), str(src)],
                       check=True, timeout=SOFFICE_TIMEOUT, capture_output=True)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    pdf = out / (src.stem + ".pdf")
    if not pdf.exists() or pdf.stat().st_size == 0:
        raise RuntimeError("LibreOffice produced no PDF")
    pdf.rename(out / "document.pdf")
    pages = 0
    try:
        from pypdf import PdfReader

        pages = len(PdfReader(str(out / "document.pdf")).pages)
    except Exception:  # noqa: BLE001, S110 — the count is informative only
        pass
    return {"kind": "pdf", "pages": pages, "renderer": "libreoffice"}


_CONVERTERS = {DOCX: _docx_html, XLSX: _xlsx_sheets, PPTX: _pptx_slides}


# ----------------------------------------------------------------------------- public API
def build(tenant_id: uuid.UUID, *, sha256: str, mime_type: str, storage_provider: str | None,
          storage_path: str) -> dict[str, Any]:
    """Return the preview manifest, converting (and caching) the version if needed."""
    if not is_supported(mime_type):
        return {"kind": "unsupported"}
    target = _cache_dir(tenant_id, sha256)
    manifest = target / "manifest.json"
    if manifest.exists():
        return json.loads(manifest.read_text(encoding="utf-8"))

    work = Path(tempfile.mkdtemp(prefix="documind-preview-"))
    try:
        src = work / ("source" + ({TIFF: ".tiff"} | OFFICE)[mime_type])
        with src.open("wb") as fh:
            for chunk in get_storage(storage_provider).iter_chunks(storage_path):
                fh.write(chunk)
        out = work / "out"
        out.mkdir()
        try:
            data = None
            if mime_type in OFFICE and soffice_path():
                try:
                    data = _office_pdf(src, out)
                except Exception as exc:  # noqa: BLE001 — fall back to the lightweight converter when there is one
                    log.warning("preview.libreoffice_failed", mime_type=mime_type, error=str(exc)[:300])
                    if mime_type not in _CONVERTERS:
                        raise
            if data is None:
                if mime_type in LEGACY_OFFICE:
                    raise ValidationFailed("L'aperçu de ce format demande LibreOffice sur le serveur", code="preview_unavailable")
                data = _tiff_pages(src, out) if mime_type == TIFF else _CONVERTERS[mime_type](src)
        except ValidationFailed:
            raise
        except Exception as exc:  # noqa: BLE001 — corrupt or exotic file: report it instead of a 500
            log.warning("preview.failed", mime_type=mime_type, error=str(exc)[:300])
            raise ValidationFailed("This file could not be converted for preview", code="preview_failed") from exc
        (out / "manifest.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            try:
                out.rename(target)
            except OSError:  # concurrent conversion won the race, or cross-device temp dir
                if not target.exists():
                    shutil.copytree(out, target)
        return data
    finally:
        shutil.rmtree(work, ignore_errors=True)


def pdf_path(tenant_id: uuid.UUID, sha256: str) -> Path:
    path = _cache_dir(tenant_id, sha256) / "document.pdf"
    if not path.exists():
        raise NotFound("Preview PDF not found")
    return path


def page_path(tenant_id: uuid.UUID, sha256: str, page: int) -> Path:
    path = _cache_dir(tenant_id, sha256) / f"page-{int(page)}.png"
    if not path.exists():
        raise NotFound("Preview page not found")
    return path
