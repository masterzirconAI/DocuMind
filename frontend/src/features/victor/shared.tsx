import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { BarChart3, Bot, Check, Clock, FileText, Filter, ListChecks, Search, Sparkles, Users, Workflow, X } from "lucide-react";
import { toast } from "sonner";
import { api, streamEvents } from "@/api/client";
import type { VictorContext } from "@/stores/victor";
import { cn } from "@/utils/format";

export type Action = { tool: string; args: Record<string, unknown>; result?: Record<string, unknown>; error?: string };
export type Pending = { id: string; tool: string; label: string; args: Record<string, unknown>; status: "pending" | "done" | "failed" | "rejected";
  result?: Record<string, unknown>; error?: string };
export type Msg = { id: string; role: "user" | "assistant"; content: string;
  meta: { actions?: Action[]; pending_actions?: Pending[]; context?: VictorContext }; created_at: string };
export type Conv = { id: string; title: string; updated_at: string; messages?: Msg[] };

export const SUGGESTIONS = [
  "Combien de factures ont été publiées ce mois-ci ?",
  "Fais-moi un rapport des documents par type",
  "Crée un filtre des contrats en attente de validation",
  "Enregistre un rapport mensuel des documents par statut",
  "Montre-moi les derniers documents refusés",
];
const TOOL = {
  search_documents: ["Recherche", Search], count_documents: ["Comptage", Search], report: ["Rapport", BarChart3],
  create_view: ["Filtre créé", Filter], save_report: ["Rapport enregistré", BarChart3], get_document: ["Fiche du document", FileText],
  read_document: ["Lecture du document", FileText], ask_documents: ["Lina · recherche dans les documents", Bot],
  summarize_document: ["Lina · résumé", Bot], my_tasks: ["Mes tâches", ListChecks], pending_processing: ["Documents en attente", Clock],
  list_agents: ["Agents disponibles", Users], delegate: ["Délégation à un agent", Workflow],
} as const;

export function ActionCard({ a }: { a: Action }) {
  const [label, Icon] = TOOL[a.tool as keyof typeof TOOL] ?? [a.tool, Sparkles];
  const r = a.result ?? {};
  return (
    <div className="rounded-md border bg-muted/30 p-2.5 text-xs">
      <div className="mb-1 flex items-center gap-1.5 font-medium"><Icon className="size-3.5" /> {label}
        {typeof r.total === "number" && <span className="text-muted-foreground">· {r.total as number} résultat(s)</span>}</div>
      {a.error && <div className="text-destructive">{a.error}</div>}
      {Array.isArray(r.documents) && (
        <ul className="space-y-0.5">{(r.documents as { id: string; title: string; type: string | null }[]).slice(0, 8).map((d) => (
          <li key={d.id}><Link className="hover:underline" to={`/documents/${d.id}`}>{d.title}</Link>{d.type && <span className="text-muted-foreground"> · {d.type}</span>}</li>))}</ul>)}
      {Array.isArray(r.rows) && (
        <table className="w-full"><tbody>{(r.rows as { key: string; count: number }[]).slice(0, 12).map((x) => (
          <tr key={x.key}><td className="py-0.5">{x.key}</td><td className="text-right tabular-nums">{x.count}</td></tr>))}</tbody></table>)}
      {typeof r.summary === "string" && <p className="whitespace-pre-wrap">{r.summary as string}</p>}
      {typeof r.answer === "string" && <p className="whitespace-pre-wrap"><span className="font-medium">{String(r.by)} :</span> {(r.answer as string).slice(0, 600)}</p>}
      {Array.isArray(r.passages) && (
        <ul className="space-y-0.5">{(r.passages as { document_id: string; title: string; page: number }[]).slice(0, 6).map((x, i) => (
          <li key={i}><Link className="hover:underline" to={`/documents/${x.document_id}`}>{x.title}</Link><span className="text-muted-foreground"> · p. {x.page}</span></li>))}</ul>)}
      {Array.isArray(r.tasks) && (
        <ul className="space-y-0.5">{(r.tasks as { task_id: string; title: string; step: string; document_id: string }[]).slice(0, 8).map((x) => (
          <li key={x.task_id}><Link className="hover:underline" to={`/documents/${x.document_id}`}>{x.title}</Link><span className="text-muted-foreground"> · {x.step}</span></li>))}</ul>)}
      {typeof r.title === "string" && typeof r.status === "string" && typeof r.link === "string" && !r.summary && (
        <p><Link className="font-medium hover:underline" to={r.link as string}>{r.title as string}</Link> <span className="text-muted-foreground">· {String(r.type ?? "Non classé")} · {String(r.status)}</span></p>)}
      {typeof r.link === "string" && (a.tool === "save_report" || a.tool === "create_view") && <Link to={r.link} className="font-medium text-primary hover:underline">{a.tool === "save_report" ? "Ouvrir le rapport" : "Ouvrir le filtre"} « {String(r.name)} »</Link>}
    </div>
  );
}


