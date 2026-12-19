import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, BarChart3, Filter, MessageSquarePlus, Search, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api, streamEvents } from "@/api/client";
import { cn, timeAgo } from "@/utils/format";
import { Button, Card, Spinner } from "@/components/ui/primitives";

type Action = { tool: string; args: Record<string, unknown>; result?: Record<string, unknown>; error?: string };
type Msg = { id: string; role: "user" | "assistant"; content: string; meta: { actions?: Action[] }; created_at: string };
type Conv = { id: string; title: string; updated_at: string; messages?: Msg[] };

const SUGGESTIONS = [
  "Combien de factures ont été publiées ce mois-ci ?",
  "Fais-moi un rapport des documents par type",
  "Crée un filtre des contrats en attente de validation",
  "Enregistre un rapport mensuel des documents par statut",
  "Montre-moi les derniers documents refusés",
];
const TOOL = { search_documents: ["Recherche", Search], count_documents: ["Comptage", Search], report: ["Rapport", BarChart3], create_view: ["Filtre créé", Filter], save_report: ["Rapport enregistré", BarChart3] } as const;

function ActionCard({ a }: { a: Action }) {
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

export default function VictorPage() {
  const qc = useQueryClient();
  const { data: convs = [] } = useQuery({ queryKey: ["victor-convs"], queryFn: () => api<Conv[]>("/victor/conversations") });
  const [active, setActive] = useState<string | null>(null);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [phase, setPhase] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!active) return setMessages([]);
    api<Conv>(`/victor/conversations/${active}`).then((c) => setMessages(c.messages ?? [])).catch(() => setActive(null));
  }, [active]);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [messages.length]);

  const send = async (q = text) => {
    if (!q.trim() || busy) return;
    setBusy(true);
    setText("");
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
      qc.invalidateQueries({ queryKey: ["victor-convs"] });
    } catch (e) {
      setMessages((m) => m.filter((x) => x.id !== tmp.id && x.id !== liveId));
      setText(q);
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
      setPhase(null);
    }
  };

  return (
    <div className="grid h-[calc(100vh-8rem)] gap-4 lg:grid-cols-[240px_1fr]">
      <Card className="hidden flex-col overflow-hidden lg:flex">
        <div className="border-b p-3"><Button className="w-full" variant="outline" onClick={() => setActive(null)}><MessageSquarePlus /> Nouvelle conversation</Button></div>
        <div className="flex-1 space-y-0.5 overflow-y-auto p-2">
          {convs.map((c) => (
            <button key={c.id} onClick={() => setActive(c.id)} className={cn("w-full rounded-md px-2 py-1.5 text-left text-sm", c.id === active ? "bg-accent" : "hover:bg-muted")}>
              <div className="truncate">{c.title}</div><div className="text-[11px] text-muted-foreground">{timeAgo(c.updated_at)}</div>
            </button>))}
        </div>
      </Card>
      <Card className="flex min-h-0 flex-col">
        <div className="flex items-center gap-2 border-b px-5 py-3">
          <div className="flex size-8 items-center justify-center rounded-lg bg-gradient-to-br from-blue-500 to-indigo-600 text-white"><Sparkles className="size-4" /></div>
          <div><div className="text-sm font-semibold">Victor</div><div className="text-xs text-muted-foreground">Orchestrateur IA — cherche, compte, crée des filtres et des rapports avec vos droits uniquement.</div></div>
        </div>
        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          {messages.length === 0 && (
            <div className="mx-auto max-w-xl pt-10 text-center">
              <h2 className="text-lg font-semibold">Que voulez-vous faire ?</h2>
              <div className="mt-5 grid gap-2 sm:grid-cols-2">{SUGGESTIONS.map((s) => (
                <button key={s} onClick={() => send(s)} className="rounded-lg border p-3 text-left text-sm hover:bg-muted">{s}</button>))}</div>
            </div>)}
          {messages.map((m) => (
            <div key={m.id} className={cn("flex", m.role === "user" ? "justify-end" : "justify-start")}>
              <div className={cn("max-w-[85%] space-y-2 rounded-xl px-4 py-2.5 text-sm", m.role === "user" ? "bg-primary text-primary-foreground" : "bg-muted/60")}>
                {m.content && <div className="whitespace-pre-wrap">{m.content}</div>}
                {(m.meta.actions ?? []).map((a, i) => <ActionCard key={i} a={a} />)}
              </div>
            </div>))}
          {busy && <div className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner /> {phase ?? "Victor travaille…"}</div>}
          <div ref={bottom} />
        </div>
        <form className="flex gap-2 border-t p-3" onSubmit={(e) => { e.preventDefault(); send(); }}>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Demandez à Victor…" maxLength={2000}
                 className="h-10 flex-1 rounded-md border bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring" />
          <Button type="submit" size="icon" disabled={busy || !text.trim()} aria-label="Envoyer"><ArrowUp /></Button>
        </form>
      </Card>
    </div>
  );
}
