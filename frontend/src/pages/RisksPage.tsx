import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertOctagon, Bot, CalendarX, Euro, Plus, Radar, RefreshCw, Search, Settings2, ShieldCheck, UserX } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { cn, formatDateTime } from "@/utils/format";
import { Avatar, Badge, Button, Card, CardHeader, EmptyState, Input, PageHeader, Select, StatCard, Tabs } from "@/components/ui/primitives";
import { NewRiskDialog, RiskDetailDialog } from "@/features/risks/RiskDialogs";
import { LEVEL, PROBABILITY, STATUS, euro, levelOf, type Level, type Risk, type RiskConfig, type Summary } from "@/features/risks/shared";

type Tab = "active" | "accepted" | "closed" | "all";

export default function RisksPage() {
  const qc = useQueryClient();
  const cfg = useQuery({ queryKey: ["risks", "config"], queryFn: () => api<RiskConfig>("/risks/config") });
  const enabled = !!cfg.data?.enabled;
  const summary = useQuery({ queryKey: ["risks", "summary"], queryFn: () => api<Summary>("/risks/summary"), enabled });
  const [tab, setTab] = useState<Tab>("active");
  const [level, setLevel] = useState<Level | "">("");
  const [category, setCategory] = useState("");
  const [cell, setCell] = useState<{ p: number; i: number } | null>(null);
  const [q, setQ] = useState("");
  const list = useQuery({ queryKey: ["risks", "list", tab], queryFn: () => api<{ items: Risk[]; categories: Record<string, string> }>("/risks", { query: { status: tab === "all" ? undefined : tab } }), enabled });
  const [openId, setOpenId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [running, setRunning] = useState(false);

  const items = useMemo(() => (list.data?.items ?? []).filter((r) => (!level || r.level === level) && (!category || r.category === category)
    && (!cell || (r.probability === cell.p && r.impact === cell.i)) && (!q || `${r.reference} ${r.title}`.toLowerCase().includes(q.toLowerCase()))), [list.data, level, category, cell, q]);

  if (cfg.isLoading) return null;
  if (!enabled) return (
    <>
      <PageHeader title="Gestion des risques" />
      <Card><EmptyState icon={Radar} title="Module non activé" description="La gestion des risques s'active par l'administrateur de votre organisation, avec les modèles adaptés à votre métier."
                         action={cfg.data?.can_administer ? <Button asChild><Link to="/admin/risks"><Settings2 /> Activer le module</Link></Button> : undefined} /></Card>
    </>
  );
  const s = summary.data;
  const th = s?.thresholds ?? { moderate: 5, high: 10, critical: 15 };
  const evaluate = async () => {
    setRunning(true);
    try {
      const r = await api<{ detected: number; created: number; updated: number; resolved: number }>("/risks/evaluate", { method: "POST" });
      toast.success(`Analyse terminée : ${r.detected} risque(s) détecté(s), ${r.created} nouveau(x), ${r.resolved} résolu(s)`);
      qc.invalidateQueries({ queryKey: ["risks"] });
    } catch (e) { toast.error((e as Error).message); } finally { setRunning(false); }
  };
  const critHigh = (s?.by_level.critical ?? 0) + (s?.by_level.high ?? 0);

  return (
    <div className="space-y-6">
      <PageHeader title="Gestion des risques"
                  description={s ? `Modèles : ${s.templates.map((t) => t.name).join(", ")}${s.last_evaluated_at ? ` · dernière analyse ${formatDateTime(s.last_evaluated_at)}` : ""}` : undefined}
                  actions={<div className="flex gap-2">
                    {cfg.data?.can_administer && <Button variant="outline" asChild><Link to="/admin/risks"><Settings2 /> Paramétrer</Link></Button>}
                    {cfg.data?.can_manage && <Button variant="outline" loading={running} onClick={evaluate}><RefreshCw /> Analyser maintenant</Button>}
                    {cfg.data?.can_manage && <Button onClick={() => setCreating(true)}><Plus /> Nouveau risque</Button>}
                  </div>} />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Risques ouverts" value={s?.open ?? "…"} icon={Radar} tone="violet" hint={`${s?.treated ?? 0} traité(s) ou accepté(s)`} />
        <StatCard label="Critiques et élevés" value={critHigh} icon={AlertOctagon} tone={critHigh ? "rose" : "emerald"} hint={`${s?.by_level.critical ?? 0} critique(s)`} />
        <StatCard label="Exposition estimée" value={euro(s?.exposure ?? 0)} icon={Euro} tone="amber" hint="Somme des montants en jeu détectés" />
        <StatCard label="À organiser" value={(s?.unowned ?? 0) + (s?.overdue_treatments ?? 0)} icon={UserX} tone="blue"
                  hint={`${s?.unowned ?? 0} sans responsable · ${s?.overdue_treatments ?? 0} échéance(s) dépassée(s)`} />
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,420px)_1fr]">
        <Card>
          <CardHeader icon={Radar} title="Carte des risques" description="Cliquez sur une case pour filtrer le registre." />
          <div className="px-5 pb-5">{s && <Heatmap data={s.heatmap} thresholds={th} selected={cell} onSelect={setCell} />}</div>
        </Card>
        <div className="grid gap-6">
          <Card>
            <CardHeader icon={ShieldCheck} title="Évolution sur 90 jours" description="Score cumulé des risques ouverts et exposition." />
            <div className="px-5 pb-5">{s && <Trend data={s.trend} />}</div>
          </Card>
          <Card>
            <CardHeader title="Par catégorie" />
            <div className="space-y-2.5 px-5 pb-5">
              {!s?.by_category.length && <p className="text-sm text-muted-foreground">Aucun risque ouvert.</p>}
              {s?.by_category.map((c) => {
                const max = Math.max(...s.by_category.map((x) => x.score), 1);
                return (
                  <button key={c.category} type="button" onClick={() => setCategory(category === c.category ? "" : c.category)}
                          className={cn("block w-full rounded-lg px-2 py-1.5 text-left transition hover:bg-muted/50", category === c.category && "bg-primary/[0.06] ring-1 ring-primary/30")}>
                    <div className="mb-1 flex items-center justify-between gap-2 text-sm"><span className="font-medium">{c.name}</span>
                      <span className="text-xs text-muted-foreground">{c.count} risque(s) · score {c.score}{c.exposure ? ` · ${euro(c.exposure)}` : ""}</span></div>
                    <div className="h-2 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-gradient-to-r from-amber-400 via-orange-500 to-rose-500" style={{ width: `${(100 * c.score) / max}%` }} /></div>
                  </button>);
              })}
            </div>
          </Card>
        </div>
      </div>

      <Card>
        <div className="flex flex-wrap items-center gap-3 border-b border-border/70 p-4">
          <Tabs value={tab} onChange={setTab} items={[{ value: "active", label: "Actifs" }, { value: "accepted", label: "Acceptés" }, { value: "closed", label: "Clos" }, { value: "all", label: "Tous" }]} />
          <div className="ml-auto flex flex-wrap items-center gap-2">
            <Input icon={Search} placeholder="Rechercher" value={q} onChange={(e) => setQ(e.target.value)} className="w-48" />
            <Select value={level} onChange={(e) => setLevel(e.target.value as Level | "")} className="w-36"><option value="">Tous niveaux</option>{(["critical", "high", "moderate", "low"] as Level[]).map((l) => <option key={l} value={l}>{LEVEL[l].label}</option>)}</Select>
            <Select value={category} onChange={(e) => setCategory(e.target.value)} className="w-48"><option value="">Toutes catégories</option>{Object.entries(list.data?.categories ?? {}).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
            {cell && <Badge tone="blue">P{cell.p} × I{cell.i} <button type="button" onClick={() => setCell(null)} aria-label="Retirer le filtre" className="ml-1">×</button></Badge>}
          </div>
        </div>
        {items.length === 0 ? <EmptyState icon={ShieldCheck} title={list.isLoading ? "Chargement…" : "Aucun risque dans cette vue"} description={tab === "active" ? "Lancez une analyse ou ajoutez un risque identifié par votre équipe." : undefined} /> : (
          <ul className="divide-y divide-border/60">
            {items.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => setOpenId(r.id)} className="flex w-full items-center gap-4 px-4 py-3 text-left transition hover:bg-muted/40">
                  <span className={cn("flex size-11 shrink-0 flex-col items-center justify-center rounded-xl leading-none", LEVEL[r.level].cell)}>
                    <span className="text-base font-bold tabular-nums">{r.score}</span><span className="text-[9px] font-medium opacity-90">{LEVEL[r.level].label}</span>
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2"><span className="text-xs font-medium text-muted-foreground">{r.reference}</span><span className="truncate font-semibold">{r.title}</span>
                      {r.source === "auto" && <Badge tone="blue"><Bot className="size-3" /> Détecté</Badge>}</span>
                    <span className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-muted-foreground">
                      <span>{r.category_name}</span>
                      {r.count != null && r.source === "auto" && <span>{r.count} élément(s)</span>}
                      <span>{PROBABILITY[r.probability - 1]} · impact {r.impact}/5</span>
                      {r.residual_score != null && <span className={LEVEL[levelOf(r.residual_score, th)].text}>résiduel {r.residual_score}</span>}
                    </span>
                  </span>
                  <span className="hidden w-28 text-right text-sm font-medium tabular-nums md:block">{r.exposure ? euro(r.exposure) : ""}</span>
                  <span className="hidden w-40 items-center gap-2 lg:flex">{r.owner_name ? <><Avatar name={r.owner_name} className="size-6 text-[9px] ring-0" /><span className="truncate text-xs">{r.owner_name}</span></> : <span className="text-xs text-muted-foreground">Sans responsable</span>}</span>
                  <span className="hidden w-28 text-xs sm:block">{r.due_date ? <span className={cn("inline-flex items-center gap-1", new Date(r.due_date) < new Date() && r.status !== "closed" ? "text-destructive" : "text-muted-foreground")}><CalendarX className="size-3" />{new Date(r.due_date).toLocaleDateString("fr-FR")}</span> : ""}</span>
                  <Badge tone={STATUS[r.status].tone}>{STATUS[r.status].label}</Badge>
                </button>
              </li>))}
          </ul>)}
      </Card>
      {openId && <RiskDetailDialog id={openId} thresholds={th} canManage={!!cfg.data?.can_manage} onClose={() => setOpenId(null)} />}
      <NewRiskDialog open={creating} onClose={() => setCreating(false)} categories={list.data?.categories ?? {}} thresholds={th} />
    </div>
  );
}

