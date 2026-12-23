import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeEuro, Check, Plus, X } from "lucide-react";
import { api } from "@/api/client";
import { act, euros } from "@/lib/act";
import { useCan } from "@/stores/session";
import { formatDate, timeAgo } from "@/utils/format";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, PageHeader, Select, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { InvoiceList, type InvoiceT } from "@/features/billing/InvoiceList";
import { ModuleIcon } from "@/components/ui/moduleIcons";

export interface LicenceRequestT {
  id: string; tenant: string | null; tenant_id: string; module: string; module_label: string; quantity: number; billing_mode: string;
  unit_price_cents: number; annual_amount_cents: number; currency: string; comment: string | null; status: string;
  requested_by_name: string | null; admin_decided_by_name: string | null; admin_comment: string | null; pilot_comment: string | null; created_at: string;
}
export interface BillingT {
  annual_total_cents: number; currency: string;
  entries: { id: string; tenant: string | null; module: string; description: string; quantity: number; unit_price_cents: number; amount_cents: number;
             currency: string; period_start: string; period_end: string; active: boolean }[];
}
type Buyer = { name: string; address: string; vat_number: string; email: string };
type CatalogueItem = { module: string; label: string; billing_mode: "per_user" | "per_tenant"; unit_price_cents: number; currency: string; enabled: boolean; description: string | null };

export const REQ_STATUS: Record<string, { label: string; tone: "amber" | "blue" | "green" | "red" }> = {
  pending_admin: { label: "En attente de l'administrateur", tone: "amber" }, pending_pilot: { label: "En attente de validation plateforme", tone: "blue" },
  approved: { label: "Accordée", tone: "green" }, rejected_admin: { label: "Refusée par l'administrateur", tone: "red" }, rejected_pilot: { label: "Refusée par la plateforme", tone: "red" },
};

export function BillingTable({ billing, showTenant = false }: { billing: BillingT; showTenant?: boolean }) {
  return (
    <Card className="overflow-x-auto">
      <CardHeader title="Facturation" description={`Total annuel en cours : ${euros(billing.annual_total_cents, billing.currency)}`} />
      {billing.entries.length === 0 ? <p className="p-5 text-sm text-muted-foreground">Aucune ligne de facturation.</p> : (
        <table className="w-full text-sm">
          <thead className="border-b bg-muted/40 text-xs text-muted-foreground"><tr>
            {showTenant && <th className="px-4 py-2 text-left font-medium">Organisation</th>}
            <th className="px-4 py-2 text-left font-medium">Ligne</th><th className="px-4 py-2 text-right font-medium">Qté</th>
            <th className="px-4 py-2 text-right font-medium">Prix unitaire / an</th><th className="px-4 py-2 text-right font-medium">Montant</th>
            <th className="px-4 py-2 text-left font-medium">Période</th></tr></thead>
          <tbody className="divide-y">{billing.entries.map((e) => (
            <tr key={e.id} className={e.active ? "" : "text-muted-foreground"}>
              {showTenant && <td className="px-4 py-2">{e.tenant}</td>}
              <td className="px-4 py-2">{e.description}</td><td className="px-4 py-2 text-right tabular-nums">{e.quantity}</td>
              <td className="px-4 py-2 text-right tabular-nums">{euros(e.unit_price_cents, e.currency)}</td>
              <td className="px-4 py-2 text-right font-medium tabular-nums">{euros(e.amount_cents, e.currency)}</td>
              <td className="px-4 py-2 text-xs">{formatDate(e.period_start)} → {formatDate(e.period_end)}</td>
            </tr>))}</tbody>
        </table>)}
    </Card>
  );
}

