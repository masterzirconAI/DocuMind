/** Coloured sticky notes laid over the pages of a document (red, yellow, white). They are stored apart from the file:
 * the document and its checksum never change. Click on a page to place a note; drag a note to move it. */
import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { StickyNote, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { api, fetchBlob } from "@/api/client";
import { useCan } from "@/stores/session";
import type { DocumentDetail } from "@/types/api";
import { cn } from "@/utils/format";
import { Button, Spinner, Textarea } from "@/components/ui/primitives";

type Color = "red" | "yellow" | "white";
interface Note { id: string; kind: string; body: string; page: number | null; color: Color | null; pos_x: number | null; pos_y: number | null; author_name: string | null; mine: boolean; created_at: string }
const COLORS: Record<Color, { label: string; cls: string; dot: string }> = {
  red: { label: "Rouge", cls: "bg-red-100 border-red-400 text-red-950", dot: "bg-red-500" },
  yellow: { label: "Jaune", cls: "bg-yellow-100 border-yellow-400 text-yellow-950", dot: "bg-yellow-400" },
  white: { label: "Blanc", cls: "bg-white border-slate-300 text-slate-900", dot: "bg-white ring-1 ring-slate-300" },
};

function PageImage({ doc, page }: { doc: DocumentDetail; page: number }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let live = true, made: string | null = null;
    const load = doc.mime_type === "application/pdf" ? fetchBlob(`/documents/${doc.id}/pages/${page}/thumbnail`, { width: 1000 })
      : fetchBlob(`/documents/${doc.id}/download`, { inline: true });
    load.then((b) => { if (live) { made = URL.createObjectURL(b); setUrl(made); } }).catch(() => setUrl(""));
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [doc.id, doc.mime_type, page]);
  if (url === null) return <div className="flex aspect-[1/1.41] items-center justify-center bg-muted/40"><Spinner /></div>;
  if (!url) return <div className="flex aspect-[1/1.41] items-center justify-center bg-muted/40 text-sm text-muted-foreground">Aperçu de la page indisponible</div>;
  return <img src={url} alt={`Page ${page}`} className="block w-full select-none" draggable={false} />;
}

