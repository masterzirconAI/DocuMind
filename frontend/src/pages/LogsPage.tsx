import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eraser, ShieldCheck } from "lucide-react";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { useCan, useSessionStore } from "@/stores/session";
import { formatDateTime } from "@/utils/format";
import { Badge, Button, Card, Field, Input, PageHeader, Select } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

type Row = { tenant_id: string | null; tenant?: string; at: string; type: string; status: string; actor: string | null; target: string | null; details: unknown };
type Tenant = { id: string; name: string };
const SOURCES: Record<string, string> = {
  audit: "Journal d'audit (immuable)", pipeline: "Traitements", rules: "Gestionnaires d'événements", webhooks: "Webhooks",
  connectors: "Connecteurs", shares: "Accès aux partages externes", notifications: "Notifications",
};
const tone = (s: string) => (/fail|error|reject|denied/i.test(s) ? "red" : /pending|running|queued|non lu/i.test(s) ? "amber" : "green") as "red" | "amber" | "green";

/** Events & logs console. ``platform`` = Pilot view across organisations, grouped by tenant. */
export default function LogsPage({ platform = false }: { platform?: boolean }) {
  const can = useCan();
  const caps = useSessionStore((s) => s.session?.platform_capabilities ?? []);
  const qc = useQueryClient();
  const [source, setSource] = useState("audit");
  const [q, setQ] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [tenantId, setTenantId] = useState("");
  const [purge, setPurge] = useState(false);
  const [before, setBefore] = useState("");
  const [detail, setDetail] = useState<Row | null>(null);
  const { data: tenants = [] } = useQuery({ queryKey: ["platform-tenants-brief"], enabled: platform,
    queryFn: () => api<{ items: Tenant[] } | Tenant[]>("/platform/tenants").then((r) => (Array.isArray(r) ? r : r.items)) });
  const query = { source, q: q || undefined, from: from ? `${from}T00:00:00Z` : undefined, to: to ? `${to}T23:59:59Z` : undefined, tenant_id: tenantId || undefined };
  const { data, isFetching } = useQuery({
    queryKey: ["logs", platform, query],
    queryFn: () => api<{ items: Row[]; by_tenant?: Record<string, number> }>(platform ? "/platform/logs" : "/logs", { query }),
  });
  const canPurge = source !== "audit" && (platform ? caps.includes("platform:administer") : can("tenant_settings:administer"));
  const doPurge = () => act(() => api<{ deleted: number }>(`${platform ? "/platform/logs" : "/logs"}/${source}`, {
    method: "DELETE", query: { before: `${before}T00:00:00Z`, tenant_id: platform ? tenantId || undefined : undefined },
  }), {}).then((r) => { if (r) { setPurge(false); qc.invalidateQueries({ queryKey: ["logs"] }); import("sonner").then(({ toast }) => toast.success(`${r.deleted} entrée(s) supprimée(s)`)); } });

  const rows = data?.items ?? [];
  const grouped = platform && !tenantId ? Object.entries(rows.reduce<Record<string, Row[]>>((acc, r) => { (acc[r.tenant ?? "—"] ??= []).push(r); return acc; }, {})) : [["", rows] as const];

  return (
    <div>
      <PageHeader title={platform ? "Événements & logs — plateforme" : "Événements & logs"}
                  description={platform ? "Tous les événements de toutes les organisations, regroupés par organisation." : "Tout ce qui se passe dans votre organisation, avec filtres. Le journal d'audit est infalsifiable et ne peut pas être purgé."}
                  actions={canPurge && <Button variant="outline" onClick={() => setPurge(true)}><Eraser /> Nettoyer</Button>} />
      <Card className="mb-4 grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
        <Select value={source} onChange={(e) => setSource(e.target.value)}>{Object.entries(SOURCES).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
        {platform && <Select value={tenantId} onChange={(e) => setTenantId(e.target.value)}><option value="">Toutes les organisations</option>{tenants.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select>}
        <Input placeholder={source === "audit" ? "Action ou e-mail…" : "Recherche (audit)"} value={q} onChange={(e) => setQ(e.target.value)} disabled={source !== "audit"} />
        <Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="Du" />
        <Input type="date" value={to} onChange={(e) => setTo(e.target.value)} aria-label="Au" />
      </Card>
      {platform && data?.by_tenant && !tenantId && (
        <div className="mb-4 flex flex-wrap gap-2">{Object.entries(data.by_tenant).map(([t, n]) => <Badge key={t} tone="outline">{t} · {n}</Badge>)}</div>)}
      {source === "audit" && <p className="mb-3 flex items-center gap-1.5 text-xs text-muted-foreground"><ShieldCheck className="size-3.5" /> Chaîne de hachage : chaque entrée référence la précédente, toute modification serait détectée.</p>}
      {grouped.map(([tenant, items]) => (
        <Card key={tenant} className="mb-4 overflow-x-auto">
          {tenant && <div className="border-b px-4 py-2 text-sm font-semibold">{tenant} <span className="font-normal text-muted-foreground">· {items.length}</span></div>}
          <table className="w-full text-sm">
            <thead className="border-b bg-muted/40 text-xs text-muted-foreground"><tr>
              <th className="px-4 py-2 text-left font-medium">Date</th><th className="px-4 py-2 text-left font-medium">Événement</th>
              <th className="px-4 py-2 text-left font-medium">Statut</th><th className="px-4 py-2 text-left font-medium">Acteur</th><th className="px-4 py-2 text-left font-medium">Cible</th></tr></thead>
            <tbody className="divide-y">
              {items.map((r, i) => (
                <tr key={i} className="cursor-pointer hover:bg-muted/40" onClick={() => setDetail(r)}>
                  <td className="whitespace-nowrap px-4 py-2 text-xs text-muted-foreground">{formatDateTime(r.at)}</td>
                  <td className="px-4 py-2 font-mono text-xs">{r.type}</td>
                  <td className="px-4 py-2"><Badge tone={tone(r.status)}>{r.status}</Badge></td>
                  <td className="px-4 py-2 text-xs">{r.actor ?? "—"}</td>
                  <td className="max-w-xs truncate px-4 py-2 text-xs text-muted-foreground">{r.target}</td>
                </tr>))}
              {!items.length && <tr><td colSpan={5} className="px-4 py-10 text-center text-sm text-muted-foreground">{isFetching ? "Chargement…" : "Aucun événement."}</td></tr>}
            </tbody>
          </table>
        </Card>))}
      <Dialog open={!!detail} onOpenChange={(o) => !o && setDetail(null)} title={detail?.type ?? ""} size="lg">
        <pre className="max-h-[60vh] overflow-auto rounded-md bg-muted p-3 text-xs">{JSON.stringify(detail, null, 2)}</pre>
      </Dialog>
      <Dialog open={purge} onOpenChange={setPurge} title={`Nettoyer : ${SOURCES[source]}`}
              description="Supprime définitivement les entrées antérieures à la date choisie. Les traitements en cours sont conservés. L'action est elle-même tracée dans l'audit."
              footer={<><Button variant="outline" onClick={() => setPurge(false)}>Annuler</Button><Button variant="destructive" onClick={doPurge} disabled={!before}>Supprimer</Button></>}>
        <Field label="Supprimer avant le"><Input type="date" value={before} onChange={(e) => setBefore(e.target.value)} /></Field>
      </Dialog>
    </div>
  );
}
