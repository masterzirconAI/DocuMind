/** Alternative ways to display a list of documents: SharePoint-style list, Windows-style icons, web cards with a preview. */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { File, FileImage, FileSpreadsheet, FileText, FileType2, LayoutGrid, LayoutList, List, Rows3, type LucideIcon } from "lucide-react";
import { fetchBlob } from "@/api/client";
import { startDocDrag } from "@/features/documents/dnd";
import type { DocumentSummary } from "@/types/api";
import { cn, formatBytes, formatDate } from "@/utils/format";
import { Skeleton } from "@/components/ui/primitives";

export type DisplayMode = "details" | "sharepoint" | "icons" | "cards";
export const DISPLAY_MODES: { value: DisplayMode; label: string; icon: LucideIcon }[] = [
  { value: "details", label: "Détails", icon: Rows3 },
  { value: "sharepoint", label: "Liste (SharePoint)", icon: List },
  { value: "icons", label: "Icônes (Windows)", icon: LayoutGrid },
  { value: "cards", label: "Cartes (web)", icon: LayoutList },
];
const KEY = "doctasens-doc-display";
export function useDisplayMode(): [DisplayMode, (m: DisplayMode) => void] {
  const [mode, setMode] = useState<DisplayMode>(() => { try { return (localStorage.getItem(KEY) as DisplayMode) || "details"; } catch { return "details"; } });
  return [mode, (m) => { setMode(m); try { localStorage.setItem(KEY, m); } catch { /* storage unavailable */ } }];
}

