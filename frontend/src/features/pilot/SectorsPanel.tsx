import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, Calculator, CheckCircle2, Layers, Lock, Plus, Share2, Truck, Users2, XCircle } from "lucide-react";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { cn } from "@/utils/format";
import { Badge, Button, Input } from "@/components/ui/primitives";

type Socle = { code: string; name: string; description: string | null; version: string; dependencies: string[];
  document_types: { code: string; label: string }[]; object_types: number; workflows: number; is_base: boolean };
type ServiceRow = { id: string; code: string; name: string; is_active: boolean; shared_resources: number;
  socles: { code: string; version: string; status: string }[] };
type Step = { socle: string; status: string; error?: string; from_service?: string | null; shared_resources?: number };

const ICONS: Record<string, typeof Layers> = {
  "administration-finance-pme": Briefcase, "cabinet-comptable": Calculator, "rh-paie-formation": Users2, "transit-transport": Truck, "ged-generique": Layers,
};
const SERVICE_FOR: Record<string, [string, string]> = {
  "administration-finance-pme": ["FINANCE", "Administration & Finance"], "cabinet-comptable": ["COMPTABILITE", "Cabinet comptable"],
  "rh-paie-formation": ["RH", "Ressources humaines"], "transit-transport": ["TRANSPORT", "Transit & Transport"], "ged-generique": ["GENERAL", "Général"],
};
const STEP_LABEL: Record<string, string> = { completed: "installé", completed_with_warnings: "installé", already_installed: "déjà installé", shared: "partagé", error: "erreur" };

/** Pilot · choose the business sectors of an organisation: one service per sector, with its default socle
 *  (sector socle + dependencies) and optional additional socles. */