export function StickyNotesView({ doc }: { doc: DocumentDetail }) {
  const qc = useQueryClient();
  const can = useCan();
  const key = ["comments", doc.id];
  const { data = [] } = useQuery({ queryKey: key, queryFn: () => api<Note[]>(`/documents/${doc.id}/comments`) });
  const notes = data.filter((n) => n.color);
  const [color, setColor] = useState<Color>("yellow");
  const [draft, setDraft] = useState<{ page: number; x: number; y: number; text: string } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const drag = useRef<{ id: string; page: number; el: HTMLElement; moved: boolean } | null>(null);
  const allowed = can("document:update");
  const pages = doc.mime_type === "application/pdf" ? Math.max(1, Math.min(doc.page_count ?? 1, 30)) : 1;
  const refresh = () => qc.invalidateQueries({ queryKey: key });

  const place = (e: React.MouseEvent<HTMLDivElement>, page: number) => {
    if (!allowed || drag.current) return;
    const r = e.currentTarget.getBoundingClientRect();
    setDraft({ page, x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height, text: "" });
  };
  const save = async () => {
    if (!draft?.text.trim()) return;
    try { await api(`/documents/${doc.id}/comments`, { method: "POST", body: { body: draft.text, color, page: draft.page, pos_x: draft.x, pos_y: draft.y } }); setDraft(null); refresh(); }
    catch (e) { toast.error((e as Error).message); }
  };
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    const r = e.currentTarget.getBoundingClientRect();
    d.moved = true;
    d.el.style.left = `${Math.min(0.97, Math.max(0, (e.clientX - r.left) / r.width)) * 100}%`;
    d.el.style.top = `${Math.min(0.97, Math.max(0, (e.clientY - r.top) / r.height)) * 100}%`;
  };
  const onPointerUp = async (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    if (!d) return;
    drag.current = null;
    if (!d.moved) { setOpen((o) => (o === d.id ? null : d.id)); return; }
    const r = e.currentTarget.getBoundingClientRect();
    try { await api(`/documents/${doc.id}/comments/${d.id}`, { method: "PATCH", body: { pos_x: Math.min(0.97, Math.max(0, (e.clientX - r.left) / r.width)), pos_y: Math.min(0.97, Math.max(0, (e.clientY - r.top) / r.height)) } }); refresh(); }
    catch (err) { toast.error((err as Error).message); refresh(); }
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-3 border-b px-4 py-2 text-sm">
        <StickyNote className="size-4 text-primary" />
        <span className="font-medium">Notes posées sur le document</span>
        <span className="text-xs text-muted-foreground">{notes.length} note(s) · le fichier et son empreinte ne sont pas modifiés</span>
        {allowed ? (
          <div className="ml-auto flex items-center gap-1.5" role="radiogroup" aria-label="Couleur de la note">
            {(Object.keys(COLORS) as Color[]).map((c) => (
              <button key={c} type="button" role="radio" aria-checked={color === c} aria-label={COLORS[c].label} title={COLORS[c].label} onClick={() => setColor(c)}
                      className={cn("size-6 rounded-full", COLORS[c].dot, color === c && "ring-2 ring-primary ring-offset-2")} />
            ))}
            <span className="ml-1 text-xs text-muted-foreground">Cliquez sur la page pour poser une note</span>
          </div>
        ) : <span className="ml-auto text-xs text-muted-foreground">Poser une note demande le droit de modifier le document</span>}
      </div>
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto bg-muted/40 p-4">
        {Array.from({ length: pages }, (_, i) => i + 1).map((page) => (
          <div key={page} className={cn("relative mx-auto max-w-3xl overflow-visible bg-white shadow", allowed && "cursor-crosshair")}
               onClick={(e) => place(e, page)} onPointerMove={onPointerMove} onPointerUp={onPointerUp}>
            <PageImage doc={doc} page={page} />
            {notes.filter((n) => (n.page ?? 1) === page).map((n) => (
              <div key={n.id} className="absolute z-10" style={{ left: `${(n.pos_x ?? 0.1) * 100}%`, top: `${(n.pos_y ?? 0.1) * 100}%` }}
                   onClick={(e) => e.stopPropagation()}
                   onPointerDown={(e) => { if (!n.mine) { setOpen((o) => (o === n.id ? null : n.id)); return; } e.preventDefault(); drag.current = { id: n.id, page, el: e.currentTarget, moved: false }; }}>
                <div className={cn("flex size-7 cursor-pointer items-center justify-center rounded-md border-2 shadow", COLORS[n.color!].cls, n.mine && "cursor-move")}
                     title={n.body}><StickyNote className="size-4" /></div>
                {open === n.id && (
                  <div className={cn("absolute left-8 top-0 w-64 rounded-lg border-2 p-3 text-sm shadow-xl", COLORS[n.color!].cls)} onPointerDown={(e) => e.stopPropagation()}>
                    <p className="whitespace-pre-wrap">{n.body}</p>
                    <p className="mt-2 text-[11px] opacity-70">{n.author_name} · {new Date(n.created_at).toLocaleString()}</p>
                    <div className="mt-2 flex justify-end gap-1">
                      {n.mine && (Object.keys(COLORS) as Color[]).filter((c) => c !== n.color).map((c) => (
                        <button key={c} type="button" aria-label={`Passer en ${COLORS[c].label.toLowerCase()}`} className={cn("size-5 rounded-full", COLORS[c].dot)}
                                onClick={async () => { await api(`/documents/${doc.id}/comments/${n.id}`, { method: "PATCH", body: { color: c } }); refresh(); }} />))}
                      {n.mine && <button type="button" aria-label="Supprimer la note" onClick={async () => { await api(`/documents/${doc.id}/comments/${n.id}`, { method: "DELETE" }); setOpen(null); refresh(); }}><Trash2 className="size-4" /></button>}
                      <button type="button" aria-label="Fermer" onClick={() => setOpen(null)}><X className="size-4" /></button>
                    </div>
                  </div>
                )}
              </div>
            ))}
            {draft?.page === page && (
              <div className="absolute z-20 w-64" style={{ left: `${draft.x * 100}%`, top: `${draft.y * 100}%` }} onClick={(e) => e.stopPropagation()}>
                <div className={cn("rounded-lg border-2 p-2 shadow-xl", COLORS[color].cls)}>
                  <Textarea autoFocus rows={3} value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} placeholder="Votre note…" className="bg-white/70 text-sm" />
                  <div className="mt-2 flex justify-end gap-2"><Button size="sm" variant="ghost" onClick={() => setDraft(null)}>Annuler</Button>
                    <Button size="sm" onClick={save} disabled={!draft.text.trim()}>Poser la note</Button></div>
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