export function DisplaySwitch({ value, onChange }: { value: DisplayMode; onChange: (m: DisplayMode) => void }) {
  return (
    <div role="radiogroup" aria-label="Affichage" className="inline-flex rounded-lg border bg-card p-0.5">
      {DISPLAY_MODES.map(({ value: v, label, icon: Icon }) => (
        <button key={v} type="button" role="radio" aria-checked={value === v} title={label} aria-label={label} onClick={() => onChange(v)}
                className={cn("rounded-md p-1.5 transition", value === v ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
          <Icon className="size-4" />
        </button>
      ))}
    </div>
  );
}

function iconFor(d: DocumentSummary): { Icon: LucideIcon; tone: string } {
  const m = d.mime_type;
  if (m === "application/pdf") return { Icon: FileType2, tone: "text-red-600 bg-red-500/10" };
  if (m.startsWith("image/")) return { Icon: FileImage, tone: "text-violet-600 bg-violet-500/10" };
  if (m.includes("sheet") || m.includes("excel") || m === "text/csv") return { Icon: FileSpreadsheet, tone: "text-emerald-600 bg-emerald-500/10" };
  if (m.includes("word") || m.startsWith("text/")) return { Icon: FileText, tone: "text-blue-600 bg-blue-500/10" };
  return { Icon: File, tone: "text-slate-600 bg-slate-500/10" };
}

const STATUS: Record<string, string> = { published: "Publié", pending_validation: "À valider", processing: "En traitement", failed: "Échec", rejected: "Rejeté",
                                         uploaded: "Importé", archived: "Archivé" };

function Thumb({ d }: { d: DocumentSummary }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (d.mime_type !== "application/pdf" || !d.page_count) return;
    let live = true, made: string | null = null;
    fetchBlob(`/documents/${d.id}/pages/1/thumbnail`, { width: 320 }).then((b) => { if (live) { made = URL.createObjectURL(b); setUrl(made); } }).catch(() => setFailed(true));
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [d.id, d.mime_type, d.page_count]);
  const { Icon, tone } = iconFor(d);
  if (url) return <img src={url} alt="" className="h-40 w-full object-cover object-top" />;
  return <div className={cn("flex h-40 w-full items-center justify-center", tone)}>{d.mime_type === "application/pdf" && !failed && d.page_count ? <Skeleton className="h-full w-full" /> : <Icon className="size-12" />}</div>;
}

export function DocumentGallery({ mode, items, loading, selected, onToggle }: {
  mode: Exclude<DisplayMode, "details">; items?: DocumentSummary[]; loading: boolean; selected?: Set<string>; onToggle?: (id: string) => void;
}) {
  if (loading) return <div className="grid gap-3 p-4 sm:grid-cols-3 lg:grid-cols-5">{Array.from({ length: 10 }, (_, i) => <Skeleton key={i} className="h-28" />)}</div>;
  if (!items?.length) return null;
  const check = (d: DocumentSummary) => onToggle && (
    <input type="checkbox" aria-label={`Sélectionner ${d.title}`} checked={selected?.has(d.id) ?? false} onChange={() => onToggle(d.id)}
           onClick={(e) => e.stopPropagation()} className="size-4 accent-[hsl(var(--primary))]" />
  );
  if (mode === "sharepoint") {
    return (
      <div className="text-sm">
        <div className="grid grid-cols-[32px_minmax(0,1fr)_160px_140px_110px] gap-3 border-b px-4 py-2 text-xs text-muted-foreground max-md:hidden">
          <span /><span>Nom</span><span>Modifié</span><span>Type</span><span className="text-right">Taille</span>
        </div>
        {items.map((d) => {
          const { Icon, tone } = iconFor(d);
          return (
            <div key={d.id} draggable onDragStart={(e) => startDocDrag(e, d.id, d.title, selected)} className={cn("grid grid-cols-[32px_minmax(0,1fr)] items-center gap-3 border-b px-4 py-2 hover:bg-muted/40 md:grid-cols-[32px_minmax(0,1fr)_160px_140px_110px]",
                                          selected?.has(d.id) && "bg-primary/5")}>
              <span className="flex items-center gap-2">{check(d)}</span>
              <Link to={`/documents/${d.id}`} className="flex min-w-0 items-center gap-2.5 hover:underline">
                <span className={cn("flex size-7 shrink-0 items-center justify-center rounded", tone)}><Icon className="size-4" /></span>
                <span className="truncate">{d.title}</span>
              </Link>
              <span className="text-xs text-muted-foreground max-md:hidden">{formatDate(d.updated_at ?? d.created_at)}</span>
              <span className="truncate text-xs max-md:hidden">{d.document_type?.name ?? "Non classé"}</span>
              <span className="text-right text-xs tabular-nums text-muted-foreground max-md:hidden">{formatBytes(d.file_size)}</span>
            </div>
          );
        })}
      </div>
    );
  }
  if (mode === "icons") {
    return (
      <div className="grid grid-cols-[repeat(auto-fill,minmax(120px,1fr))] gap-1 p-4">
        {items.map((d) => {
          const { Icon, tone } = iconFor(d);
          return (
            <div key={d.id} draggable onDragStart={(e) => startDocDrag(e, d.id, d.title, selected)} className={cn("group relative flex flex-col items-center rounded-lg p-3 text-center hover:bg-muted/60", selected?.has(d.id) && "bg-primary/10 ring-1 ring-primary/30")}>
              <span className="absolute left-2 top-2 opacity-0 transition group-hover:opacity-100 has-[:checked]:opacity-100">{check(d)}</span>
              <Link to={`/documents/${d.id}`} className="flex flex-col items-center gap-2" title={d.title}>
                <span className={cn("flex size-16 items-center justify-center rounded-xl", tone)}><Icon className="size-9" /></span>
                <span className="line-clamp-2 break-all text-xs leading-tight">{d.title}</span>
              </Link>
            </div>
          );
        })}
      </div>
    );
  }
  return (
    <div className="grid gap-4 p-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
      {items.map((d) => (
        <div key={d.id} draggable onDragStart={(e) => startDocDrag(e, d.id, d.title, selected)} className={cn("overflow-hidden rounded-xl border bg-card transition hover:shadow-md", selected?.has(d.id) && "ring-2 ring-primary/40")}>
          <Link to={`/documents/${d.id}`} className="block border-b bg-muted/30"><Thumb d={d} /></Link>
          <div className="p-3">
            <div className="flex items-start gap-2">
              <Link to={`/documents/${d.id}`} className="min-w-0 flex-1 truncate font-medium hover:underline" title={d.title}>{d.title}</Link>
              {check(d)}
            </div>
            <p className="mt-1 truncate text-xs text-muted-foreground">{d.document_type?.name ?? "Non classé"} · {formatDate(d.created_at)}</p>
            <span className="mt-2 inline-block rounded-full bg-muted px-2 py-0.5 text-[11px]">{d.on_hold ? "En attente" : STATUS[d.status] ?? d.status}</span>
          </div>
        </div>
      ))}
    </div>
  );
}