export function SectorsPanel({ tenantId, canAdmin }: { tenantId: string; canAdmin: boolean }) {
  const qc = useQueryClient();
  const catalog = useQuery({ queryKey: ["pilot-socles"], queryFn: () => api<Socle[]>("/platform/socles") });
  const services = useQuery({ queryKey: ["pilot-sectors", tenantId], queryFn: () => api<ServiceRow[]>(`/platform/tenants/${tenantId}/sectors`) });
  const [sector, setSector] = useState<string | null>(null);
  const [extra, setExtra] = useState<string[]>([]);
  const [svc, setSvc] = useState({ code: "", name: "" });
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ service: { name: string; created: boolean }; steps: Step[]; ok: boolean } | null>(null);

  const byCode = useMemo(() => Object.fromEntries((catalog.data ?? []).map((s) => [s.code, s])), [catalog.data]);
  const name = (c: string) => byCode[c]?.name ?? c;
  // Default socle = the sector socle and everything it depends on (dependencies first).
  const defaults = useMemo(() => {
    if (!sector || !byCode[sector]) return [] as string[];
    const out: string[] = [];
    const visit = (c: string) => { (byCode[c]?.dependencies ?? []).forEach(visit); if (!out.includes(c)) out.push(c); };
    visit(sector);
    return out;
  }, [sector, byCode]);
  const sectors = (catalog.data ?? []).filter((s) => !s.is_base);

  const choose = (code: string) => {
    setSector(code); setExtra([]); setResult(null);
    const [c, n] = SERVICE_FOR[code] ?? [code.toUpperCase().replace(/-/g, "_"), byCode[code]?.name ?? code];
    setSvc({ code: c, name: n });
  };
  const activate = async () => {
    if (!sector) return;
    setBusy(true);
    const r = await act(() => api<{ service: { name: string; created: boolean }; steps: Step[]; ok: boolean }>(`/platform/tenants/${tenantId}/sectors`, {
      method: "POST", body: { service_code: svc.code, service_name: svc.name, socles: [sector, ...extra] } }),
      { ok: undefined, qc, keys: [["pilot-sectors", tenantId]] });
    setBusy(false);
    if (r) { setResult(r); if (r.ok) setSector(null); }
  };

  return (
    <div className="space-y-5">
      <section>
        <h3 className="mb-2 text-sm font-semibold">Services et socles de l'organisation</h3>
        {services.data?.length ? (
          <ul className="divide-y rounded-lg border text-sm">
            {services.data.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-2 px-3 py-2.5">
                <div className="min-w-40 flex-1"><div className="font-medium">{s.name}</div><div className="text-xs text-muted-foreground">{s.code}</div></div>
                {s.socles.map((x) => <Badge key={x.code} tone={x.status.startsWith("completed") ? "blue" : "red"}>{name(x.code)}</Badge>)}
                {s.shared_resources > 0 && <Badge tone="neutral"><Share2 className="mr-1 inline size-3" />{s.shared_resources} référentiel(s) partagé(s)</Badge>}
                {!s.socles.length && !s.shared_resources && <span className="text-xs text-muted-foreground">Aucun socle</span>}
              </li>))}
          </ul>
        ) : <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">Aucun service pour l'instant : choisissez un secteur d'activité ci-dessous.</p>}
      </section>

      {canAdmin && (
        <section className="space-y-3">
          <h3 className="text-sm font-semibold">Activer un secteur d'activité</h3>
          <div className="grid gap-2 sm:grid-cols-2">
            {sectors.map((s) => {
              const Icon = ICONS[s.code] ?? Layers;
              return (
                <button key={s.code} type="button" onClick={() => choose(s.code)} data-testid={`sector-${s.code}`}
                        className={cn("flex items-start gap-3 rounded-xl border p-3 text-left transition hover:border-primary/50 hover:bg-primary/[0.03]",
                                      sector === s.code && "border-primary bg-primary/[0.05] ring-2 ring-primary/15")}>
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary"><Icon className="size-[18px]" /></span>
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold">{s.name}</span>
                    <span className="line-clamp-2 block text-xs text-muted-foreground">{s.description}</span>
                    <span className="mt-1 block text-[11px] text-muted-foreground">{s.document_types.length} types de documents · {s.workflows} circuit(s)</span>
                  </span>
                </button>);
            })}
          </div>

          {sector && (
            <div className="space-y-4 rounded-xl border bg-muted/30 p-4" data-testid="sector-form">
              <div className="grid gap-2 sm:grid-cols-[1fr_180px]">
                <label className="text-xs font-medium">Nom du service<Input className="mt-1" value={svc.name} onChange={(e) => setSvc({ ...svc, name: e.target.value })} /></label>
                <label className="text-xs font-medium">Code<Input className="mt-1 font-mono" value={svc.code} onChange={(e) => setSvc({ ...svc, code: e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, "_") })} /></label>
              </div>
              <div>
                <div className="mb-1.5 text-xs font-medium">Socle par défaut <span className="font-normal text-muted-foreground">(chargé automatiquement)</span></div>
                <div className="flex flex-wrap gap-1.5">
                  {defaults.map((c) => <span key={c} className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2.5 py-1 text-xs font-medium text-primary"><Lock className="size-3" />{name(c)}</span>)}
                </div>
                <p className="mt-1.5 text-xs text-muted-foreground">Types de documents : {defaults.flatMap((c) => byCode[c]?.document_types ?? []).map((d) => d.label).filter((v, i, a) => a.indexOf(v) === i).slice(0, 12).join(", ")}…</p>
              </div>
              <div>
                <div className="mb-1.5 text-xs font-medium">Socles supplémentaires <span className="font-normal text-muted-foreground">(facultatif)</span></div>
                <div className="flex flex-wrap gap-2">
                  {(catalog.data ?? []).filter((c) => !defaults.includes(c.code)).map((c) => (
                    <label key={c.code} className={cn("flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs", extra.includes(c.code) && "border-primary bg-primary/[0.05]")}>
                      <input type="checkbox" checked={extra.includes(c.code)} onChange={(e) => setExtra(e.target.checked ? [...extra, c.code] : extra.filter((x) => x !== c.code))} />
                      {c.name}
                    </label>))}
                </div>
              </div>
              <p className="text-xs text-muted-foreground">Si un socle est déjà installé dans un autre service de l'organisation, ses référentiels sont partagés avec ce service au lieu d'être dupliqués. Relancer l'activation ne crée rien en double.</p>
              <div className="flex gap-2">
                <Button size="sm" loading={busy} disabled={!svc.name.trim() || svc.code.length < 2} onClick={activate}><Plus /> Activer le secteur</Button>
                <Button size="sm" variant="outline" onClick={() => setSector(null)}>Annuler</Button>
              </div>
            </div>)}

          {result && (
            <div className={cn("space-y-1.5 rounded-xl border p-3 text-sm", result.ok ? "border-success/30 bg-success/5" : "border-destructive/30 bg-destructive/5")} data-testid="sector-result">
              <div className="font-medium">{result.ok ? "Secteur activé" : "Activation incomplète"} · service « {result.service.name} »{result.service.created ? " créé" : ""}</div>
              {result.steps.map((s) => (
                <div key={s.socle} className="flex flex-wrap items-center gap-2 text-xs">
                  {s.status === "error" ? <XCircle className="size-3.5 text-destructive" /> : <CheckCircle2 className="size-3.5 text-success" />}
                  <span className="font-medium">{name(s.socle)}</span><span className="text-muted-foreground">{STEP_LABEL[s.status] ?? s.status}</span>
                  {s.status === "shared" && s.from_service && <span className="text-muted-foreground">depuis « {s.from_service} »</span>}
                  {s.error && <span className="text-destructive">{s.error}</span>}
                </div>))}
              <p className="pt-1 text-xs text-muted-foreground">Les champs détaillés et les circuits se complètent ensuite dans les designers de l'organisation.</p>
            </div>)}
        </section>)}
    </div>
  );
}
