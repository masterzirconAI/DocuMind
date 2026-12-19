import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, Trash2 } from "lucide-react";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { formatDateTime, timeAgo } from "@/utils/format";
import { Button, SwitchField, Textarea } from "@/components/ui/primitives";
import { RequestItem, type InfoRequestT } from "@/pages/RequestsPage";

type Comment = { id: string; kind: "note" | "discussion"; private: boolean; parent_id: string | null; body: string; page: number | null; author_name: string | null; mine: boolean; created_at: string };

/** Notes (private or shared) and discussion threads on a document. */
export function CommentsPanel({ docId, pageCount }: { docId: string; pageCount?: number | null }) {
  const qc = useQueryClient();
  const key = ["doc-comments", docId];
  const { data = [] } = useQuery({ queryKey: key, queryFn: () => api<Comment[]>(`/documents/${docId}/comments`) });
  const [body, setBody] = useState("");
  const [kind, setKind] = useState<"discussion" | "note">("discussion");
  const [priv, setPriv] = useState(false);
  const [replyTo, setReplyTo] = useState<string | null>(null);
  const [page, setPage] = useState("");
  const [pageFilter, setPageFilter] = useState("");
  const post = () => act(() => api(`/documents/${docId}/comments`, { method: "POST", body: { body, kind, private: kind === "note" && priv, parent_id: replyTo, page: page ? Number(page) : null } }), { qc, keys: [key] })
    .then((r) => { if (r) { setBody(""); setReplyTo(null); } });
  const roots = data.filter((c) => !c.parent_id && (!pageFilter || String(c.page ?? "") === pageFilter));
  const pages = [...new Set(data.map((c) => c.page).filter((x): x is number => !!x))].sort((a, b) => a - b);
  const Item = ({ c }: { c: Comment }) => (
    <div className={`rounded-lg px-3 py-2 text-sm ${c.kind === "note" ? "bg-warning/10" : "bg-muted/50"}`}>
      <div className="mb-0.5 flex items-center gap-1.5 text-xs text-muted-foreground">
        {c.kind === "note" ? "Note" : "Discussion"}{c.private && <Lock className="size-3" />}{c.page && <span className="rounded bg-background px-1">p. {c.page}</span>} · {c.author_name} · <span title={formatDateTime(c.created_at)}>{timeAgo(c.created_at)}</span>
        {c.kind === "discussion" && !c.parent_id && <button className="ml-auto hover:underline" onClick={() => setReplyTo(c.id)}>Répondre</button>}
        {c.mine && <button className={c.kind === "discussion" && !c.parent_id ? "" : "ml-auto"} onClick={() => act(() => api(`/documents/${docId}/comments/${c.id}`, { method: "DELETE" }), { qc, keys: [key] })} aria-label="Supprimer"><Trash2 className="size-3" /></button>}
      </div>
      <p className="whitespace-pre-wrap">{c.body}</p>
    </div>
  );
  return (
    <div className="space-y-3 p-4">
      {pages.length > 0 && (
        <div className="flex flex-wrap items-center gap-1 text-xs">
          <span className="text-muted-foreground">Page :</span>
          {["", ...pages.map(String)].map((p) => (
            <button key={p || "all"} onClick={() => setPageFilter(p)} className={`rounded px-2 py-0.5 ${pageFilter === p ? "bg-accent font-medium" : "text-muted-foreground hover:bg-muted"}`}>{p ? `p. ${p}` : "Toutes"}</button>))}
        </div>)}
      {roots.map((c) => (
        <div key={c.id} className="space-y-1.5"><Item c={c} />
          <div className="ml-5 space-y-1.5">{data.filter((x) => x.parent_id === c.id).map((x) => <Item key={x.id} c={x} />)}</div></div>))}
      {!roots.length && <p className="text-sm text-muted-foreground">Aucune note ni discussion.</p>}
      <div className="space-y-2 border-t pt-3">
        {replyTo && <div className="text-xs text-muted-foreground">Réponse à une discussion · <button className="underline" onClick={() => setReplyTo(null)}>annuler</button></div>}
        <div className="flex gap-1 text-xs">{(["discussion", "note"] as const).map((k) => (
          <button key={k} disabled={!!replyTo} onClick={() => setKind(k)} className={`rounded px-2 py-1 ${kind === k ? "bg-accent font-medium" : "text-muted-foreground"}`}>{k === "note" ? "Note" : "Lancer une discussion"}</button>))}</div>
        <Textarea rows={3} value={body} onChange={(e) => setBody(e.target.value)} placeholder={kind === "note" ? "Ajouter une note…" : "Écrire un message…"} />
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            {kind === "note" && !replyTo ? <SwitchField checked={priv} onChange={setPriv} label="Note privée" /> : <span />}
            {!replyTo && (pageCount ?? 0) > 0 && (
              <select className="h-7 rounded border bg-background px-1 text-xs" value={page} onChange={(e) => setPage(e.target.value)} aria-label="Page concernée">
                <option value="">Tout le document</option>
                {Array.from({ length: pageCount ?? 0 }, (_, i) => <option key={i + 1} value={i + 1}>Page {i + 1}</option>)}
              </select>)}
          </div>
          <Button size="sm" onClick={post} disabled={!body.trim()}>Publier</Button></div>
      </div>
    </div>
  );
}

export function RequestsPanel({ docId }: { docId: string }) {
  const qc = useQueryClient();
  const { data = [] } = useQuery({ queryKey: ["doc-requests", docId], queryFn: () => api<InfoRequestT[]>(`/documents/${docId}/requests`) });
  return data.length ? <ul className="divide-y">{data.map((r) => <RequestItem key={r.id} r={r} showDocument={false} onChange={() => qc.invalidateQueries({ queryKey: ["doc-requests", docId] })} />)}</ul>
    : <p className="p-4 text-sm text-muted-foreground">Aucune demande d'information sur ce document.</p>;
}

export function HistoryPanel({ docId }: { docId: string }) {
  const { data = [] } = useQuery({ queryKey: ["doc-history", docId], queryFn: () => api<{ action: string; actor: string | null; created_at: string }[]>(`/documents/${docId}/history`) });
  return (
    <ul className="divide-y text-sm">{data.map((h, i) => (
      <li key={i} className="flex justify-between gap-3 px-4 py-2"><span className="font-mono text-xs">{h.action}</span>
        <span className="text-xs text-muted-foreground">{h.actor ?? "système"} · {formatDateTime(h.created_at)}</span></li>))}
      {!data.length && <li className="p-4 text-muted-foreground">Aucun historique.</li>}</ul>
  );
}
