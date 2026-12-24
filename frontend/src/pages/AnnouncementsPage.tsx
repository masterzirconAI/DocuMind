import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCheck, Clock, Eye, Inbox, Megaphone, MessageSquareReply, Plus, Send, Tag, Users, XCircle } from "lucide-react";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { cn, formatDateTime } from "@/utils/format";
import { Avatar, Badge, Button, Card, EmptyState, PageHeader, StatCard, Tabs } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { ComposeAnnouncement } from "@/features/announcements/ComposeAnnouncement";
import { look, timeAgo, type Announcement, type Recipient } from "@/features/announcements/shared";

type Tab = "received" | "sent";

export default function AnnouncementsPage() {
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState<Tab>(params.get("id") ? "sent" : "received");
  const [compose, setCompose] = useState(false);
  const [openId, setOpenId] = useState<string | null>(params.get("id"));
  const received = useQuery({ queryKey: ["announcements", "received"], queryFn: () => api<Announcement[]>("/announcements/received") });
  const sent = useQuery({ queryKey: ["announcements", "sent"], queryFn: () => api<Announcement[]>("/announcements/sent") });
  useEffect(() => { if (params.get("id")) { setParams({}, { replace: true }); } }, [params, setParams]);

  const rec = received.data ?? [];
  const snt = sent.data ?? [];
  const waiting = rec.filter((a) => !a.acknowledged_at && a.status === "active").length;
  const active = snt.filter((a) => a.status === "active");
  const totalRecipients = active.reduce((s, a) => s + a.recipient_count, 0);
  const totalAck = active.reduce((s, a) => s + a.acknowledged_count, 0);

  return (
    <div className="space-y-6">
      <PageHeader title="Annonces" description="Signalez un problème ou demandez une information : le message s'affiche en pop-up chez les destinataires."
                  actions={<Button onClick={() => setCompose(true)}><Plus /> Nouvelle annonce</Button>} />
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label="À traiter" value={waiting} icon={Inbox} tone={waiting ? "amber" : "emerald"} hint={waiting ? "Annonces reçues en attente" : "Rien en attente"} />
        <StatCard label="Annonces actives envoyées" value={active.length} icon={Megaphone} tone="violet" />
        <StatCard label="Taux de lecture" value={totalRecipients ? `${Math.round((100 * totalAck) / totalRecipients)} %` : "—"} icon={CheckCheck} tone="blue"
                  progress={totalRecipients ? (100 * totalAck) / totalRecipients : undefined} hint="Sur les annonces actives" />
      </div>
      <Tabs value={tab} onChange={setTab} items={[
        { value: "received", label: "Reçues", icon: Inbox, count: rec.length },
        { value: "sent", label: "Envoyées", icon: Send, count: snt.length },
      ]} />
      {tab === "received" ? (
        rec.length === 0 ? <Card><EmptyState icon={Inbox} title="Aucune annonce reçue" description="Les annonces qui vous sont adressées apparaîtront ici." /></Card> : (
          <div className="space-y-3">{rec.map((a) => <ReceivedRow key={a.id} a={a} />)}</div>)
      ) : (
        snt.length === 0 ? <Card><EmptyState icon={Megaphone} title="Aucune annonce envoyée" description="Prévenez vos collègues d'un incident ou posez une question à une équipe."
                                              action={<Button onClick={() => setCompose(true)}><Plus /> Nouvelle annonce</Button>} /></Card> : (
          <div className="space-y-3">{snt.map((a) => <SentRow key={a.id} a={a} onOpen={() => setOpenId(a.id)} />)}</div>)
      )}
      <ComposeAnnouncement open={compose} onClose={() => setCompose(false)} />
      {openId && <AnnouncementDetail id={openId} onClose={() => setOpenId(null)} />}
    </div>
  );
}

function KindTile({ a, className }: { a: Pick<Announcement, "kind" | "severity">; className?: string }) {
  const L = look(a);
  const I = L.icon;
  return <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", L.tile, className)}><I className="size-5" /></span>;
}

function StatusBadge({ a }: { a: Announcement }) {
  if (a.status === "closed") return <Badge tone="neutral">Clôturée</Badge>;
  if (a.status === "expired") return <Badge tone="neutral">Expirée</Badge>;
  return <Badge tone="green">Active</Badge>;
}

