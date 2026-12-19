import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LifeBuoy, Send } from "lucide-react";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Card, EmptyState, PageHeader, Select, Textarea } from "@/components/ui/primitives";
import { SupportButton } from "@/features/support/SupportButton";

export interface TicketT {
  id: string; number: number; tenant: string | null; tenant_id: string; module: string; title: string; description: string;
  context: string[]; priority: string; status: string; created_by_name: string | null; assigned_to_name: string | null;
  created_at: string; updated_at: string; message_count: number;
  messages?: { id: string; body: string; from_support: boolean; author_name: string | null; created_at: string }[];
}
export const TICKET_STATUS: Record<string, { label: string; tone: "blue" | "amber" | "green" | "neutral" | "red" }> = {
  open: { label: "Ouvert", tone: "blue" }, in_progress: { label: "En cours", tone: "amber" }, waiting: { label: "En attente", tone: "neutral" },
  resolved: { label: "Résolu", tone: "green" }, closed: { label: "Fermé", tone: "neutral" },
};
export const PRIORITY: Record<string, string> = { low: "Basse", normal: "Normale", high: "Haute", urgent: "Urgente" };

/** Ticket list + conversation, shared by the tenant page and the Pilot support console. */
export function TicketWorkspace({ base, tickets, platform = false }: { base: string; tickets: TicketT[]; platform?: boolean }) {
  const qc = useQueryClient();
  const [openId, setOpenId] = useState<string | null>(null);
  const [reply, setReply] = useState("");
  const { data: ticket } = useQuery({ queryKey: ["ticket", base, openId], enabled: !!openId, queryFn: () => api<TicketT>(`${base}/${openId}`) });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["ticket"] }); qc.invalidateQueries({ queryKey: ["tickets"] }); };
  const send = () => act(() => api(`${base}/${openId}/messages`, { method: "POST", body: { body: reply } }), { ok: "Message envoyé" }).then(() => { setReply(""); refresh(); });
  const update = (patch: Record<string, unknown>) => act(() => api(`${base}/${openId}`, { method: "PUT", body: patch }), { ok: "Ticket mis à jour" }).then(refresh);
  const close = () => act(() => api(`${base}/${openId}/close`, { method: "POST" }), { ok: "Ticket fermé" }).then(refresh);

  if (!tickets.length) return <Card><EmptyState icon={LifeBuoy} title="Aucun ticket" description="Utilisez l'icône « signaler un problème » en haut de chaque écran." /></Card>;
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(280px,380px)_1fr]">
      <Card className="max-h-[70vh] divide-y overflow-y-auto">
        {tickets.map((t) => (
          <button key={t.id} onClick={() => setOpenId(t.id)} className={`block w-full px-4 py-3 text-left hover:bg-muted/50 ${t.id === openId ? "bg-accent/60" : ""}`}>
            <div className="flex items-center gap-2 text-xs text-muted-foreground">#{t.number}{platform && <span className="font-medium text-foreground">{t.tenant}</span>}· {t.module}
              <Badge tone={TICKET_STATUS[t.status]?.tone} className="ml-auto">{TICKET_STATUS[t.status]?.label}</Badge></div>
            <div className="mt-0.5 truncate text-sm font-medium">{t.title}</div>
            <div className="text-xs text-muted-foreground">{t.created_by_name} · {timeAgo(t.updated_at)} · {t.message_count} message(s)</div>
          </button>))}
      </Card>
      {ticket ? (
        <Card className="flex flex-col">
          <div className="border-b px-5 py-4">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-semibold">#{ticket.number} — {ticket.title}</h2>
              <Badge tone={TICKET_STATUS[ticket.status]?.tone}>{TICKET_STATUS[ticket.status]?.label}</Badge>
              <Badge tone={ticket.priority === "urgent" || ticket.priority === "high" ? "red" : "outline"}>{PRIORITY[ticket.priority]}</Badge>
            </div>
            <div className="mt-1 text-xs text-muted-foreground">{platform && `${ticket.tenant} · `}{ticket.module} · {ticket.created_by_name} · {formatDateTime(ticket.created_at)}</div>
            {platform && (
              <div className="mt-3 flex flex-wrap gap-2">
                <Select value={ticket.status} onChange={(e) => update({ status: e.target.value })} className="h-8 w-40">
                  {Object.entries(TICKET_STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
                </Select>
                <Select value={ticket.priority} onChange={(e) => update({ priority: e.target.value })} className="h-8 w-32">
                  {Object.entries(PRIORITY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </Select>
              </div>)}
          </div>
          <div className="flex-1 space-y-4 overflow-y-auto p-5 text-sm">
            <p className="whitespace-pre-wrap">{ticket.description}</p>
            {ticket.context.length > 0 && (
              <details className="rounded-md border bg-muted/30 p-3 text-xs"><summary className="cursor-pointer font-medium">Synthèse technique ({ticket.context.length})</summary>
                <ul className="mt-2 space-y-0.5 font-mono">{ticket.context.map((c, i) => <li key={i} className="break-all">{c}</li>)}</ul></details>)}
            {(ticket.messages ?? []).map((m) => (
              <div key={m.id} className={`rounded-lg px-3 py-2 ${m.from_support ? "bg-accent/60" : "bg-muted/50"}`}>
                <div className="mb-0.5 text-xs text-muted-foreground">{m.from_support ? "Support" : m.author_name} · {formatDateTime(m.created_at)}</div>
                <div className="whitespace-pre-wrap">{m.body}</div>
              </div>))}
          </div>
          {ticket.status !== "closed" && (
            <div className="space-y-2 border-t p-3">
              <Textarea rows={3} value={reply} onChange={(e) => setReply(e.target.value)} placeholder="Votre réponse…" />
              <div className="flex justify-end gap-2">
                {!platform && <Button variant="ghost" onClick={close}>Fermer le ticket</Button>}
                <Button onClick={send} disabled={!reply.trim()}><Send /> Envoyer</Button>
              </div>
            </div>)}
        </Card>
      ) : <Card className="flex items-center justify-center p-10 text-sm text-muted-foreground">Sélectionnez un ticket.</Card>}
    </div>
  );
}

export default function SupportPage() {
  const [status, setStatus] = useState("open");
  const { data: all = [] } = useQuery({ queryKey: ["tickets"], queryFn: () => api<TicketT[]>("/support/tickets") });
  const closed = (t: TicketT) => t.status === "closed" || t.status === "resolved";
  const tickets = all.filter((t) => status === "all" || (status === "closed" ? closed(t) : !closed(t)));
  return (
    <div>
      <PageHeader title="Support" description="Vos tickets et les échanges avec l'équipe support."
                  actions={<>
                    <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-40"><option value="open">En cours</option><option value="closed">Fermés</option><option value="all">Tous</option></Select>
                    <SupportButton className="inline-flex h-9 items-center gap-2 rounded-md bg-primary px-3 text-sm font-medium text-primary-foreground hover:bg-primary/90" />
                  </>} />
      <TicketWorkspace base="/support/tickets" tickets={tickets} />
    </div>
  );
}
