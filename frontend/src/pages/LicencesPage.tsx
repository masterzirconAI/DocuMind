import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeEuro, Check, CheckCircle2, Clock, Minus, Plus, ShoppingCart, Trash2, X } from "lucide-react";
import { api } from "@/api/client";
import { act, euros } from "@/lib/act";
import { useCan } from "@/stores/session";
import { cn, formatDate, timeAgo } from "@/utils/format";
import { confirm } from "@/components/ui/confirm";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, PageHeader, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { InvoiceList, type InvoiceT } from "@/features/billing/InvoiceList";
import { ModuleIcon } from "@/components/ui/moduleIcons";

export interface LicenceRequestT {
  id: string; cart_id: string | null; tenant: string | null; tenant_id: string; module: string; module_label: string; quantity: number; billing_mode: string;
  unit_price_cents: number; annual_amount_cents: number; currency: string; comment: string | null; status: string;
  requested_by_name: string | null; admin_decided_by_name: string | null; admin_comment: string | null; pilot_comment: string | null; created_at: string;
}
export interface BillingT {
  annual_total_cents: number; currency: string;
  entries: { id: string; tenant: string | null; module: string; description: string; quantity: number; unit_price_cents: number; amount_cents: number;
             currency: string; period_start: string; period_end: string; active: boolean }[];
}
type Buyer = { name: string; address: string; vat_number: string; email: string };
type CatalogueItem = {
  module: string; label: string; billing_mode: "per_user" | "per_tenant"; unit_price_cents: number; currency: string; enabled: boolean;
  pending: boolean; description: string | null; explanation: string; group: string; parent_label: string | null;
};
type CartLine = { module: string; quantity: number };
const CART_KEY = "dm.licences.cart";

