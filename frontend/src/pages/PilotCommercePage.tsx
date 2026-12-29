import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Plug, X } from "lucide-react";
import { api } from "@/api/client";
import { act, euros } from "@/lib/act";
import { useSessionStore } from "@/stores/session";
import { timeAgo } from "@/utils/format";
import { Badge, Button, Card, CardHeader, Field, Input, PageHeader, Select, SwitchField, Textarea, Tabs } from "@/components/ui/primitives";
import { InvoiceList, type InvoiceT } from "@/features/billing/InvoiceList";
import { Dialog } from "@/components/ui/overlay";
import { BillingTable, REQ_STATUS, groupByCart, type BillingT, type LicenceRequestT } from "@/pages/LicencesPage";
import { ModuleIcon } from "@/components/ui/moduleIcons";
import { confirm } from "@/components/ui/confirm";

type Price = { module: string; label: string; billing_mode: "per_user" | "per_tenant"; unit_price_cents: number; currency: string; is_active: boolean; configured: boolean; description: string | null };
type Tenant = { id: string; name: string };
type Seller = { name: string; address: string; vat_number: string; registration: string; email: string; iban: string; vat_rate: number; payment_days: number; prefix: string; legal_mentions: string };
type Kinds = Record<string, { label: string; config: string[]; secrets: string[] }>;

