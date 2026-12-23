import { useState } from "react";
import { Link } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { BarChart3, Filter, Search, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { streamEvents } from "@/api/client";

export type Action = { tool: string; args: Record<string, unknown>; result?: Record<string, unknown>; error?: string };
export type Msg = { id: string; role: "user" | "assistant"; content: string; meta: { actions?: Action[] }; created_at: string };
export type Conv = { id: string; title: string; updated_at: string; messages?: Msg[] };

export const SUGGESTIONS = [
  "Combien de factures ont été publiées ce mois-ci ?",
  "Fais-moi un rapport des documents par type",
  "Crée un filtre des contrats en attente de validation",
  "Enregistre un rapport mensuel des documents par statut",
  "Montre-moi les derniers documents refusés",
];
const TOOL = { search_documents: ["Recherche", Search], count_documents: ["Comptage", Search], report: ["Rapport", BarChart3], create_view: ["Filtre créé", Filter], save_report: ["Rapport enregistré", BarChart3] } as const;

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
      {typeof r.link === "string" && <Link to={r.link} className="font-medium text-primary hover:underline">{a.tool === "save_report" ? "Ouvrir le rapport" : "Ouvrir le filtre"} « {String(r.name)} »</Link>}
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

  const send = async (q: string, onRestore?: (q: string) => void) => {
    if (!q.trim() || busy) return;
    setBusy(true);
    const tmp: Msg = { id: `t${Date.now()}`, role: "user", content: q, meta: {}, created_at: new Date().toISOString() };
    setMessages((m) => [...m, tmp]);
    const liveId = `live${Date.now()}`;
    try {
      let final: { conversation: Conv; message: Msg } | null = null;
      let failure: string | null = null;
      setMessages((m) => [...m, { id: liveId, role: "assistant", content: "", meta: { actions: [] }, created_at: new Date().toISOString() }]);
      await streamEvents("/victor/ask/stream", { message: q, conversation_id: active }, (event, data) => {
        if (event === "thinking") setPhase(data.step === 0 ? "Victor analyse votre demande…" : "Victor poursuit…");
        else if (event === "step") {
          setPhase(null);
          setMessages((m) => m.map((x) => (x.id === liveId ? { ...x, meta: { actions: [...(x.meta.actions ?? []), data] } } : x)));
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
  return { active, setActive, messages, setMessages, busy, phase, send, reset };
}
