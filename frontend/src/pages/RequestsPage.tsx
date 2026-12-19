import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageCircleQuestion } from "lucide-react";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Card, EmptyState, PageHeader, SwitchField, Textarea } from "@/components/ui/primitives";

export interface InfoRequestT {
  id: string; document_id: string; document_title: string | null; kind: "info" | "request"; message: string;
  status: "open" | "answered" | "closed"; response: string | null; from_name: string | null; to_name: string | null;
  incoming: boolean; due_at: string | null; answered_at: string | null; created_at: string;
}
const STATUS = { open: { label: "En attente", tone: "amber" }, answered: { label: "Répondu", tone: "green" }, closed: { label: "Clos", tone: "neutral" } } as const;

export function RequestItem({ r, onChange, showDocument = true }: { r: InfoRequestT; onChange: () => void; showDocument?: boolean }) {
  const [answer, setAnswer] = useState("");
  const reply = () => act(() => api(`/requests/${r.id}/reply`, { method: "POST", body: { response: answer } }), { ok: "Réponse envoyée" }).then(() => { setAnswer(""); onChange(); });
  const close = () => act(() => api(`/requests/${r.id}/close`, { method: "POST" }), { ok: "Demande close" }).then(onChange);
  const late = r.due_at && r.status === "open" && new Date(r.due_at) < new Date();
  return (
    <li className="space-y-2 px-5 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={r.kind === "request" ? "blue" : "outline"}>{r.kind === "request" ? "Demande d'information" : "Pour information"}</Badge>
        <span className="text-muted-foreground">{r.incoming ? `de ${r.from_name}` : `à ${r.to_name}`} · {timeAgo(r.created_at)}</span>
        {r.kind === "request" && <Badge tone={STATUS[r.status].tone}>{STATUS[r.status].label}</Badge>}
        {r.due_at && r.status === "open" && <span className={`text-xs ${late ? "font-medium text-destructive" : "text-muted-foreground"}`}>échéance {formatDateTime(r.due_at)}</span>}
        {showDocument && <Link to={`/documents/${r.document_id}`} className="ml-auto font-medium text-primary hover:underline">{r.document_title}</Link>}
      </div>
      <p className="whitespace-pre-wrap">{r.message}</p>
      {r.response && <div className="rounded-md bg-muted/50 px-3 py-2"><div className="text-xs text-muted-foreground">Réponse de {r.to_name}</div><p className="whitespace-pre-wrap">{r.response}</p></div>}
      {r.incoming && r.status === "open" && (
        <div className="flex gap-2"><Textarea rows={2} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Votre réponse…" />
          <div className="flex flex-col gap-1"><Button size="sm" onClick={reply} disabled={!answer.trim()}>Répondre</Button><Button size="sm" variant="ghost" onClick={close}>Clore</Button></div></div>)}
      {!r.incoming && r.status === "answered" && <Button size="sm" variant="outline" onClick={close}>Clore la demande</Button>}
    </li>
  );
}

export default function RequestsPage() {
  const qc = useQueryClient();
  const [box, setBox] = useState<"inbox" | "outbox">("inbox");
  const [all, setAll] = useState(false);
  const { data = [] } = useQuery({ queryKey: ["requests", box, all], queryFn: () => api<InfoRequestT[]>("/requests", { query: { box, status: all ? "all" : "open" } }) });
  return (
    <div>
      <PageHeader title="Demandes d'information" description="Documents transmis pour information ou pour lesquels un complément est demandé."
                  actions={<>
                    <div className="flex rounded-md border p-0.5">
                      {(["inbox", "outbox"] as const).map((b) => <button key={b} onClick={() => setBox(b)} className={`rounded px-3 py-1 text-sm ${box === b ? "bg-accent font-medium" : "text-muted-foreground"}`}>{b === "inbox" ? "Reçues" : "Envoyées"}</button>)}
                    </div>
                    <SwitchField checked={all} onChange={setAll} label="Afficher l'historique" />
                  </>} />
      <Card>{data.length === 0 ? <EmptyState icon={MessageCircleQuestion} title="Aucune demande" description="Depuis un document : menu « Demander une information »." />
        : <ul className="divide-y">{data.map((r) => <RequestItem key={r.id} r={r} onChange={() => qc.invalidateQueries({ queryKey: ["requests"] })} />)}</ul>}</Card>
    </div>
  );
}