export default function PilotCommercePage() {
  const qc = useQueryClient();
  const admin = (useSessionStore((s) => s.session?.platform_capabilities) ?? []).includes("platform:administer");
  const [tab, setTab] = useState<"requests" | "invoices" | "prices" | "billing" | "connectors">("requests");
  const { data: inv } = useQuery({ queryKey: ["pilot-invoices"], enabled: tab === "invoices", queryFn: () => api<{ invoices: InvoiceT[]; to_invoice: { tenant_id: string; tenant: string; lines: number; amount_cents: number }[] }>("/platform/invoices") });
  const { data: sellerData } = useQuery({ queryKey: ["pilot-seller"], enabled: tab === "invoices", queryFn: () => api<Seller>("/platform/billing/seller") });
  const [seller, setSeller] = useState<Seller | null>(null);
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
  const decideCart = (cartId: string, approve: boolean) => {
    const comment = approve ? null : window.prompt("Motif du refus") ?? null;
    if (!approve && !comment) return;
    act(() => api(`/platform/licence-carts/${cartId}/decision`, { method: "POST", body: { approve, comment } }),
        { ok: approve ? "Panier accordé : licences actives et facturées" : "Panier refusé", qc, keys: [["pilot-requests"], ["pilot-billing"]] });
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
      <Tabs value={tab} onChange={setTab} items={[
        { value: "requests", label: "Demandes", count: requests.filter((r) => r.status === "pending_pilot").length }, { value: "invoices", label: "Factures" },
        { value: "prices", label: "Prix des modules" }, { value: "billing", label: "Facturation" }, { value: "connectors", label: "Connecteurs" }]} />
      {tab === "requests" && (
        <Card><ul className="divide-y">{groupByCart(requests).map((g) => {
          const first = g.rows[0];
          const sum = g.rows.reduce((a, r) => a + r.annual_amount_cents, 0);
          const waiting = g.rows.filter((r) => r.status === "pending_pilot");
          return (
            <li key={g.key} className="px-5 py-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{first.tenant} — {g.cart ? `panier de ${g.rows.length} ligne(s)` : first.module_label}</span>
                <span className="text-xs text-muted-foreground">{first.requested_by_name} · validé par {first.admin_decided_by_name ?? "—"} · {timeAgo(first.created_at)} · {euros(sum, first.currency)} / an</span>
                {admin && waiting.length > 0 && <span className="ml-auto flex gap-2">
                  <Button size="sm" variant="outline" onClick={() => g.cart ? decideCart(g.key, false) : decide(first, false)}><X /> Refuser</Button>
                  <Button size="sm" onClick={() => g.cart ? decideCart(g.key, true) : decide(first, true)}><Check /> {g.cart ? "Accorder le panier" : "Accorder"}</Button></span>}
              </div>
              <ul className="mt-2 space-y-1.5">{g.rows.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center gap-2">
                  <ModuleIcon code={r.module} size="sm" /><span>{r.module_label}{r.billing_mode === "per_user" ? ` × ${r.quantity}` : ""}</span>
                  <span className="text-xs tabular-nums text-muted-foreground">{euros(r.annual_amount_cents, r.currency)} / an</span>
                  <Badge tone={REQ_STATUS[r.status]?.tone}>{REQ_STATUS[r.status]?.label ?? r.status}</Badge>
                </li>))}</ul>
              {first.comment && <p className="mt-1 text-xs text-muted-foreground">« {first.comment} »</p>}
            </li>);
        })}{!requests.length && <li className="px-5 py-6 text-sm text-muted-foreground">Aucune demande.</li>}</ul></Card>)}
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
      {tab === "invoices" && (
        <div className="space-y-5">
          <Card>
            <CardHeader title="À facturer" description={sellerData?.name ? `Émetteur : ${sellerData.name} · TVA ${sellerData.vat_rate} % · paiement ${sellerData.payment_days} j` : "Renseignez d'abord les coordonnées de l'émetteur."}
                        actions={admin && sellerData && <Button size="sm" variant="outline" onClick={() => setSeller(sellerData)}>Coordonnées de l'émetteur</Button>} />
            <ul className="divide-y">{(inv?.to_invoice ?? []).map((t) => (
              <li key={t.tenant_id} className="flex items-center gap-3 px-5 py-3 text-sm">
                <span className="flex-1"><span className="font-medium">{t.tenant}</span> <span className="text-muted-foreground">· {t.lines} ligne(s) · {euros(t.amount_cents)} HT</span></span>
                {admin && <Button size="sm" disabled={!sellerData?.name} onClick={() => act(() => api("/platform/invoices", { method: "POST", body: { tenant_id: t.tenant_id } }), { ok: "Facture émise", qc, keys: [["pilot-invoices"]] })}>Émettre la facture</Button>}
              </li>))}
              {!inv?.to_invoice.length && <li className="px-5 py-4 text-sm text-muted-foreground">Toutes les lignes de facturation sont facturées.</li>}</ul>
          </Card>
          <Card>
            <CardHeader title="Factures émises" />
            <InvoiceList invoices={inv?.invoices ?? []} pdfBase="/platform/invoices" showTenant actions={(i) => admin && i.status === "issued" ? <>
              <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/invoices/${i.id}/status`, { method: "POST", body: { status: "paid" } }), { ok: "Marquée payée", qc, keys: [["pilot-invoices"]] })}>Payée</Button>
              <Button size="sm" variant="ghost" onClick={async () => (await confirm(`Annuler la facture ${i.number} ? Ses lignes redeviendront facturables.`)) && act(() => api(`/platform/invoices/${i.id}/status`, { method: "POST", body: { status: "cancelled" } }), { ok: "Facture annulée", qc, keys: [["pilot-invoices"]] })}>Annuler</Button></> : null} />
          </Card>
        </div>)}
      <Dialog open={!!seller} onOpenChange={(o) => !o && setSeller(null)} title="Coordonnées de l'émetteur des factures" size="lg"
              footer={<Button onClick={() => seller && act(() => api("/platform/billing/seller", { method: "PUT", body: seller }), { ok: "Coordonnées enregistrées", qc, keys: [["pilot-seller"]] }).then(() => setSeller(null))}>Enregistrer</Button>}>
        {seller && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Raison sociale"><Input value={seller.name} onChange={(e) => setSeller({ ...seller, name: e.target.value })} /></Field>
          <Field label="E-mail"><Input value={seller.email} onChange={(e) => setSeller({ ...seller, email: e.target.value })} /></Field>
          <div className="sm:col-span-2"><Field label="Adresse"><Textarea rows={3} value={seller.address} onChange={(e) => setSeller({ ...seller, address: e.target.value })} /></Field></div>
          <Field label="N° TVA"><Input value={seller.vat_number} onChange={(e) => setSeller({ ...seller, vat_number: e.target.value })} /></Field>
          <Field label="SIRET / RCS / capital"><Input value={seller.registration} onChange={(e) => setSeller({ ...seller, registration: e.target.value })} /></Field>
          <Field label="IBAN"><Input value={seller.iban} onChange={(e) => setSeller({ ...seller, iban: e.target.value })} /></Field>
          <Field label="Préfixe de numérotation"><Input value={seller.prefix} onChange={(e) => setSeller({ ...seller, prefix: e.target.value.toUpperCase() })} /></Field>
          <Field label="Taux de TVA (%)"><Input type="number" min={0} max={50} step="0.1" value={seller.vat_rate} onChange={(e) => setSeller({ ...seller, vat_rate: Number(e.target.value) })} /></Field>
          <Field label="Délai de paiement (jours)"><Input type="number" min={0} max={120} value={seller.payment_days} onChange={(e) => setSeller({ ...seller, payment_days: Number(e.target.value) })} /></Field>
          <div className="sm:col-span-2"><Field label="Mentions légales (pénalités de retard, indemnité forfaitaire…)"><Textarea rows={2} value={seller.legal_mentions} onChange={(e) => setSeller({ ...seller, legal_mentions: e.target.value })} /></Field></div>
        </div>}
      </Dialog>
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
