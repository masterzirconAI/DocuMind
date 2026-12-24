import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, Calculator, Gauge, Landmark, Radar, Settings2, Truck, UsersRound, FolderTree, ArrowRight } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { cn } from "@/utils/format";
import { Badge, Button, Card, CardHeader, ChoiceCard, Input, PageHeader, Select, Switch } from "@/components/ui/primitives";
import { LEVEL, levelOf, type Catalog, type RiskConfig } from "@/features/risks/shared";

const TEMPLATE_ICONS: Record<string, typeof Radar> = { ged: FolderTree, finance: Landmark, accounting: Calculator, hr: UsersRound, transport: Truck };
const PARAM_LABELS: Record<string, { label: string; unit: string }> = {
  days: { label: "Délai toléré", unit: "jours" }, window_days: { label: "Alerter avant l'échéance", unit: "jours" },
  threshold_pct: { label: "Seuil d'alerte", unit: "%" }, min_days: { label: "Durée minimale du lien", unit: "jours" },
  unit_amount: { label: "Coût forfaitaire par élément échu", unit: "€" }, amount_pct: { label: "Part du montant retenue", unit: "%" },
};

export default function RiskSettingsPage() {
  const qc = useQueryClient();
  const cfg = useQuery({ queryKey: ["risks", "config"], queryFn: () => api<RiskConfig>("/risks/config") });
  const cat = useQuery({ queryKey: ["risks", "catalog"], queryFn: () => api<Catalog>("/risks/catalog") });
  const [f, setF] = useState<RiskConfig | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (cfg.data) setF(structuredClone(cfg.data)); }, [cfg.data]);
  if (!f || !cat.data) return null;

  const setScenario = (code: string, patch: { enabled?: boolean; impact?: number; params?: Record<string, number> }) =>
    setF({ ...f, scenarios: { ...f.scenarios, [code]: { ...f.scenarios[code], ...patch, params: { ...(f.scenarios[code]?.params ?? {}), ...(patch.params ?? {}) } } } });
  const toggleTemplate = (code: string) => setF({ ...f, templates: f.templates.includes(code) ? f.templates.filter((t) => t !== code) : [...f.templates, code] });
  const save = async () => {
    setBusy(true);
    try {
      const r = await api<RiskConfig & { evaluation: { detected: number } | null }>("/risks/config", { method: "PUT",
        body: { enabled: f.enabled, templates: f.templates, thresholds: f.thresholds, scenarios: f.scenarios } });
      toast.success(r.evaluation ? `Paramètres enregistrés — ${r.evaluation.detected} risque(s) détecté(s)` : "Paramètres enregistrés");
      qc.invalidateQueries({ queryKey: ["risks"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const chosen = cat.data.templates.filter((t) => f.templates.includes(t.code));
  const th = f.thresholds;
  const thOk = th.moderate < th.high && th.high < th.critical;
  const activeCount = chosen.reduce((n, t) => n + t.scenarios.filter((s) => f.scenarios[s.code]?.enabled !== false).length, 0);

  return (
    <div className="space-y-6 pb-20">
      <PageHeader title="Gestion des risques" description="Activez le module et adaptez le calcul des risques à votre métier."
                  actions={f.enabled && cfg.data?.enabled ? <Button variant="outline" asChild><Link to="/risks">Voir le registre <ArrowRight /></Link></Button> : undefined} />

      <Card className={cn("overflow-hidden", f.enabled && "ring-2 ring-primary/30")}>
        <div className="flex flex-wrap items-center gap-4 p-5">
          <span className={cn("flex size-12 items-center justify-center rounded-2xl", f.enabled ? "gradient-brand text-white" : "bg-muted text-muted-foreground")}><Radar className="size-6" /></span>
          <div className="min-w-0 flex-1">
            <div className="font-semibold">Module de gestion des risques</div>
            <p className="text-sm text-muted-foreground">Analyse quotidienne de vos documents selon les scénarios de votre métier, registre, carte des risques et plans de traitement.</p>
          </div>
          <Switch checked={f.enabled} onChange={(v) => setF({ ...f, enabled: v })} label="Activer le module" />
        </div>
      </Card>

      <Card>
        <CardHeader icon={Briefcase} title="Vos métiers" description="Chaque modèle apporte ses catégories, son échelle d'impact et ses scénarios de détection. Combinez-en plusieurs si besoin." />
        <div className="grid gap-3 px-5 pb-5 sm:grid-cols-2 xl:grid-cols-3">
          {cat.data.templates.map((t) => (
            <ChoiceCard key={t.code} checked={f.templates.includes(t.code)} onChange={() => toggleTemplate(t.code)} icon={TEMPLATE_ICONS[t.code] ?? Briefcase}
                        title={<span className="flex items-center gap-2">{t.name}<Badge tone="outline">{t.scenarios.length} scénarios</Badge></span>} description={t.description} />
          ))}
        </div>
      </Card>

      <Card>
        <CardHeader icon={Gauge} title="Seuils de criticité" description="Score = probabilité (1 à 5) × impact (1 à 5). Ajustez le niveau d'exigence de votre organisation." />
        <div className="grid gap-6 px-5 pb-5 lg:grid-cols-[1fr_260px]">
          <div className="grid gap-4 sm:grid-cols-3">
            {(["moderate", "high", "critical"] as const).map((k) => (
              <label key={k} className="space-y-1.5">
                <span className="flex items-center gap-1.5 text-sm font-medium"><span className={cn("size-2.5 rounded-sm", LEVEL[k].dot)} />{LEVEL[k].label} à partir de</span>
                <Input type="number" min={2} max={25} value={th[k]} onChange={(e) => setF({ ...f, thresholds: { ...th, [k]: Number(e.target.value) } })} aria-invalid={!thOk} />
              </label>))}
            {!thOk && <p className="text-xs font-medium text-destructive sm:col-span-3">Les seuils doivent être croissants : modéré &lt; élevé &lt; critique.</p>}
          </div>
          <div className="grid grid-cols-5 gap-1" aria-label="Aperçu de la matrice">
            {[5, 4, 3, 2, 1].flatMap((i) => [1, 2, 3, 4, 5].map((p) => (
              <span key={`${i}-${p}`} className={cn("flex aspect-square items-center justify-center rounded-md text-[11px] font-semibold tabular-nums", LEVEL[levelOf(p * i, th)].cell)}>{p * i}</span>)))}
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader icon={Settings2} title="Scénarios de détection" description={`${activeCount} scénario(s) actif(s). Ajustez l'impact pour votre activité et les paramètres de détection.`} />
        <div className="space-y-6 px-5 pb-5">
          {chosen.map((t) => {
            const Icon = TEMPLATE_ICONS[t.code] ?? Briefcase;
            return (
              <section key={t.code}>
                <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold"><Icon className="size-4 text-primary" /> {t.name}</h3>
                <div className="divide-y divide-border/60 rounded-xl border border-border/80">
                  {t.scenarios.map((s) => {
                    const o = f.scenarios[s.code] ?? {};
                    const on = o.enabled !== false;
                    const params = Object.entries(s.params).filter(([k, v]) => k in PARAM_LABELS && typeof v === "number");
                    return (
                      <div key={s.code} className={cn("grid gap-3 p-4 lg:grid-cols-[1fr_auto]", !on && "opacity-60")}>
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{s.title}</span><Badge tone="neutral">{t.categories[s.category]}</Badge></div>
                          <p className="mt-0.5 text-xs text-muted-foreground">{s.why}</p>
                          {on && params.length > 0 && (
                            <div className="mt-3 flex flex-wrap gap-3">
                              {params.map(([k, v]) => (
                                <label key={k} className="text-xs">
                                  <span className="mb-1 block text-muted-foreground">{PARAM_LABELS[k].label}</span>
                                  <Input type="number" min={0} className="h-8 w-36 text-sm" suffix={PARAM_LABELS[k].unit}
                                         value={o.params?.[k] ?? (v as number)} onChange={(e) => setScenario(s.code, { params: { [k]: Number(e.target.value) } })} />
                                </label>))}
                            </div>)}
                        </div>
                        <div className="flex items-start gap-3">
                          {on && <label className="text-xs"><span className="mb-1 block text-muted-foreground">Impact</span>
                            <Select className="h-8 w-48 text-sm" value={o.impact ?? s.impact} onChange={(e) => setScenario(s.code, { impact: Number(e.target.value) })}>
                              {t.impact_labels.map((l, i) => <option key={i} value={i + 1}>{i + 1} · {l}</option>)}</Select></label>}
                          <div className="pt-5"><Switch checked={on} onChange={(v) => setScenario(s.code, { enabled: v })} label={`Activer ${s.title}`} /></div>
                        </div>
                      </div>);
                  })}
                </div>
              </section>);
          })}
          {!chosen.length && <p className="text-sm text-muted-foreground">Choisissez au moins un métier.</p>}
        </div>
      </Card>

      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-border/70 bg-card/90 backdrop-blur md:left-64">
        <div className="flex items-center justify-end gap-3 py-3 pl-6 pr-6 sm:pr-48">
          <span className="mr-auto text-sm text-muted-foreground">{f.enabled ? "L'enregistrement lance une analyse immédiate." : "Module désactivé : aucune analyse ne sera faite."}</span>
          <Button variant="outline" onClick={() => cfg.data && setF(structuredClone(cfg.data))}>Annuler</Button>
          <Button loading={busy} disabled={!thOk || !f.templates.length} onClick={save}>Enregistrer</Button>
        </div>
      </div>
    </div>
  );
}