function Heatmap({ data, thresholds, selected, onSelect }: { data: number[][]; thresholds: Summary["thresholds"]; selected: { p: number; i: number } | null; onSelect: (c: { p: number; i: number } | null) => void }) {
  return (
    <div className="flex gap-2">
      <div className="flex flex-col items-center justify-center"><span className="-rotate-90 whitespace-nowrap text-[11px] font-medium text-muted-foreground">Impact →</span></div>
      <div className="flex-1">
        <div className="grid grid-cols-[auto_repeat(5,minmax(0,1fr))] gap-1.5">
          {[5, 4, 3, 2, 1].map((i) => (
            <div key={i} className="contents">
              <span className="flex items-center justify-end pr-1 text-[11px] tabular-nums text-muted-foreground">{i}</span>
              {[1, 2, 3, 4, 5].map((p) => {
                const n = data[i - 1]?.[p - 1] ?? 0;
                const lv = levelOf(p * i, thresholds);
                const on = selected?.p === p && selected?.i === i;
                return (
                  <button key={p} type="button" onClick={() => onSelect(on ? null : { p, i })} aria-label={`Probabilité ${p}, impact ${i} : ${n} risque(s)`}
                          className={cn("relative flex aspect-square items-center justify-center rounded-lg text-sm font-bold tabular-nums transition", LEVEL[lv].cell,
                                        n ? "opacity-100 shadow-sm hover:scale-105" : "opacity-25 hover:opacity-50", on && "ring-4 ring-primary ring-offset-2 ring-offset-card")}>
                    {n || ""}
                  </button>);
              })}
            </div>))}
          <span />
          {[1, 2, 3, 4, 5].map((p) => <span key={p} className="text-center text-[11px] tabular-nums text-muted-foreground">{p}</span>)}
        </div>
        <div className="mt-1 text-center text-[11px] font-medium text-muted-foreground">Probabilité →</div>
        <div className="mt-3 flex flex-wrap justify-center gap-3 text-[11px] text-muted-foreground">
          {(["low", "moderate", "high", "critical"] as Level[]).map((l) => <span key={l} className="inline-flex items-center gap-1"><span className={cn("size-2.5 rounded-sm", LEVEL[l].dot)} />{LEVEL[l].label}</span>)}
        </div>
      </div>
    </div>
  );
}

