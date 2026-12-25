import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowUp, Clock, MessageSquarePlus, MessagesSquare, Sparkles, Workflow } from "lucide-react";
import { api } from "@/api/client";
import { cn, timeAgo } from "@/utils/format";
import { Button, Card, Spinner, Tabs } from "@/components/ui/primitives";
import { ActionCard, type Conv, PendingCard, SUGGESTIONS, useVictorChat } from "@/features/victor/shared";
import { DelegationsPanel, HistoryPanel } from "@/features/victor/VictorDelegations";
import { useCan } from "@/stores/session";
import { t } from "@/i18n";

type Tab = "chat" | "delegations" | "history";

export default function VictorPage() {
  const [params, setParams] = useSearchParams();
  const can = useCan();
  const tab = (params.get("tab") as Tab) || "chat";
  const setTab = (v: Tab) => setParams(v === "chat" ? {} : { tab: v });
  return (
    <div className="space-y-4">
      <Tabs value={tab} onChange={setTab} items={[
        { value: "chat", label: t("Conversation"), icon: MessagesSquare },
        { value: "delegations", label: t("Délégations"), icon: Workflow },
        { value: "history", label: t("Historique des traitements"), icon: Clock },
      ]} />
      {tab === "chat" && <VictorChat initial={params.get("c")} />}
      {tab === "delegations" && <DelegationsPanel />}
      {tab === "history" && <HistoryPanel admin={can("audit:read") || can("tenant_settings:administer")} />}
    </div>
  );
}

function VictorChat({ initial }: { initial: string | null }) {
  const { data: convs = [] } = useQuery({ queryKey: ["victor-convs"], queryFn: () => api<Conv[]>("/victor/conversations") });
  const { active, setActive, messages, setMessages, busy, phase, send: ask, updatePending } = useVictorChat(initial);
  const [text, setText] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!active) return setMessages([]);
    api<Conv>(`/victor/conversations/${active}`).then((c) => setMessages(c.messages ?? [])).catch(() => setActive(null));
  }, [active]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [messages.length]);
  const send = (q = text) => { setText(""); void ask(q, setText); };

  return (
    <div className="grid h-[calc(100vh-12rem)] gap-4 lg:grid-cols-[240px_1fr]">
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
          <div><div className="text-sm font-semibold">Victor</div><div className="text-xs text-muted-foreground">Orchestrateur IA — répartit le travail entre Lina, les agents et l'IA documentaire, avec vos droits uniquement.</div></div>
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
                {(m.meta.pending_actions ?? []).map((p) => <PendingCard key={p.id} messageId={m.id} p={p} onChange={(np) => updatePending(m.id, np)} />)}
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