/** Requests of one basket together (older single requests stay alone). */
export function groupByCart(rows: LicenceRequestT[]): { key: string; cart: boolean; rows: LicenceRequestT[] }[] {
  const out: { key: string; cart: boolean; rows: LicenceRequestT[] }[] = [];
  const index = new Map<string, number>();
  for (const r of rows) {
    const key = r.cart_id ?? r.id;
    if (index.has(key)) out[index.get(key)!].rows.push(r);
    else { index.set(key, out.length); out.push({ key, cart: !!r.cart_id, rows: [r] }); }
  }
  return out;
}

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
  const [comment, setComment] = useState("");
  const [cart, setCart] = useState<CartLine[]>(() => { try { return JSON.parse(localStorage.getItem(CART_KEY) || "[]"); } catch { return []; } });
  const [qty, setQty] = useState<Record<string, number>>({});
  useEffect(() => { try { localStorage.setItem(CART_KEY, JSON.stringify(cart)); } catch { /* private mode */ } }, [cart]);
  const byCode = useMemo(() => new Map(catalogue.map((c) => [c.module, c])), [catalogue]);
  const lines = cart.filter((l) => byCode.has(l.module)).map((l) => {
    const c = byCode.get(l.module)!;
    const q = c.billing_mode === "per_user" ? l.quantity : 1;
    return { ...l, item: c, quantity: q, amount: c.unit_price_cents * q };
  });
  const total = lines.reduce((s, l) => s + l.amount, 0);
  const currency = lines[0]?.item.currency ?? "EUR";
  const groups = useMemo(() => {
    const g = new Map<string, CatalogueItem[]>();
    catalogue.forEach((c) => g.set(c.group, [...(g.get(c.group) ?? []), c]));
    return [...g.entries()];
  }, [catalogue]);
  const refresh = () => ["licence-requests", "licence-billing", "licence-catalogue"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const setLine = (module: string, quantity: number) => setCart((c) => quantity <= 0 ? c.filter((l) => l.module !== module)
    : c.some((l) => l.module === module) ? c.map((l) => l.module === module ? { ...l, quantity } : l) : [...c, { module, quantity }]);
  const inCart = (m: string) => cart.find((l) => l.module === m);

  const submit = () => act(() => api("/licences/cart", { method: "POST", body: { items: lines.map((l) => ({ module: l.module, quantity: l.quantity })), comment: comment || null } }),
                           { ok: admin ? "Panier transmis à la plateforme : le Pilote va le traiter" : "Panier envoyé à votre administrateur" })
    .then((r) => { if (r) { setOpen(false); setCart([]); setComment(""); refresh(); } });
  const decideCart = async (key: string, cartRow: boolean, approve: boolean, first: LicenceRequestT) => {
    const c = approve ? null : window.prompt("Motif du refus") ?? null;
    if (!approve && !c) return;
    const url = cartRow ? `/licences/carts/${key}/admin-decision` : `/licences/requests/${first.id}/admin-decision`;
    act(() => api(url, { method: "POST", body: { approve, comment: c } }), { ok: approve ? "Validé et transmis à la plateforme" : "Refusé" }).then(refresh);
  };
  const cancelCart = async (key: string) => {
    if (await confirm("Retirer ce panier ? Les lignes qui ne sont pas encore traitées seront annulées.")) act(() => api(`/licences/carts/${key}/cancel`, { method: "POST" }), { ok: "Panier retiré" }).then(refresh);
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Licences" description={admin
        ? "Choisissez les modules et les utilisateurs supplémentaires dont votre organisation a besoin, vérifiez le montant, puis validez le panier : la plateforme active les licences."
        : "Choisissez des modules ou des utilisateurs supplémentaires : votre administrateur valide votre panier, puis la plateforme active les licences."}
                  actions={<Button onClick={() => setOpen(true)} disabled={!lines.length}><ShoppingCart /> Panier ({lines.length})</Button>} />
      {!catalogue.length && <Card className="p-5 text-sm text-muted-foreground">Aucune licence n'est encore proposée par la plateforme.</Card>}
      {groups.map(([group, items]) => (
        <section key={group} aria-label={group} className="space-y-3">
          <h2 className="text-sm font-semibold text-muted-foreground">{group}</h2>
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {items.map((c) => {
              const line = inCart(c.module);
              const perUser = c.billing_mode === "per_user";
              const q = qty[c.module] ?? line?.quantity ?? 1;
              return (
                <Card key={c.module} className={cn("flex flex-col p-4", line && "ring-2 ring-primary/40")}>
                  <div className="flex items-start gap-3">
                    <ModuleIcon code={c.module} />
                    <div className="min-w-0 flex-1">
                      <p className="font-medium leading-tight">{c.label}</p>
                      <p className="mt-0.5 text-sm tabular-nums">{euros(c.unit_price_cents, c.currency)} <span className="text-xs text-muted-foreground">{perUser ? "par utilisateur et par an" : "par an pour l'organisation"}</span></p>
                    </div>
                    {c.enabled ? <Badge tone="green"><CheckCircle2 className="size-3" /> Actif</Badge> : c.pending ? <Badge tone="amber"><Clock className="size-3" /> Demandé</Badge> : null}
                  </div>
                  <p className="mt-3 flex-1 text-sm text-muted-foreground">{c.explanation}</p>
                  {c.parent_label && <p className="mt-2 text-xs text-muted-foreground">Fait partie de : {c.parent_label}</p>}
                  {!c.enabled && (
                    <div className="mt-4 flex items-center gap-2">
                      {perUser && (
                        <div className="flex items-center rounded-lg border">
                          <Button size="sm" variant="ghost" aria-label="Moins" onClick={() => setQty({ ...qty, [c.module]: Math.max(1, q - 1) })}><Minus className="size-3.5" /></Button>
                          <input type="number" min={1} aria-label={`Nombre d'utilisateurs · ${c.label}`} className="w-14 bg-transparent text-center text-sm tabular-nums outline-none"
                                 value={q} onChange={(e) => setQty({ ...qty, [c.module]: Math.max(1, Number(e.target.value) || 1) })} />
                          <Button size="sm" variant="ghost" aria-label="Plus" onClick={() => setQty({ ...qty, [c.module]: q + 1 })}><Plus className="size-3.5" /></Button>
                        </div>)}
                      {line
                        ? <>{perUser && q !== line.quantity && <Button size="sm" variant="outline" onClick={() => setLine(c.module, q)}>Mettre à jour</Button>}
                            <Button size="sm" variant="ghost" className="ml-auto" onClick={() => setLine(c.module, 0)}><Trash2 /> Retirer</Button></>
                        : <Button size="sm" className="ml-auto" onClick={() => setLine(c.module, perUser ? q : 1)}><ShoppingCart /> Ajouter{perUser ? ` · ${euros(c.unit_price_cents * q, c.currency)}` : ""}</Button>}
                    </div>)}
                </Card>
              );
            })}
          </div>
        </section>
      ))}
      <Card>
        <CardHeader title="Demandes de l'organisation" description="Visibles par tous les membres. Une fois validées, la plateforme active les licences et les ajoute à la facturation." />
        {requests.length === 0 ? <EmptyState icon={BadgeEuro} title="Aucune demande" /> : (
          <ul className="divide-y">{groupByCart(requests).map((g) => {
            const first = g.rows[0];
            const sum = g.rows.reduce((s2, r) => s2 + r.annual_amount_cents, 0);
            const waitingAdmin = g.rows.some((r) => r.status === "pending_admin");
            const open2 = g.rows.some((r) => r.status === "pending_admin" || r.status === "pending_pilot");
            return (
              <li key={g.key} className="px-5 py-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{g.cart ? `Panier de ${g.rows.length} ligne(s)` : first.module_label}</span>
                  <span className="text-xs text-muted-foreground">{first.requested_by_name} · {timeAgo(first.created_at)} · {euros(sum, first.currency)} / an</span>
                  <span className="ml-auto flex flex-wrap gap-2">
                    {admin && waitingAdmin && <>
                      <Button size="sm" variant="outline" onClick={() => decideCart(g.key, g.cart, false, first)}><X /> Refuser</Button>
                      <Button size="sm" onClick={() => decideCart(g.key, g.cart, true, first)}><Check /> Valider</Button></>}
                    {g.cart && open2 && <Button size="sm" variant="ghost" onClick={() => cancelCart(g.key)}>Retirer</Button>}
                  </span>
                </div>
                <ul className="mt-2 space-y-1.5">{g.rows.map((r) => (
                  <li key={r.id} className="flex flex-wrap items-center gap-2">
                    <ModuleIcon code={r.module} size="sm" />
                    <span>{r.module_label}{r.billing_mode === "per_user" && ` × ${r.quantity}`}</span>
                    <span className="text-xs tabular-nums text-muted-foreground">{euros(r.annual_amount_cents, r.currency)} / an</span>
                    <Badge tone={REQ_STATUS[r.status]?.tone}>{REQ_STATUS[r.status]?.label ?? r.status}</Badge>
                    {(r.pilot_comment || (r.status === "rejected_admin" && r.admin_comment)) && <span className="text-xs text-muted-foreground">« {r.pilot_comment ?? r.admin_comment} »</span>}
                  </li>))}</ul>
                {first.comment && <p className="mt-1 text-xs text-muted-foreground">Commentaire : « {first.comment} »</p>}
              </li>);
          })}</ul>)}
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
      <Dialog open={open} onOpenChange={setOpen} title="Votre panier"
              description={admin ? "En validant, vous transmettez la demande à la plateforme, qui active les licences et les ajoute à votre facturation." : "En validant, votre administrateur reçoit le panier ; après son accord, la plateforme active les licences."}
              footer={<><Button variant="outline" onClick={() => setOpen(false)}>Continuer mes choix</Button><Button onClick={submit} disabled={!lines.length}><Check /> Valider le panier</Button></>}>
        <div className="space-y-4">
          <ul className="divide-y rounded-lg border">{lines.map((l) => (
            <li key={l.module} className="flex items-center gap-3 px-3 py-2 text-sm">
              <ModuleIcon code={l.module} size="sm" />
              <span className="min-w-0 flex-1 truncate">{l.item.label}</span>
              {l.item.billing_mode === "per_user"
                ? <Input type="number" min={1} className="w-20" aria-label={`Quantité · ${l.item.label}`} value={l.quantity} onChange={(e) => setLine(l.module, Math.max(1, Number(e.target.value) || 1))} />
                : <span className="text-xs text-muted-foreground">organisation</span>}
              <span className="w-24 text-right tabular-nums">{euros(l.amount, l.item.currency)}</span>
              <Button size="sm" variant="ghost" aria-label={`Retirer ${l.item.label}`} onClick={() => setLine(l.module, 0)}><Trash2 className="size-4" /></Button>
            </li>))}
            {!lines.length && <li className="px-3 py-4 text-sm text-muted-foreground">Le panier est vide.</li>}
          </ul>
          <div className="flex items-baseline justify-between rounded-lg bg-muted/40 px-4 py-3">
            <span className="text-sm">Total annuel (HT)</span><span className="text-lg font-semibold tabular-nums">{euros(total, currency)}</span>
          </div>
          <Field label="Commentaire pour la plateforme (optionnel)"><Textarea rows={2} value={comment} onChange={(e) => setComment(e.target.value)} /></Field>
        </div>
      </Dialog>
      {lines.length > 0 && !open && (
        <div className="sticky bottom-3 z-20 flex items-center gap-3 rounded-xl border bg-card/95 px-4 py-3 shadow-lg backdrop-blur">
          <ShoppingCart className="size-5 text-primary" />
          <span className="text-sm">{lines.length} licence(s) choisie(s)</span>
          <span className="ml-auto text-sm text-muted-foreground">Total annuel</span>
          <span className="text-lg font-semibold tabular-nums">{euros(total, currency)}</span>
          <Button onClick={() => setOpen(true)}>Voir et valider le panier</Button>
        </div>)}
    </div>
  );
}
