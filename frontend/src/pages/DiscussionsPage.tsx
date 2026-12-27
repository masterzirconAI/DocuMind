import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileText, FolderArchive, Lock, MessagesSquare, Send, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useMembers } from "@/hooks/queries";
import { cn, formatDateTime } from "@/utils/format";
import { Avatar, Badge, Button, Card, EmptyState, Input, PageHeader, Select, Spinner, Tabs, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

interface Msg { id: string; kind: "message" | "event"; author: string | null; author_id: string | null; mine: boolean; body: string; mentions: (string | null)[]; created_at: string }
interface Disc {
  id: string; title: string; target_type: "document" | "binder"; target_ref: string; target_label: string; document_ids: string[]; status: "open" | "closed";
  created_by: string | null; mine: boolean; participants: { id: string; name: string | null }[]; created_at: string; last_message_at: string | null;
  closed_at: string | null; closed_by: string | null; conclusion: string | null; messages_count: number; messages?: Msg[];
}

export default function DiscussionsPage() {
  const [params, setParams] = useSearchParams();
  const selected = params.get("id");
  const [status, setStatus] = useState<"open" | "closed">("open");
  const { data: list = [], isLoading } = useQuery({ queryKey: ["discussions", status], queryFn: () => api<Disc[]>("/discussions", { query: { status } }) });
  return (
    <div>
      <PageHeader title="Discussions" description="Échanges autour d'un document ou d'un classeur, avec les personnes taguées. Clôturées par leur auteur, conservées avec tout leur historique." />
      <div className="grid gap-5 lg:grid-cols-[360px_minmax(0,1fr)]">
        <div>
          <Tabs value={status} onChange={setStatus} items={[{ value: "open", label: "En cours" }, { value: "closed", label: "Clôturées" }]} />
          <Card className="divide-y">
            {isLoading && <div className="p-6 text-center"><Spinner /></div>}
            {!isLoading && list.length === 0 && <EmptyState icon={MessagesSquare} title={status === "open" ? "Aucune discussion en cours" : "Aucune discussion clôturée"}
                                                            description="Lancez une discussion depuis un document (menu ⋯) ou un classeur." />}
            {list.map((d) => (
              <button key={d.id} type="button" onClick={() => setParams({ id: d.id })}
                      className={cn("block w-full p-4 text-left transition hover:bg-muted/50", selected === d.id && "bg-primary/5")}>
                <div className="flex items-center gap-2">
                  {d.target_type === "binder" ? <FolderArchive className="size-4 shrink-0 text-muted-foreground" /> : <FileText className="size-4 shrink-0 text-muted-foreground" />}
                  <span className="min-w-0 flex-1 truncate font-medium">{d.title}</span>
                  {d.status === "closed" && <Lock className="size-3.5 text-muted-foreground" />}
                </div>
                <p className="mt-1 truncate text-xs text-muted-foreground">{d.target_label} · {d.participants.length} participant(s) · {d.messages_count} message(s)</p>
                <p className="text-[11px] text-muted-foreground">{d.last_message_at ? formatDateTime(d.last_message_at) : ""}</p>
              </button>
            ))}
          </Card>
        </div>
        {selected ? <Thread id={selected} /> : <Card><EmptyState icon={MessagesSquare} title="Choisissez une discussion" description="Le fil complet s'affiche ici." /></Card>}
      </div>
    </div>
  );
}

function Thread({ id }: { id: string }) {
  const qc = useQueryClient();
  const { data: d, isLoading, error } = useQuery({ queryKey: ["discussion", id], queryFn: () => api<Disc>(`/discussions/${id}`), refetchInterval: 15_000 });
  const { data: members = [] } = useMembers();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [closing, setClosing] = useState(false);
  const [conclusion, setConclusion] = useState("");
  const [adding, setAdding] = useState(false);
  const [pick, setPick] = useState("");
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [d?.messages?.length]);
  const participants = useMemo(() => new Set(d?.participants.map((p) => p.id)), [d]);
  const mentions = (body: string) => d?.participants.filter((p) => p.name && body.includes(`@${p.name}`)).map((p) => p.id) ?? [];
  const update = (r: Disc) => { qc.setQueryData(["discussion", id], r); qc.invalidateQueries({ queryKey: ["discussions"] }); };
  const send = async () => {
    setBusy("send");
    try { update(await api<Disc>(`/discussions/${id}/messages`, { method: "POST", body: { body: text, mentions: mentions(text) } })); setText(""); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  if (isLoading) return <Card className="p-10 text-center"><Spinner /></Card>;
  if (error || !d) return <Card className="p-6 text-sm text-muted-foreground">{(error as Error)?.message ?? "Discussion introuvable"}</Card>;
  const open = d.status === "open";
  return (
    <Card className="flex min-h-[60vh] flex-col">
      <div className="flex flex-wrap items-start gap-3 border-b p-5">
        <div className="min-w-0 flex-1">
          <h2 className="text-lg font-semibold">{d.title}</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            {d.target_type === "document" && d.document_ids.length === 1 ? <Link className="text-primary hover:underline" to={`/documents/${d.document_ids[0]}`}>{d.target_label}</Link>
              : d.target_type === "binder" ? <Link className="text-primary hover:underline" to={`/binders?key=${encodeURIComponent(d.target_ref)}`}>{d.target_label}</Link> : d.target_label}
            {" "}· lancée par {d.created_by} le {formatDateTime(d.created_at)}
          </p>
          <div className="mt-2 flex flex-wrap gap-1">{d.participants.map((p) => <span key={p.id} className="rounded-full bg-muted px-2 py-0.5 text-[11px]">@{p.name}</span>)}</div>
        </div>
        {open ? (d.mine && <div className="flex gap-2">
          <Button size="sm" variant="outline" onClick={() => setAdding(true)}><UserPlus /> Ajouter</Button>
          <Button size="sm" onClick={() => setClosing(true)}><CheckCircle2 /> Clôturer</Button></div>)
          : <Badge><Lock className="mr-1 size-3" /> Clôturée le {formatDateTime(d.closed_at!)}</Badge>}
      </div>
      <div className="flex-1 space-y-3 overflow-y-auto p-5">
        {d.messages?.map((m) => m.kind === "event" ? (
          <p key={m.id} className="text-center text-xs text-muted-foreground">{m.body} · {formatDateTime(m.created_at)}</p>
        ) : (
          <div key={m.id} className={cn("flex gap-3", m.mine && "flex-row-reverse")}>
            <Avatar name={m.author ?? "?"} className="size-8 shrink-0" />
            <div className={cn("max-w-[75%] rounded-2xl px-4 py-2.5 text-sm", m.mine ? "bg-primary text-primary-foreground" : "bg-muted")}>
              <p className={cn("mb-0.5 text-[11px]", m.mine ? "text-primary-foreground/80" : "text-muted-foreground")}>{m.author} · {formatDateTime(m.created_at)}</p>
              <p className="whitespace-pre-wrap">{m.body}</p>
            </div>
          </div>
        ))}
        {d.conclusion && <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-4 text-sm"><p className="font-medium">Conclusion</p><p className="mt-1 whitespace-pre-wrap">{d.conclusion}</p></div>}
        <div ref={end} />
      </div>
      {open && (
        <div className="border-t p-4">
          <Textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="Votre message… (@Nom pour mentionner un participant)"
                    onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && text.trim()) void send(); }} />
          <div className="mt-2 flex items-center justify-between"><span className="text-[11px] text-muted-foreground">Ctrl + Entrée pour envoyer</span>
            <Button size="sm" onClick={send} loading={busy === "send"} disabled={!text.trim()}><Send /> Envoyer</Button></div>
        </div>
      )}
      <Dialog open={closing} onOpenChange={setClosing} title="Clôturer la discussion" description="Plus personne ne pourra écrire ; tout l'historique reste consultable."
              footer={<><Button variant="outline" onClick={() => setClosing(false)}>Annuler</Button>
                <Button loading={busy === "close"} onClick={async () => { setBusy("close"); try { update(await api<Disc>(`/discussions/${id}/close`, { method: "POST", body: { conclusion } })); setClosing(false); toast.success("Discussion clôturée"); }
                  catch (e) { toast.error((e as Error).message); } finally { setBusy(null); } }}>Clôturer</Button></>}>
        <Textarea rows={4} value={conclusion} onChange={(e) => setConclusion(e.target.value)} placeholder="Conclusion ou décision prise (facultatif)" />
      </Dialog>
      <Dialog open={adding} onOpenChange={setAdding} title="Ajouter un participant"
              footer={<><Button variant="outline" onClick={() => setAdding(false)}>Annuler</Button>
                <Button disabled={!pick} loading={busy === "add"} onClick={async () => { setBusy("add"); try { update(await api<Disc>(`/discussions/${id}/participants`, { method: "POST", body: { participants: [pick] } })); setAdding(false); setPick(""); }
                  catch (e) { toast.error((e as Error).message); } finally { setBusy(null); } }}>Ajouter</Button></>}>
        <Select value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">Choisir…</option>
          {members.filter((m) => m.status === "active" && !participants.has(m.user.id)).map((m) => <option key={m.user.id} value={m.user.id}>{m.user.full_name}</option>)}
        </Select>
      </Dialog>
      <Input className="hidden" readOnly value="" aria-hidden />
    </Card>
  );
}