function ReceivedRow({ a }: { a: Announcement }) {
  const L = look(a);
  const pending = !a.acknowledged_at && a.status === "active";
  return (
    <Card className={cn("flex gap-4 p-4", pending && "ring-2 ring-amber-400/40")}>
      <KindTile a={a} />
      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold">{a.title}</span>
          <Badge tone={L.tone}>{L.label}</Badge>
          {a.subject && <span className="inline-flex items-center gap-1 text-xs text-muted-foreground"><Tag className="size-3" />{a.subject}</span>}
        </div>
        <p className="line-clamp-2 whitespace-pre-wrap text-sm text-muted-foreground">{a.body}</p>
        {a.my_response && <div className="rounded-lg border-l-2 border-primary bg-primary/[0.04] px-3 py-1.5 text-sm"><span className="text-xs font-medium text-primary">Votre réponse · </span>{a.my_response}</div>}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          {a.author_name && <span className="inline-flex items-center gap-1.5"><Avatar name={a.author_name} className="size-5 text-[9px] ring-0" />{a.author_name}</span>}
          <span className="inline-flex items-center gap-1"><Clock className="size-3" />{timeAgo(a.created_at)}</span>
          {pending ? <Badge tone="amber">En attente — s'affichera en pop-up</Badge> : a.acknowledged_at && <span className="inline-flex items-center gap-1 text-success"><CheckCheck className="size-3.5" /> Confirmée le {formatDateTime(a.acknowledged_at)}</span>}
        </div>
      </div>
    </Card>
  );
}

function Meter({ value, total, label, icon: I, color }: { value: number; total: number; label: string; icon: typeof Eye; color: string }) {
  const pct = total ? Math.round((100 * value) / total) : 0;
  return (
    <div className="min-w-[120px] flex-1">
      <div className="mb-1 flex items-center justify-between text-xs"><span className="inline-flex items-center gap-1 text-muted-foreground"><I className="size-3" />{label}</span><span className="font-semibold tabular-nums">{value}/{total}</span></div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted"><div className={cn("h-full rounded-full transition-all", color)} style={{ width: `${pct}%` }} /></div>
    </div>
  );
}

function SentRow({ a, onOpen }: { a: Announcement; onOpen: () => void }) {
  const L = look(a);
  return (
    <Card className="group cursor-pointer p-4 transition hover:-translate-y-0.5 hover:shadow-lift" onClick={onOpen} role="button" tabIndex={0}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onOpen()}>
      <div className="flex gap-4">
        <KindTile a={a} />
        <div className="min-w-0 flex-1 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">{a.title}</span>
            <Badge tone={L.tone}>{L.label}</Badge>
            <StatusBadge a={a} />
            <span className="ml-auto text-xs text-muted-foreground">{a.author_name && `${a.author_name} · `}{timeAgo(a.created_at)}</span>
          </div>
          <div className="flex flex-wrap gap-5">
            <Meter value={a.seen_count} total={a.recipient_count} label="Vues" icon={Eye} color="bg-blue-500" />
            <Meter value={a.acknowledged_count} total={a.recipient_count} label="Confirmées" icon={CheckCheck} color="bg-emerald-500" />
            {a.response_required && <Meter value={a.answered_count} total={a.recipient_count} label="Réponses" icon={MessageSquareReply} color="bg-violet-500" />}
          </div>
        </div>
      </div>
    </Card>
  );
}

function AnnouncementDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const qc = useQueryClient();
  const { data: a } = useQuery({ queryKey: ["announcements", "detail", id], queryFn: () => api<Announcement & { recipients: Recipient[] }>(`/announcements/${id}`), refetchInterval: 20_000 });
  const [filter, setFilter] = useState<"all" | "pending" | "answered">("all");
  const recips = (a?.recipients ?? []).filter((r) => filter === "all" || (filter === "answered" ? !!r.responded_at : !r.acknowledged_at));
  const answers = (a?.recipients ?? []).filter((r) => r.response);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="xl" title={a?.title ?? "Annonce"} description={a ? `${look(a).label} · envoyée ${timeAgo(a.created_at)}${a.author_name ? ` par ${a.author_name}` : ""}` : undefined}
            footer={a && <div className="flex w-full justify-between gap-2">
              {a.status === "active" ? <Button variant="outline" onClick={async () => { await act(() => api(`/announcements/${a.id}/close`, { method: "POST" }), { ok: "Annonce clôturée", qc, keys: [["announcements"]] }); }}><XCircle /> Clôturer</Button> : <span />}
              <Button onClick={onClose}>Fermer</Button></div>}>
      {!a ? <div className="py-10 text-center text-sm text-muted-foreground">Chargement…</div> : (
        <div className="grid gap-6 lg:grid-cols-[1fr_1.1fr]">
          <div className="space-y-4">
            <div className="flex items-center gap-2"><StatusBadge a={a} />{a.subject && <span className="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-xs font-medium"><Tag className="size-3" /> {a.subject}</span>}</div>
            <p className="whitespace-pre-wrap rounded-xl border border-border/80 bg-muted/20 p-4 text-sm leading-relaxed">{a.body}</p>
            <div className="space-y-3 rounded-xl border border-border/80 p-4">
              <Meter value={a.seen_count} total={a.recipient_count} label="Vues" icon={Eye} color="bg-blue-500" />
              <Meter value={a.acknowledged_count} total={a.recipient_count} label="Confirmées" icon={CheckCheck} color="bg-emerald-500" />
              {a.response_required && <Meter value={a.answered_count} total={a.recipient_count} label="Réponses" icon={MessageSquareReply} color="bg-violet-500" />}
            </div>
            {answers.length > 0 && (
              <div className="space-y-2">
                <div className="text-sm font-semibold">Réponses ({answers.length})</div>
                {answers.map((r) => (
                  <div key={r.user_id} className="flex gap-3 rounded-xl border border-border/80 p-3">
                    <Avatar name={r.full_name} className="size-8" />
                    <div className="min-w-0"><div className="text-sm font-medium">{r.full_name} <span className="text-xs font-normal text-muted-foreground">· {r.responded_at && timeAgo(r.responded_at)}</span></div>
                      <p className="whitespace-pre-wrap text-sm text-muted-foreground">{r.response}</p></div>
                  </div>))}
              </div>
            )}
          </div>
          <div>
            <div className="mb-3 flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-sm font-semibold"><Users className="size-4" /> Destinataires ({a.recipient_count})</span>
              <div className="inline-flex rounded-lg border border-border/80 bg-muted/50 p-0.5 text-xs">
                {([["all", "Tous"], ["pending", "En attente"], ...(a.response_required ? [["answered", "Ont répondu"]] : [])] as [typeof filter, string][]).map(([v, l]) => (
                  <button key={v} type="button" onClick={() => setFilter(v)} className={cn("rounded-md px-2.5 py-1 font-medium transition", filter === v ? "bg-card text-foreground shadow-sm" : "text-muted-foreground")}>{l}</button>))}
              </div>
            </div>
            <div className="max-h-[420px] divide-y divide-border/60 overflow-y-auto rounded-xl border border-border/80">
              {recips.map((r) => (
                <div key={r.user_id} className="flex items-center gap-3 px-3 py-2.5">
                  <Avatar name={r.full_name} className="size-8" />
                  <div className="min-w-0 flex-1"><div className="truncate text-sm font-medium">{r.full_name}</div><div className="truncate text-xs text-muted-foreground">{r.email}</div></div>
                  {r.responded_at ? <Badge tone="blue"><MessageSquareReply className="size-3" /> Répondu</Badge>
                    : r.acknowledged_at ? <Badge tone="green"><CheckCheck className="size-3" /> Confirmé</Badge>
                    : r.seen_at ? <Badge tone="amber"><Eye className="size-3" /> Vu</Badge>
                    : <Badge tone="neutral">Pas encore vu</Badge>}
                </div>))}
              {!recips.length && <div className="p-6 text-center text-sm text-muted-foreground">Personne dans cette catégorie.</div>}
            </div>
          </div>
        </div>
      )}
    </Dialog>
  );
}