export default function LicencesPage() {
  const can = useCan();
  const qc = useQueryClient();
  const admin = can("tenant_settings:administer");
  const { data: catalogue = [] } = useQuery({ queryKey: ["licence-catalogue"], queryFn: () => api<CatalogueItem[]>("/licences/catalogue") });
  const { data: requests = [] } = useQuery({ queryKey: ["licence-requests"], queryFn: () => api<LicenceRequestT[]>("/licences/requests") });
  const { data: billing } = useQuery({ queryKey: ["licence-billing"], enabled: admin, queryFn: () => api<BillingT>("/licences/billing") });
  const { data: invoices = [] } = useQuery({ queryKey: ["tenant-invoices"], enabled: admin, queryFn: () => api<InvoiceT[]>("/licences/invoices") });
  const { data: profile } = useQuery({ queryKey: ["billing-profile"], enabled: admin, queryFn: () => api<Buyer>("/licences/billing-profile") });
  const [editProfile, setEditProfile] = useState<Buyer | null>(null);
  const [open, setOpen] = useState(false);
  const [module, setModule] = useState("");
  const [quantity, setQuantity] = useState(1);
  const [comment, setComment] = useState("");
  const item = catalogue.find((c) => c.module === module);
  const annual = useMemo(() => item ? item.unit_price_cents * (item.billing_mode === "per_user" ? quantity : 1) : 0, [item, quantity]);
  const refresh = () => ["licence-requests", "licence-billing", "licence-catalogue"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));

  const submit = () => act(() => api("/licences/requests", { method: "POST", body: { module, quantity, comment: comment || null } }),
                           { ok: admin ? "Demande transmise à la plateforme" : "Demande envoyée à votre administrateur" })
    .then(() => { setOpen(false); setModule(""); setQuantity(1); setComment(""); refresh(); });
  const decide = (r: LicenceRequestT, approve: boolean) => {
    const c = approve ? null : window.prompt("Motif du refus") ?? null;
    if (!approve && !c) return;
    act(() => api(`/licences/requests/${r.id}/admin-decision`, { method: "POST", body: { approve, comment: c } }), { ok: approve ? "Demande validée et transmise" : "Demande refusée" }).then(refresh);
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Licences" description="Demandez un module ou des utilisateurs supplémentaires : votre administrateur valide, puis la plateforme active la licence."
                  actions={<Button onClick={() => setOpen(true)} disabled={!catalogue.length}><Plus /> Demander une licence</Button>} />
      {!catalogue.length && <Card className="p-5 text-sm text-muted-foreground">Aucun module n'est encore proposé à la vente par la plateforme.</Card>}
      <Card>
        <CardHeader title="Demandes de l'organisation" description="Visibles par tous les membres." />
        {requests.length === 0 ? <EmptyState icon={BadgeEuro} title="Aucune demande" /> : (
          <ul className="divide-y">{requests.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
              <ModuleIcon code={r.module} />
              <div className="min-w-0 flex-1">
                <div className="font-medium">{r.module_label} {r.billing_mode === "per_user" && `× ${r.quantity}`}</div>
                <div className="text-xs text-muted-foreground">{r.requested_by_name} · {timeAgo(r.created_at)} · {euros(r.annual_amount_cents, r.currency)} / an
                  {r.comment && ` · « ${r.comment} »`}{(r.admin_comment || r.pilot_comment) && ` · ${r.pilot_comment ?? r.admin_comment}`}</div>
              </div>
              <Badge tone={REQ_STATUS[r.status]?.tone}>{REQ_STATUS[r.status]?.label ?? r.status}</Badge>
              {admin && r.status === "pending_admin" && <>
                <Button size="sm" variant="outline" onClick={() => decide(r, false)}><X /> Refuser</Button>
                <Button size="sm" onClick={() => decide(r, true)}><Check /> Valider</Button></>}
            </li>))}</ul>)}
      </Card>
      {admin && billing && <BillingTable billing={billing} />}
      {admin && (
        <Card>
          <CardHeader title="Factures" description={profile ? `Facturé à : ${profile.name}${profile.vat_number ? ` · TVA ${profile.vat_number}` : ""}` : undefined}
                      actions={<Button size="sm" variant="outline" onClick={() => profile && setEditProfile(profile)}>Coordonnées de facturation</Button>} />
          <InvoiceList invoices={invoices} pdfBase="/licences/invoices" />
        </Card>
      )}
      <Dialog open={!!editProfile} onOpenChange={(o) => !o && setEditProfile(null)} title="Coordonnées de facturation"
              description="Imprimées sur les prochaines factures (les factures déjà émises ne changent pas)."
              footer={<Button onClick={() => editProfile && act(() => api("/licences/billing-profile", { method: "PUT", body: editProfile }), { ok: "Coordonnées enregistrées", qc, keys: [["billing-profile"]] }).then(() => setEditProfile(null))}>Enregistrer</Button>}>
        {editProfile && <div className="space-y-3">
          <Field label="Raison sociale"><Input value={editProfile.name} onChange={(e) => setEditProfile({ ...editProfile, name: e.target.value })} /></Field>
          <Field label="Adresse"><Textarea rows={3} value={editProfile.address} onChange={(e) => setEditProfile({ ...editProfile, address: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="N° TVA intracommunautaire"><Input value={editProfile.vat_number} onChange={(e) => setEditProfile({ ...editProfile, vat_number: e.target.value })} /></Field>
            <Field label="E-mail de facturation"><Input value={editProfile.email} onChange={(e) => setEditProfile({ ...editProfile, email: e.target.value })} /></Field>
          </div>
        </div>}
      </Dialog>
      <Dialog open={open} onOpenChange={setOpen} title="Demander une licence"
              footer={<><Button variant="outline" onClick={() => setOpen(false)}>Annuler</Button><Button onClick={submit} disabled={!item}>Envoyer la demande</Button></>}>
        <div className="space-y-4">
          <Field label="Module">
            <Select value={module} onChange={(e) => setModule(e.target.value)}>
              <option value="">Choisir…</option>
              {catalogue.map((c) => <option key={c.module} value={c.module}>{c.label}{c.enabled && c.module !== "users" ? " (déjà actif)" : ""}</option>)}
            </Select>
          </Field>
          {item?.billing_mode === "per_user" && <Field label="Nombre d'utilisateurs"><Input type="number" min={1} value={quantity} onChange={(e) => setQuantity(Math.max(1, Number(e.target.value)))} /></Field>}
          {item && (
            <div className="rounded-lg border bg-muted/30 p-4 text-sm">
              <div className="flex justify-between"><span>Prix unitaire</span><span>{euros(item.unit_price_cents, item.currency)} / {item.billing_mode === "per_user" ? "utilisateur / an" : "organisation / an"}</span></div>
              <div className="mt-2 flex justify-between text-base font-semibold"><span>Coût annuel</span><span>{euros(annual, item.currency)}</span></div>
              {item.description && <p className="mt-2 text-xs text-muted-foreground">{item.description}</p>}
            </div>)}
          <Field label="Commentaire (optionnel)"><Textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
        </div>
      </Dialog>
    </div>
  );
}
