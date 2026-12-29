import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { RotateCw, ZoomIn, ZoomOut } from "lucide-react";
import { api, fetchBlob } from "@/api/client";
import { Button, Spinner } from "@/components/ui/primitives";
import { cn } from "@/utils/format";

/** Formats the browser cannot display: converted on the server (TIFF → PNG pages, Word → HTML, Excel → tables). */
export const SERVER_PREVIEW_MIME = new Set([
  "image/tiff",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  "application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint", "application/rtf",
  "application/vnd.oasis.opendocument.text", "application/vnd.oasis.opendocument.spreadsheet", "application/vnd.oasis.opendocument.presentation",
]);

type Sheet = { name: string; rows: number; truncated: boolean; html: string };
type Slide = { number: number; title: string; lines: string[] };
type PreviewData =
  | { kind: "pages"; pages: number; truncated: boolean; version: number }
  | { kind: "pdf"; pages: number; version: number }
  | { kind: "html"; html: string; version: number }
  | { kind: "sheets"; sheets: Sheet[]; truncated: boolean; version: number }
  | { kind: "slides"; slides: Slide[]; version: number }
  | { kind: "unsupported"; version: number };

// Rendered in a sandboxed iframe with no script permission and a strict CSP: converted Office content never runs code.
const FRAME_HEAD = `<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">`;
const DOC_CSS = `body{font:15px/1.6 system-ui,-apple-system,Segoe UI,sans-serif;color:#1e293b;background:#f1f5f9;margin:0;padding:24px}
.page{max-width:820px;margin:0 auto;background:#fff;padding:56px 64px;box-shadow:0 2px 12px rgba(15,23,42,.08);border-radius:4px}
h1,h2,h3{line-height:1.25;color:#0f172a}table{border-collapse:collapse;margin:12px 0}td,th{border:1px solid #cbd5e1;padding:4px 8px}
td p,th p{margin:0}img{max-width:100%}a{color:#1d4ed8}@media(max-width:640px){body{padding:8px}.page{padding:24px 20px}}`;
const SHEET_CSS = `body{margin:0;font:13px system-ui,-apple-system,Segoe UI,sans-serif;color:#0f172a;background:#fff}
table{border-collapse:collapse}th,td{border:1px solid #e2e8f0;padding:3px 8px;white-space:nowrap;max-width:420px;overflow:hidden;text-overflow:ellipsis}
thead th{position:sticky;top:0;background:#f1f5f9;color:#64748b;font-weight:500;z-index:1}tbody th{position:sticky;left:0;background:#f8fafc;color:#94a3b8;font-weight:400;text-align:right}
td.num{text-align:right;font-variant-numeric:tabular-nums}`;

function frameDoc(css: string, body: string) {
  return `<!doctype html><html><head>${FRAME_HEAD}<style>${css}</style></head><body>${body}</body></html>`;
}

export function ServerPreview({ documentId, version }: { documentId: string; version: number }) {
  const q = useQuery({
    queryKey: ["preview", documentId, version],
    queryFn: () => api<PreviewData>(`/documents/${documentId}/preview`, { query: { version } }),
    staleTime: Infinity,
    retry: false,
  });
  if (q.isLoading)
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
        <Spinner className="size-6" /> Préparation de l'aperçu…
      </div>
    );
  if (q.error) return <div className="p-8 text-center text-sm text-destructive">{(q.error as Error).message}</div>;
  const data = q.data!;
  if (data.kind === "pdf") return <OfficePdf documentId={documentId} version={version} />;
  if (data.kind === "pages") return <TiffPages documentId={documentId} version={version} count={data.pages} truncated={data.truncated} />;
  if (data.kind === "html")
    return <iframe title="Aperçu du document" sandbox="allow-popups allow-popups-to-escape-sandbox" srcDoc={frameDoc(DOC_CSS, `<div class="page">${data.html}</div>`)} className="h-full w-full border-0" />;
  if (data.kind === "sheets") return <Sheets sheets={data.sheets} />;
  if (data.kind === "slides") return <Slides slides={data.slides} />;
  return <div className="p-8 text-center text-sm text-muted-foreground">Aperçu non disponible pour ce format.</div>;
}

/** Office / OpenDocument rendered as PDF by LibreOffice on the server: same layout as in Office. */
function OfficePdf({ documentId, version }: { documentId: string; version: number }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    fetchBlob(`/documents/${documentId}/preview/pdf`, { version })
      .then((blob) => { if (!cancelled) { objectUrl = URL.createObjectURL(new Blob([blob], { type: "application/pdf" })); setUrl(objectUrl); } })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => { cancelled = true; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [documentId, version]);
  if (error) return <div className="p-8 text-center text-sm text-destructive">{error}</div>;
  if (!url) return <div className="flex h-full items-center justify-center"><Spinner className="size-6" /></div>;
  return <iframe title="Aperçu du document" src={`${url}#toolbar=1&view=FitH`} className="h-full w-full border-0" />;
}