const PENDING_STATUS: Record<Pending["status"], string> = { pending: "À confirmer", done: "Fait", failed: "Échec", rejected: "Refusée" };

/** An action Victor proposes: nothing happens until the user confirms it. */
export function PendingCard({ messageId, p, onChange }: { messageId: string; p: Pending; onChange: (p: Pending) => void }) {
  const [busy, setBusy] = useState(false);
  const decide = async (approve: boolean) => {
    setBusy(true);
    try {
      const out = await api<Pending>(`/victor/messages/${messageId}/actions/${p.id}`, { method: "POST", body: { approve } });
      onChange(out);
      if (out.status === "done") toast.success("Action réalisée");
      else if (out.status === "failed") toast.error(out.error ?? "Échec");
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const args = Object.entries(p.args).map(([k, v]) => `${k} : ${Array.isArray(v) ? (v as unknown[]).length + " élément(s)" : String(v).slice(0, 60)}`).join(" · ");
  return (
    <div data-testid="victor-pending" className={cn("rounded-md border p-2.5 text-xs", p.status === "pending" ? "border-amber-500/40 bg-amber-500/10" : "bg-muted/30")}>
      <div className="flex items-center gap-1.5 font-semibold"><Sparkles className="size-3.5" /> {p.label}
        <span className="ml-auto rounded bg-background/70 px-1.5 py-0.5 text-[10px] font-medium">{PENDING_STATUS[p.status]}</span></div>
      {args && <div className="mt-0.5 text-muted-foreground">{args}</div>}
      {p.error && <div className="mt-1 text-destructive">{p.error}</div>}
      {p.status === "pending" && (
        <div className="mt-2 flex gap-2">
          <button type="button" disabled={busy} onClick={() => decide(true)} data-testid="victor-confirm"
                  className="inline-flex items-center gap-1 rounded-md bg-primary px-2.5 py-1 font-semibold text-primary-foreground disabled:opacity-50"><Check className="size-3" /> Confirmer</button>
          <button type="button" disabled={busy} onClick={() => decide(false)}
                  className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1 font-medium disabled:opacity-50"><X className="size-3" /> Refuser</button>
        </div>
      )}
    </div>
  );
}


/** Victor conversation state shared by the full page and the floating dock (streamed answers, tool steps). */
export function useVictorChat(initialConversation: string | null = null) {
  const qc = useQueryClient();
  const [active, setActive] = useState<string | null>(initialConversation);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState<string | null>(null);

  const send = async (q: string, onRestore?: (q: string) => void, context?: VictorContext | null) => {
    if (!q.trim() || busy) return;
    setBusy(true);
    const tmp: Msg = { id: `t${Date.now()}`, role: "user", content: q, meta: {}, created_at: new Date().toISOString() };
    setMessages((m) => [...m, tmp]);
    const liveId = `live${Date.now()}`;
    try {
      let final: { conversation: Conv; message: Msg } | null = null;
      let failure: string | null = null;
      setMessages((m) => [...m, { id: liveId, role: "assistant", content: "", meta: { actions: [] }, created_at: new Date().toISOString() }]);
      const ctx = context ? Object.fromEntries(Object.entries(context).filter(([k, v]) => k !== "suggestions" && v != null && v !== "")) : null;
      await streamEvents("/victor/ask/stream", { message: q, conversation_id: active, context: ctx }, (event, data) => {
        if (event === "thinking") setPhase(data.step === 0 ? "Victor analyse votre demande…" : "Victor poursuit…");
        else if (event === "step") {
          setPhase(null);
          setMessages((m) => m.map((x) => (x.id === liveId ? { ...x, meta: { actions: [...(x.meta.actions ?? []), data] } } : x)));
        } else if (event === "pending") {
          setMessages((m) => m.map((x) => (x.id === liveId ? { ...x, meta: { ...x.meta, pending_actions: [...(x.meta.pending_actions ?? []), data] } } : x)));
        } else if (event === "done") final = data;
        else if (event === "error") failure = data.message;
      });
      if (failure) throw new Error(failure);
      const r = final as unknown as { conversation: Conv; message: Msg };
      setMessages((m) => [...m.filter((x) => x.id !== liveId), r.message]);
      if (!active) setActive(r.conversation.id);
      void qc.invalidateQueries({ queryKey: ["victor-convs"] });
    } catch (e) {
      setMessages((m) => m.filter((x) => x.id !== tmp.id && x.id !== liveId));
      onRestore?.(q);
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
      setPhase(null);
    }
  };
  const reset = () => { setActive(null); setMessages([]); };
  const updatePending = (messageId: string, p: Pending) =>
    setMessages((m) => m.map((x) => (x.id === messageId ? { ...x, meta: { ...x.meta, pending_actions: (x.meta.pending_actions ?? []).map((y) => (y.id === p.id ? p : y)) } } : x)));
  return { active, setActive, messages, setMessages, busy, phase, send, reset, updatePending };
}