function Trend({ data }: { data: Summary["trend"] }) {
  if (data.length < 2) return <p className="py-6 text-center text-sm text-muted-foreground">La courbe apparaîtra après quelques jours d'analyse.</p>;
  const W = 600, H = 150, P = 6;
  const maxS = Math.max(...data.map((d) => d.score), 1), maxE = Math.max(...data.map((d) => d.exposure), 1);
  const x = (i: number) => P + (i * (W - 2 * P)) / (data.length - 1);
  const line = (k: "score" | "exposure", max: number) => data.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${(H - P - ((d[k] as number) / max) * (H - 2 * P)).toFixed(1)}`).join(" ");
  const last = data[data.length - 1];
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-36 w-full" role="img" aria-label="Évolution du score et de l'exposition">
        <defs><linearGradient id="rg" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="rgb(244 63 94)" stopOpacity=".25" /><stop offset="1" stopColor="rgb(244 63 94)" stopOpacity="0" /></linearGradient></defs>
        <path d={`${line("score", maxS)} L${x(data.length - 1)},${H - P} L${x(0)},${H - P} Z`} fill="url(#rg)" />
        <path d={line("score", maxS)} fill="none" stroke="rgb(244 63 94)" strokeWidth="2.5" strokeLinejoin="round" />
        <path d={line("exposure", maxE)} fill="none" stroke="rgb(245 158 11)" strokeWidth="2" strokeDasharray="5 4" />
      </svg>
      <div className="mt-2 flex flex-wrap gap-4 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 bg-rose-500" /> Score cumulé : <b className="text-foreground">{last.score}</b></span>
        <span className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 border-t-2 border-dashed border-amber-500" /> Exposition : <b className="text-foreground">{euro(last.exposure)}</b></span>
        <span>{new Date(data[0].day).toLocaleDateString("fr-FR")} → {new Date(last.day).toLocaleDateString("fr-FR")}</span>
      </div>
    </div>
  );
}
