import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Plug, X } from "lucide-react";
import { api } from "@/api/client";
import { act, euros } from "@/lib/act";
import { useSessionStore } from "@/stores/session";
import { timeAgo } from "@/utils/format";
import { Badge, Button, Card, CardHeader, Field, Input, PageHeader, Select, SwitchField } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { BillingTable, REQ_STATUS, type BillingT, type LicenceRequestT } from "@/pages/LicencesPage";

type Price = { module: string; label: string; billing_mode: "per_user" | "per_tenant"; unit_price_cents: number; currency: string; is_active: boolean; configured: boolean; description: string | null };
type Tenant = { id: string; name: string };
type Kinds = Record<string, { label: string; config: string[]; secrets: string[] }>;

export default function PilotCommercePage() {
  const qc = useQueryClient();
  const admin = (useSessionStore((s) => s.session?.platform_capabilities) ?? []).includes("platform:administer");
  const [tab, setTab] = useState<"requests" | "prices" | "billing" | "connectors">("requests");
  const { data: prices = [] } = useQuery({ queryKey: ["pilot-prices"], queryFn: () => api<Price[]>("/platform/prices") });
  const { data: requests = [] } = useQuery({ queryKey: ["pilot-requests"], queryFn: () => api<LicenceRequestT[]>("/platform/licence-requests") });
  const { data: billing } = useQuery({ queryKey: ["pilot-billing"], enabled: tab === "billing", queryFn: () => api<BillingT>("/platform/billing") });
  const { data: tenants = [] } = useQuery({ queryKey: ["platform-tenants-brief"], queryFn: () => api<Tenant[]>("/platform/tenants") });
  const { data: kinds = {} } = useQuery({ queryKey: ["connector-kinds-platform"], enabled: tab === "connectors", queryFn: () => api<Kinds>("/integrations/connectors/kinds").catch(() => ({})) });
  const [edit, setEdit] = useState<Price | null>(null);
  const [conn, setConn] = useState({ name: "", kind: "imap", all_tenants: false, tenant_ids: [] as string[], config: {} as Record<string, unknown>, secrets: {} as Record<string, string>, enable_module: true });

  const decide = (r: LicenceRequestT, approve: boolean) => {
    const comment = approve ? null : window.prompt("Motif du refus") ?? null;
    if (!approve && !comment) return;
    act(() => api(`/platform/licence-requests/${r.id}/decision`, { method: "POST", body: { approve, comment } }),
        { ok: approve ? "Licence accordée et facturée" : "Demande refusée", qc, keys: [["pilot-requests"], ["pilot-billing"]] });
  };
  const savePrice = () => edit && act(() => api(`/platform/prices/${edit.module}`, { method: "PUT", body: {
    billing_mode: edit.billing_mode, unit_price_cents: edit.unit_price_cents, currency: edit.currency || "EUR", is_active: edit.is_active, description: edit.description } }),
    { ok: "Prix enregistré", qc, keys: [["pilot-prices"]] }).then((r) => r && setEdit(null));
  const createConn = () => act(() => api<{ created: unknown[] }>("/platform/connectors", { method: "POST", body: conn }), {})
    .then((r) => r && import("sonner").then(({ toast }) => toast.success(`${r.created.length} connecteur(s) créé(s)`)));
  const k = kinds[conn.kind];

  return (
    <div className="space-y-5">
      <PageHeader title="Licences & facturation" description="Demandes de licences validées par les administrateurs, grille de prix, facturation et connecteurs par organisation." />
      <div className="flex gap-1 border-b">
        {([["requests", `Demandes (${requests.filter((r) => r.status === "pending_pilot").length})`], ["prices", "Prix des modules"], ["billing", "Facturation"], ["connectors", "Connecteurs"]] as const).map(([key, l]) => (
          <button key={key} onClick={() => setTab(key)} className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === key ? "border-primary font-medium" : "border-transparent text-muted-foreground"}`}>{l}</button>))}
      </div>
      {tab === "requests" && (
        <Card><ul className="divide-y">{requests.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
            <div className="min-w-0 flex-1"><div className="font-medium">{r.tenant} — {r.module_label}{r.billing_mode === "per_user" ? ` × ${r.quantity}` : ""}</div>
              <div className="text-xs text-muted-foreground">{r.requested_by_name} · validé par {r.admin_decided_by_name ?? "—"} · {timeAgo(r.created_at)} · {euros(r.annual_amount_cents, r.currency)} / an</div></div>
            <Badge tone={REQ_STATUS[r.status]?.tone}>{REQ_STATUS[r.status]?.label ?? r.status}</Badge>
            {admin && r.status === "pending_pilot" && <>
              <Button size="sm" variant="outline" onClick={() => decide(r, false)}><X /> Refuser</Button>
              <Button size="sm" onClick={() => decide(r, true)}><Check /> Accorder</Button></>}
          </li>))}{!requests.length && <li className="px-5 py-6 text-sm text-muted-foreground">Aucune demande.</li>}</ul></Card>)}
      {tab === "prices" && (
        <Card className="overflow-x-auto"><table className="w-full text-sm">
          <thead className="border-b bg-muted/40 text-xs text-muted-foreground"><tr><th className="px-4 py-2 text-left font-medium">Module</th><th className="px-4 py-2 text-left font-medium">Facturation</th><th className="px-4 py-2 text-right font-medium">Prix / an</th><th className="px-4 py-2 text-left font-medium">En vente</th><th /></tr></thead>
          <tbody className="divide-y">{prices.map((p) => (
            <tr key={p.module}><td className="px-4 py-2">{p.label}</td><td className="px-4 py-2">{p.billing_mode === "per_user" ? "par utilisateur" : "par organisation"}</td>
              <td className="px-4 py-2 text-right tabular-nums">{p.configured ? euros(p.unit_price_cents, p.currency) : "—"}</td>
              <td className="px-4 py-2">{p.configured && p.is_active ? <Badge tone="green">Oui</Badge> : <Badge>Non</Badge>}</td>
              <td className="px-4 py-2 text-right">{admin && <Button size="sm" variant="ghost" onClick={() => setEdit(p)}>Modifier</Button>}</td></tr>))}</tbody>
        </table></Card>)}
      {tab === "billing" && billing && <BillingTable billing={billing} showTenant />}
      {tab === "connectors" && (
        <Card>
          <CardHeader title="Configurer un connecteur pour une, plusieurs ou toutes les organisations" />
          <div className="grid gap-3 p-5 sm:grid-cols-2">
            <Field label="Nom"><Input value={conn.name} onChange={(e) => setConn({ ...conn, name: e.target.value })} /></Field>
            <Field label="Type"><Select value={conn.kind} onChange={(e) => setConn({ ...conn, kind: e.target.value, config: {} })}>{Object.entries(kinds).map(([key, v]) => <option key={key} value={key}>{v.label}</option>)}</Select></Field>
            {k?.config.map((f) => <Field key={f} label={f}><Input value={String(conn.config[f] ?? "")} onChange={(e) => setConn({ ...conn, config: { ...conn.config, [f]: f === "port" ? Number(e.target.value) : e.target.value } })} /></Field>)}
            {k?.secrets.map((f) => <Field key={f} label={f} hint="Chiffré par organisation"><Input type="password" value={conn.secrets[f] ?? ""} onChange={(e) => setConn({ ...conn, secrets: { ...conn.secrets, [f]: e.target.value } })} autoComplete="new-password" /></Field>)}
            <div className="sm:col-span-2 space-y-2">
              <SwitchField checked={conn.all_tenants} onChange={(v) => setConn({ ...conn, all_tenants: v })} label="Toutes les organisations actives" />
              {!conn.all_tenants && <div className="grid max-h-48 gap-1 overflow-y-auto rounded-md border p-2 sm:grid-cols-3">{tenants.map((t) => (
                <label key={t.id} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={conn.tenant_ids.includes(t.id)} onChange={() => setConn({ ...conn, tenant_ids: conn.tenant_ids.includes(t.id) ? conn.tenant_ids.filter((x) => x !== t.id) : [...conn.tenant_ids, t.id] })} />{t.name}</label>))}</div>}
              <SwitchField checked={conn.enable_module} onChange={(v) => setConn({ ...conn, enable_module: v })} label="Activer le composant connecteur pour ces organisations" />
            </div>
            <div className="sm:col-span-2"><Button onClick={createConn} disabled={!admin || !conn.name || (!conn.all_tenants && !conn.tenant_ids.length)}><Plug /> Créer</Button></div>
          </div>
        </Card>)}
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)} title={`Prix — ${edit?.label ?? ""}`} footer={<Button onClick={savePrice}>Enregistrer</Button>}>
        {edit && <div className="space-y-3">
          <Field label="Facturation"><Select value={edit.billing_mode} onChange={(e) => setEdit({ ...edit, billing_mode: e.target.value as Price["billing_mode"] })}><option value="per_user">Par utilisateur et par an</option><option value="per_tenant">Par organisation et par an</option></Select></Field>
          <Field label="Prix unitaire annuel (€)"><Input type="number" min={0} step="0.01" value={edit.unit_price_cents / 100} onChange={(e) => setEdit({ ...edit, unit_price_cents: Math.round(Number(e.target.value) * 100) })} /></Field>
          <Field label="Description"><Input value={edit.description ?? ""} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
          <SwitchField checked={edit.is_active} onChange={(v) => setEdit({ ...edit, is_active: v })} label="Proposé à la vente" />
        </div>}
      </Dialog>
    </div>
  );
}
