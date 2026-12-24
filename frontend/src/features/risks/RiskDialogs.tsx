import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CalendarClock, FileText, History, Lightbulb, Lock, Radar, Sparkles, Target } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { cn, formatDateTime } from "@/utils/format";
import { Badge, Button, Field, FormSection, Input, Select, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import type { Directory } from "@/features/announcements/shared";
import { RiskScale } from "./RiskScale";
import { LEVEL, PROBABILITY, STATUS, euro, levelOf, type RiskDetail, type RiskStatus, type Summary } from "./shared";

const ACTIONS: Record<string, string> = {
  created: "Création", detected: "Détection", reopened: "Réapparition", resolved: "Clôture automatique", updated: "Réévaluation", status: "Changement de statut",
};

function useDirectory(enabled: boolean) {
  return useQuery({ queryKey: ["announcements", "audience"], queryFn: () => api<Directory>("/announcements/audience"), enabled, staleTime: 300_000 });
}

function ScoreTile({ p, i, thresholds, label }: { p: number | null; i: number | null; thresholds: Summary["thresholds"]; label: string }) {
  const score = p && i ? p * i : null;
  const lv = score ? levelOf(score, thresholds) : null;
  return (
    <div className="flex items-center gap-3 rounded-xl border border-border/80 p-3">
      <span className={cn("flex size-12 items-center justify-center rounded-xl text-lg font-bold tabular-nums", lv ? LEVEL[lv].cell : "bg-muted text-muted-foreground")}>{score ?? "—"}</span>
      <div><div className="text-xs text-muted-foreground">{label}</div><div className="text-sm font-semibold">{lv ? LEVEL[lv].label : "Non évalué"}</div>
        {score && <div className="text-[11px] text-muted-foreground">P{p} × I{i}</div>}</div>
    </div>
  );
}

export function RiskDetailDialog({ id, thresholds, canManage, onClose }: { id: string; thresholds: Summary["thresholds"]; canManage: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const { data: r } = useQuery({ queryKey: ["risks", "detail", id], queryFn: () => api<RiskDetail>(`/risks/${id}`) });
  const dir = useDirectory(canManage);
  const [f, setF] = useState<Partial<RiskDetail> & { note?: string }>({});
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (r) setF({ impact: r.impact, probability: r.probability, residual_probability: r.residual_probability, residual_impact: r.residual_impact,
                                  status: r.status, treatment: r.treatment, owner_id: r.owner_id, due_date: r.due_date, note: "" }); }, [r]);
  if (!r) return <Dialog open onOpenChange={(o) => !o && onClose()} title="Risque" size="xl"><div className="py-10 text-center text-sm text-muted-foreground">Chargement…</div></Dialog>;
  const auto = r.source === "auto";
  const save = async () => {
    setBusy(true);
    try {
      const body: Record<string, unknown> = { impact: f.impact, residual_probability: f.residual_probability ?? null, residual_impact: f.residual_impact ?? null,
        status: f.status, treatment: f.treatment || null, owner_id: f.owner_id || null, due_date: f.due_date || null, note: f.note || null };
      if (!auto) body.probability = f.probability;
      await api(`/risks/${r.id}`, { method: "PATCH", body });
      toast.success("Risque mis à jour");
      qc.invalidateQueries({ queryKey: ["risks"] });
      onClose();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const lv = LEVEL[r.level];
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="xl" title={`${r.reference} · ${r.title}`}
            description={`${r.category_name}${r.template_name ? ` · ${r.template_name}` : ""} · ${auto ? "détecté automatiquement" : "saisi manuellement"}`}
            footer={canManage ? <div className="flex w-full justify-end gap-2"><Button variant="outline" onClick={onClose}>Annuler</Button><Button loading={busy} onClick={save}>Enregistrer</Button></div> : undefined}>
      <div className="grid gap-6 lg:grid-cols-[1.15fr_1fr]">
        <div className="space-y-5">
          <div className="grid gap-3 sm:grid-cols-3">
            <div className={cn("flex items-center gap-3 rounded-xl p-3", lv.cell)}>
              <span className="text-3xl font-bold tabular-nums">{r.score}</span>
              <div className="text-xs leading-tight"><div className="font-semibold">{lv.label}</div><div className="opacity-85">P{r.probability} × I{r.impact}</div></div>
            </div>
            <div className="rounded-xl border border-border/80 p-3"><div className="text-xs text-muted-foreground">Exposition estimée</div><div className="text-lg font-semibold">{euro(r.exposure)}</div>
              {r.evidence.amount_total ? <div className="text-[11px] text-muted-foreground">sur {euro(r.evidence.amount_total)} concernés</div> : null}</div>
            <div className="rounded-xl border border-border/80 p-3"><div className="text-xs text-muted-foreground">Éléments concernés</div><div className="text-lg font-semibold">{r.evidence.count ?? "—"}{r.evidence.total ? <span className="text-xs font-normal text-muted-foreground"> / {r.evidence.total}</span> : null}</div></div>
          </div>
          {r.scenario && (
            <div className="space-y-2 rounded-xl border border-primary/20 bg-primary/[0.03] p-4">
              <p className="flex gap-2 text-sm"><Lightbulb className="mt-0.5 size-4 shrink-0 text-amber-500" /><span><b>Pourquoi c'est important.</b> {r.scenario.why}</span></p>
              <p className="flex gap-2 text-sm"><Target className="mt-0.5 size-4 shrink-0 text-primary" /><span><b>Action recommandée.</b> {r.scenario.action}</span></p>
            </div>
          )}
          {!auto && r.description && <p className="whitespace-pre-wrap rounded-xl border border-border/80 p-4 text-sm">{r.description}</p>}
          {r.evidence.items.length > 0 && (
            <div>
              <div className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><FileText className="size-4" /> Éléments détectés{r.evidence.detected_on && <span className="text-xs font-normal text-muted-foreground">· analyse du {new Date(r.evidence.detected_on).toLocaleDateString("fr-FR")}</span>}</div>
              <ul className="max-h-64 divide-y divide-border/60 overflow-y-auto rounded-xl border border-border/80">
                {r.evidence.items.map((it, i) => (
                  <li key={i} className="flex items-center gap-3 px-3 py-2 text-sm">
                    <span className="min-w-0 flex-1"><span className="block truncate font-medium">{it.title}</span><span className="block text-xs text-muted-foreground">{it.detail}</span></span>
                    {it.document_id ? <Link to={`/documents/${it.document_id}`} className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-primary hover:underline">Ouvrir <ArrowRight className="size-3" /></Link>
                      : <Lock className="size-3.5 shrink-0 text-muted-foreground" aria-label="Non accessible" />}
                  </li>))}
              </ul>
              {(r.evidence.count ?? 0) > r.evidence.items.length && <p className="mt-1 text-xs text-muted-foreground">Les {r.evidence.items.length} premiers sur {r.evidence.count}.</p>}
            </div>
          )}
          <div>
            <div className="mb-2 flex items-center gap-1.5 text-sm font-semibold"><History className="size-4" /> Historique</div>
            <ol className="relative space-y-3 border-l border-border pl-4">
              {r.history.map((h, i) => (
                <li key={i} className="text-sm">
                  <span className="absolute -left-[5px] mt-1.5 size-2.5 rounded-full bg-primary/70 ring-4 ring-card" />
                  <div className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">{ACTIONS[h.action] ?? h.action}</span>
                    {h.from_score != null && h.to_score != null && h.from_score !== h.to_score && <span>score {h.from_score} → {h.to_score}</span>}
                    {h.from_score == null && h.to_score != null && <span>score {h.to_score}</span>}
                    <span>· {h.user_name ?? "Analyse automatique"} · {formatDateTime(h.created_at)}</span>
                  </div>
                  {h.note && <p className="text-sm">{h.note}</p>}
                </li>))}
            </ol>
          </div>
        </div>

        <div className="space-y-5">
          <FormSection title="Évaluation" icon={Radar}>
            <Field label="Probabilité" hint={auto ? "Calculée à chaque analyse selon le nombre d'éléments détectés." : undefined}>
              <div className="relative">
                <RiskScale name="Probabilité" value={f.probability ?? null} onChange={(v) => setF({ ...f, probability: v })} labels={PROBABILITY} disabled={!canManage || auto} />
                {auto && <Sparkles className="absolute -right-1 -top-1 size-3.5 text-primary" />}
              </div>
            </Field>
            <Field label="Impact pour votre métier"><RiskScale name="Impact" value={f.impact ?? null} onChange={(v) => setF({ ...f, impact: v })} labels={r.impact_labels} disabled={!canManage} /></Field>
          </FormSection>
          <FormSection title="Traitement" icon={Target}>
            <div className="grid gap-3 sm:grid-cols-2">
              <ScoreTile p={auto ? r.probability : f.probability ?? null} i={f.impact ?? null} thresholds={thresholds} label="Risque brut" />
              <ScoreTile p={f.residual_probability ?? null} i={f.residual_impact ?? null} thresholds={thresholds} label="Risque résiduel visé" />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Probabilité résiduelle" optional><Select disabled={!canManage} value={f.residual_probability ?? ""} onChange={(e) => setF({ ...f, residual_probability: e.target.value ? Number(e.target.value) : null })}>
                <option value="">—</option>{PROBABILITY.map((l, i) => <option key={i} value={i + 1}>{i + 1} · {l}</option>)}</Select></Field>
              <Field label="Impact résiduel" optional><Select disabled={!canManage} value={f.residual_impact ?? ""} onChange={(e) => setF({ ...f, residual_impact: e.target.value ? Number(e.target.value) : null })}>
                <option value="">—</option>{r.impact_labels.map((l, i) => <option key={i} value={i + 1}>{i + 1} · {l}</option>)}</Select></Field>
            </div>
            <Field label="Mesures"><Textarea rows={3} disabled={!canManage} value={f.treatment ?? ""} onChange={(e) => setF({ ...f, treatment: e.target.value })} placeholder="Actions décidées pour réduire le risque" /></Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Responsable"><Select disabled={!canManage} value={f.owner_id ?? ""} onChange={(e) => setF({ ...f, owner_id: e.target.value || null })}>
                <option value="">Non attribué</option>{r.owner_id && !dir.data?.users.some((u) => u.id === r.owner_id) && <option value={r.owner_id}>{r.owner_name}</option>}
                {dir.data?.users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</Select></Field>
              <Field label="Échéance"><Input icon={CalendarClock} type="date" disabled={!canManage} value={f.due_date ?? ""} onChange={(e) => setF({ ...f, due_date: e.target.value || null })} /></Field>
            </div>
            <Field label="Statut"><Select disabled={!canManage} value={f.status} onChange={(e) => setF({ ...f, status: e.target.value as RiskStatus })}>
              {(Object.keys(STATUS) as RiskStatus[]).map((s) => <option key={s} value={s}>{STATUS[s].label}</option>)}</Select></Field>
            {canManage && <Field label="Note pour l'historique" optional><Input value={f.note ?? ""} maxLength={2000} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder="Ex. : validé en comité de direction" /></Field>}
          </FormSection>
        </div>
      </div>
    </Dialog>
  );
}

export function NewRiskDialog({ open, onClose, categories, thresholds }: { open: boolean; onClose: () => void; categories: Record<string, string>; thresholds: Summary["thresholds"] }) {
  const qc = useQueryClient();
  const dir = useDirectory(open);
  const empty = { title: "", description: "", category: Object.keys(categories)[0] ?? "other", probability: 3, impact: 3, exposure: "", treatment: "", owner_id: "", due_date: "" };
  const [f, setF] = useState(empty);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setF({ ...empty, category: Object.keys(categories)[0] ?? "other" }); }, [open]);  // eslint-disable-line react-hooks/exhaustive-deps
  const create = async () => {
    setBusy(true);
    try {
      await api("/risks", { method: "POST", body: { ...f, description: f.description || null, treatment: f.treatment || null, owner_id: f.owner_id || null,
                                                     due_date: f.due_date || null, exposure: f.exposure ? Number(f.exposure) : null } });
      toast.success("Risque ajouté au registre");
      qc.invalidateQueries({ queryKey: ["risks"] });
      onClose();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const score = f.probability * f.impact;
  const lv = levelOf(score, thresholds);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()} size="lg" title="Nouveau risque" description="Un risque identifié par votre équipe, hors détection automatique."
            footer={<div className="flex w-full items-center justify-between"><span className="inline-flex items-center gap-2 text-sm">Score <span className={cn("rounded-md px-2 py-0.5 font-bold tabular-nums", LEVEL[lv].cell)}>{score}</span> {LEVEL[lv].label}</span>
              <span className="flex gap-2"><Button variant="outline" onClick={onClose}>Annuler</Button><Button loading={busy} disabled={f.title.trim().length < 3} onClick={create}>Ajouter</Button></span></div>}>
      <div className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-[1fr_220px]">
          <Field label="Intitulé" required><Input value={f.title} maxLength={200} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="Ex. : Dépendance à un fournisseur unique" /></Field>
          <Field label="Catégorie" required><Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{Object.entries(categories).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        </div>
        <Field label="Description" optional><Textarea rows={2} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="Cause, conséquence, périmètre" /></Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Probabilité"><RiskScale name="Probabilité" value={f.probability} onChange={(v) => setF({ ...f, probability: v })} labels={PROBABILITY} /></Field>
          <Field label="Impact"><RiskScale name="Impact" value={f.impact} onChange={(v) => setF({ ...f, impact: v })} labels={["Négligeable", "Mineur", "Significatif", "Majeur", "Critique"]} /></Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Exposition (€)" optional><Input type="number" min={0} value={f.exposure} onChange={(e) => setF({ ...f, exposure: e.target.value })} /></Field>
          <Field label="Responsable" optional><Select value={f.owner_id} onChange={(e) => setF({ ...f, owner_id: e.target.value })}><option value="">Non attribué</option>{dir.data?.users.map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</Select></Field>
          <Field label="Échéance" optional><Input type="date" value={f.due_date} onChange={(e) => setF({ ...f, due_date: e.target.value })} /></Field>
        </div>
        <Field label="Mesures prévues" optional><Textarea rows={2} value={f.treatment} onChange={(e) => setF({ ...f, treatment: e.target.value })} /></Field>
        <p className="text-xs text-muted-foreground"><Badge tone="outline">Astuce</Badge> L'impact se lit selon l'échelle de votre métier, visible dans la fiche du risque après création.</p>
      </div>
    </Dialog>
  );
}