function TiffPages({ documentId, version, count, truncated }: { documentId: string; version: number; count: number; truncated: boolean }) {
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-1 border-b bg-card px-3 py-1.5">
        <Button variant="ghost" size="icon" aria-label="Zoom arrière" onClick={() => setZoom((z) => Math.max(0.25, z - 0.25))}><ZoomOut /></Button>
        <span className="tabular w-12 text-center text-xs">{Math.round(zoom * 100)} %</span>
        <Button variant="ghost" size="icon" aria-label="Zoom avant" onClick={() => setZoom((z) => Math.min(4, z + 0.25))}><ZoomIn /></Button>
        <Button variant="ghost" size="icon" aria-label="Pivoter" onClick={() => setRotation((r) => (r + 90) % 360)}><RotateCw /></Button>
        <span className="ml-auto text-xs text-muted-foreground">{count} page{count > 1 ? "s" : ""}{truncated ? " (aperçu limité)" : ""}</span>
      </div>
      <div className="flex-1 overflow-auto bg-muted/40 p-4 sm:p-6">
        <div className="mx-auto flex flex-col items-center gap-4" style={{ width: `${zoom * 100}%`, maxWidth: zoom <= 1 ? 900 : undefined }}>
          {Array.from({ length: count }, (_, i) => (
            <LazyPage key={i} documentId={documentId} version={version} page={i + 1} rotation={rotation} />
          ))}
        </div>
      </div>
    </div>
  );
}

function LazyPage({ documentId, version, page, rotation }: { documentId: string; version: number; page: number; rotation: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(page <= 2);
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (visible || !ref.current) return;
    const io = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) setVisible(true); }, { rootMargin: "600px" });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [visible]);
  useEffect(() => {
    if (!visible) return;
    let objectUrl: string | null = null;
    let cancelled = false;
    fetchBlob(`/documents/${documentId}/preview/pages/${page}`, { version })
      .then((b) => { if (!cancelled) { objectUrl = URL.createObjectURL(b); setUrl(objectUrl); } })
      .catch(() => undefined);
    return () => { cancelled = true; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [visible, documentId, version, page]);
  return (
    <div ref={ref} className="w-full">
      {url ? (
        <img src={url} alt={`Page ${page}`} className="w-full bg-white shadow-lg transition-transform" style={{ transform: `rotate(${rotation}deg)` }} />
      ) : (
        <div className="flex aspect-[1/1.41] w-full items-center justify-center bg-card shadow"><Spinner className="size-5" /></div>
      )}
      <p className="mt-1 text-center text-[11px] text-muted-foreground">Page {page}</p>
    </div>
  );
}

function Sheets({ sheets }: { sheets: Sheet[] }) {
  const [active, setActive] = useState(0);
  const sheet = sheets[active];
  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1">
        {sheet?.html ? (
          <iframe title={`Feuille ${sheet.name}`} sandbox="" srcDoc={frameDoc(SHEET_CSS, sheet.html)} className="h-full w-full border-0 bg-white" />
        ) : (
          <div className="p-8 text-center text-sm text-muted-foreground">Feuille vide.</div>
        )}
      </div>
      <div className="flex items-center gap-1 overflow-x-auto border-t bg-card px-2 py-1" role="tablist">
        {sheets.map((s, i) => (
          <button key={s.name + i} role="tab" aria-selected={i === active} onClick={() => setActive(i)}
                  className={cn("shrink-0 rounded px-3 py-1 text-xs", i === active ? "bg-primary/10 font-medium text-primary" : "text-muted-foreground hover:bg-accent")}>
            {s.name}
          </button>
        ))}
        {sheet?.truncated && <span className="ml-auto shrink-0 text-[11px] text-muted-foreground">Aperçu limité aux 1 000 premières lignes et 50 colonnes</span>}
      </div>
    </div>
  );
}

function Slides({ slides }: { slides: Slide[] }) {
  return (
    <div className="h-full overflow-auto bg-muted/40 p-4 sm:p-6">
      <div className="mx-auto flex max-w-3xl flex-col gap-4">
        {slides.map((s) => (
          <section key={s.number} className="aspect-video overflow-hidden rounded-lg border bg-card p-6 shadow-sm">
            <p className="text-[11px] text-muted-foreground">Diapositive {s.number}</p>
            <h3 className="mt-1 text-lg font-semibold">{s.title || "Sans titre"}</h3>
            <ul className="mt-3 list-disc space-y-1 pl-5 text-sm">{s.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
          </section>
        ))}
        {slides.length === 0 && <p className="text-center text-sm text-muted-foreground">Présentation vide.</p>}
      </div>
    </div>
  );
}
