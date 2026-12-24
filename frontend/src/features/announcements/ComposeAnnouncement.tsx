import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Globe2, Info, MessageCircleQuestion, OctagonAlert, Search, ShieldCheck, Tag, TriangleAlert, Users, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { cn } from "@/utils/format";
import { Avatar, Button, ChoiceCard, Field, FormSection, Input, Switch, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { look, type AnnouncementKind, type Directory, type Severity } from "./shared";

type Target = "people" | "groups" | "services" | "all";

const KINDS: { value: AnnouncementKind; title: string; description: string; icon: typeof Info }[] = [
  { value: "incident", title: "Signaler un problème", description: "Panne, anomalie", icon: TriangleAlert },
  { value: "question", title: "Demander une info", description: "Réponse obligatoire", icon: MessageCircleQuestion },
  { value: "info", title: "Informer", description: "À lire et confirmer", icon: Info },
];

export function ComposeAnnouncement({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const dir = useQuery({ queryKey: ["announcements", "audience"], queryFn: () => api<Directory>("/announcements/audience"), enabled: open });
  const [kind, setKind] = useState<AnnouncementKind>("incident");
  const [severity, setSeverity] = useState<Severity>("warning");
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [needAnswer, setNeedAnswer] = useState(false);
  const [expires, setExpires] = useState("");
  const [target, setTarget] = useState<Target>("people");
  const [picked, setPicked] = useState<Record<Exclude<Target, "all">, string[]>>({ people: [], groups: [], services: [] });
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [count, setCount] = useState<number | null>(null);

  const audience = useMemo(() => ({ all: target === "all", users: picked.people, groups: picked.groups, services: picked.services }), [target, picked]);
  const empty = !audience.all && !picked.people.length && !picked.groups.length && !picked.services.length;

  useEffect(() => {  // live recipient count
    if (!open || empty) { setCount(null); return; }
    const t = setTimeout(() => {
      api<{ recipients: number }>("/announcements/preview", { method: "POST", body: audience }).then((r) => setCount(r.recipients)).catch(() => setCount(null));
    }, 250);
    return () => clearTimeout(t);
  }, [open, audience, empty]);

  const reset = () => {
    setKind("incident"); setSeverity("warning"); setTitle(""); setSubject(""); setBody(""); setNeedAnswer(false); setExpires("");
    setTarget("people"); setPicked({ people: [], groups: [], services: [] }); setQ("");
  };
  const close = () => { reset(); onClose(); };

  const d = dir.data;
  const options = target === "people"
    ? (d?.users ?? []).map((u) => ({ id: u.id, label: u.full_name, sub: [u.job_title, u.department].filter(Boolean).join(" · ") || u.email }))
    : target === "groups" ? (d?.groups ?? []).map((g) => ({ id: g.id, label: g.name, sub: `${g.member_count} membre${g.member_count > 1 ? "s" : ""}` }))
    : target === "services" ? (d?.services ?? []).map((s) => ({ id: s.id, label: s.name, sub: `${s.member_count} membre${s.member_count > 1 ? "s" : ""}` }))
    : [];
  const shown = options.filter((o) => !q || `${o.label} ${o.sub}`.toLowerCase().includes(q.toLowerCase()));
  const allNames = new Map([...(d?.users ?? []).map((u) => [u.id, u.full_name] as const), ...(d?.groups ?? []).map((g) => [g.id, g.name] as const),
                            ...(d?.services ?? []).map((s) => [s.id, s.name] as const)]);
  const chips = (["people", "groups", "services"] as const).flatMap((k) => picked[k].map((id) => ({ k, id })));
  const toggle = (id: string) => {
    if (target === "all") return;
    setPicked((p) => ({ ...p, [target]: p[target].includes(id) ? p[target].filter((x) => x !== id) : [...p[target], id] }));
  };

  const send = async () => {
    setBusy(true);
    try {
      const r = await api<{ recipient_count: number }>("/announcements", { method: "POST", body: {
        kind, severity: kind === "incident" ? severity : "info", title, subject: subject || null, body,
        response_required: kind === "question" || needAnswer, audience, expires_at: expires ? new Date(expires).toISOString() : null } });
      toast.success(`Annonce envoyée à ${r.recipient_count} personne${r.recipient_count > 1 ? "s" : ""}`);
      qc.invalidateQueries({ queryKey: ["announcements"] });
      close();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const preview = look({ kind, severity: kind === "incident" ? severity : "info" });
  const PIcon = preview.icon;
  const valid = title.trim().length >= 3 && body.trim().length >= 3 && !empty && count !== 0;

  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()} size="xl" title="Nouvelle annonce"
            description="Le message s'affiche en pop-up chez chaque destinataire, jusqu'à ce qu'il le confirme ou y réponde."
            footer={<div className="flex w-full items-center justify-between gap-3">
              <span className="text-sm text-muted-foreground" aria-live="polite">
                {empty ? "Choisissez au moins un destinataire" : count == null ? "Calcul des destinataires…" : count === 0 ? "Aucun destinataire actif" : <><b className="text-foreground">{count}</b> destinataire{count > 1 ? "s" : ""}</>}
              </span>
              <span className="flex gap-2"><Button variant="outline" onClick={close}>Annuler</Button>
                <Button loading={busy} disabled={!valid} onClick={send}>Envoyer l'annonce</Button></span>
            </div>}>
      <div className="grid gap-8 lg:grid-cols-[1fr_300px]">
        <div className="space-y-7">
          <FormSection title="Type d'annonce" icon={Tag}>
            <div className="grid gap-2 sm:grid-cols-3">
              {KINDS.map((k) => <ChoiceCard key={k.value} type="radio" name="kind" indicator={false} checked={kind === k.value} onChange={() => setKind(k.value)} icon={k.icon} title={k.title} description={k.description} />)}
            </div>
            {kind === "incident" && (
              <div role="radiogroup" aria-label="Gravité" className="flex flex-wrap gap-2">
                {([["info", "Mineur", Info], ["warning", "Important", TriangleAlert], ["critical", "Critique", OctagonAlert]] as const).map(([v, l, I]) => (
                  <button key={v} type="button" role="radio" aria-checked={severity === v} onClick={() => setSeverity(v)}
                          className={cn("inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm font-medium transition",
                                        severity === v ? (v === "critical" ? "border-rose-500 bg-rose-500 text-white" : v === "warning" ? "border-amber-500 bg-amber-500 text-white" : "border-primary bg-primary text-primary-foreground")
                                                       : "border-border bg-card text-muted-foreground hover:border-primary/40")}>
                    <I className="size-3.5" /> {l}
                  </button>))}
                {severity === "critical" && <span className="self-center text-xs text-muted-foreground">Envoyée aussi par e-mail si l'e-mail est configuré.</span>}
              </div>
            )}
          </FormSection>

          <FormSection title="Message" icon={MessageCircleQuestion}>
            <Field label="Titre" required><Input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)}
                                                  placeholder={kind === "incident" ? "Ex. : Imprimante du 2e étage hors service" : kind === "question" ? "Ex. : Facture fournisseur introuvable" : "Ex. : Nouvelle procédure d'archivage"} /></Field>
            {kind !== "info" && <Field label="Sujet" optional hint="Le dossier, client, document ou équipement concerné."><Input icon={Tag} value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} placeholder="Ex. : Fournisseur ACME — facture n° 42" /></Field>}
            <Field label="Message" required><Textarea rows={5} value={body} maxLength={10000} onChange={(e) => setBody(e.target.value)}
                                                     placeholder={kind === "question" ? "Décrivez précisément l'information dont vous avez besoin." : "Décrivez la situation, l'impact et la conduite à tenir."} /></Field>
            <div className="grid gap-4 sm:grid-cols-2">
              {kind !== "question" && <label className="flex items-center justify-between gap-3 rounded-xl border border-border/80 px-3 py-2.5 text-sm">
                <span><span className="font-medium">Réponse attendue</span><span className="block text-xs text-muted-foreground">Un champ de réponse sera obligatoire</span></span>
                <Switch checked={needAnswer} onChange={setNeedAnswer} label="Réponse attendue" />
              </label>}
              <Field label="Visible jusqu'au" optional><Input type="datetime-local" value={expires} onChange={(e) => setExpires(e.target.value)} /></Field>
            </div>
          </FormSection>

          <FormSection title="Destinataires" icon={Users}>
            <div className="grid grid-cols-2 gap-2">
              {([["people", "Personnes", Users], ["groups", "Groupes", ShieldCheck], ["services", "Services", Building2], ["all", "Toute l'organisation", Globe2]] as const)
                .filter(([v]) => v !== "all" || d?.can_address_all)
                .map(([v, l, I]) => <ChoiceCard key={v} type="radio" name="target" indicator={false} checked={target === v} onChange={() => { setTarget(v); setQ(""); }} icon={I}
                                                title={l} description={v === "all" ? `${d?.member_count ?? "…"} membres` : picked[v as Exclude<Target, "all">].length ? `${picked[v as Exclude<Target, "all">].length} choisi(s)` : undefined} />)}
            </div>
            {target !== "all" && (
              <div className="rounded-xl border border-border/80">
                <div className="border-b border-border/70 p-2"><Input icon={Search} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher…" className="border-0 shadow-none" /></div>
                <ul className="max-h-56 divide-y divide-border/60 overflow-y-auto" role="listbox" aria-multiselectable="true">
                  {dir.isLoading && <li className="p-4 text-center text-sm text-muted-foreground">Chargement…</li>}
                  {!dir.isLoading && !shown.length && <li className="p-4 text-center text-sm text-muted-foreground">Aucun résultat</li>}
                  {shown.map((o) => {
                    const on = picked[target].includes(o.id);
                    return (
                      <li key={o.id} role="option" aria-selected={on}>
                        <label className={cn("flex cursor-pointer items-center gap-3 px-3 py-2 transition hover:bg-muted/40", on && "bg-primary/[0.04]")}>
                          <input type="checkbox" checked={on} onChange={() => toggle(o.id)} />
                          {target === "people" ? <Avatar name={o.label} className="size-7 text-[10px]" /> : <span className="flex size-7 items-center justify-center rounded-lg bg-muted text-muted-foreground">{target === "groups" ? <ShieldCheck className="size-3.5" /> : <Building2 className="size-3.5" />}</span>}
                          <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{o.label}</span><span className="block truncate text-xs text-muted-foreground">{o.sub}</span></span>
                        </label>
                      </li>);
                  })}
                </ul>
              </div>
            )}
            {chips.length > 0 && target !== "all" && (
              <div className="flex flex-wrap gap-1.5">
                {chips.map(({ k, id }) => (
                  <span key={id} className="inline-flex items-center gap-1 rounded-full bg-primary/10 py-0.5 pl-2.5 pr-1 text-xs font-medium text-primary">
                    {allNames.get(id) ?? "…"}
                    <button type="button" aria-label="Retirer" onClick={() => setPicked((p) => ({ ...p, [k]: p[k].filter((x) => x !== id) }))} className="rounded-full p-0.5 hover:bg-primary/15"><X className="size-3" /></button>
                  </span>))}
              </div>
            )}
          </FormSection>
        </div>

        <aside className="hidden lg:block">
          <div className="sticky top-0 space-y-2">
            <div className="text-xs font-medium text-muted-foreground">Aperçu chez le destinataire</div>
            <div className="overflow-hidden rounded-2xl border border-border/80 bg-card shadow-lift">
              <div className={cn("flex items-start gap-3 bg-gradient-to-r p-4 text-white", preview.band)}>
                <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-white/20"><PIcon className="size-5" /></span>
                <div className="min-w-0"><div className="text-[11px] text-white/85">{preview.label}</div><div className="break-words text-sm font-semibold">{title || "Titre de l'annonce"}</div></div>
              </div>
              <div className="space-y-2 p-4">
                {subject && kind !== "info" && <span className="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-[11px] font-medium"><Tag className="size-3" /> {subject}</span>}
                <p className="line-clamp-6 whitespace-pre-wrap text-xs leading-relaxed text-muted-foreground">{body || "Votre message apparaîtra ici."}</p>
                {(kind === "question" || needAnswer) && <div className="h-12 rounded-lg border border-dashed border-border bg-muted/30 px-2 py-1.5 text-[11px] text-muted-foreground">Votre réponse…</div>}
              </div>
              <div className="flex justify-end border-t border-border/70 bg-muted/30 px-4 py-2">
                <span className="rounded-lg gradient-brand px-3 py-1 text-[11px] font-medium text-white">{kind === "question" || needAnswer ? "Envoyer ma réponse" : "J'ai compris"}</span>
              </div>
            </div>
          </div>
        </aside>
      </div>
    </Dialog>
  );
}
