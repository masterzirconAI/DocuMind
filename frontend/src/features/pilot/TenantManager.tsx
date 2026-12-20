import { useState } from "react";
import { toast } from "sonner";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, KeyRound, LogOut, Pencil, Play, Plus, ShieldCheck, ShieldOff, Trash2, UserPlus } from "lucide-react";
import { UserProfileDialog } from "@/features/users/UserProfileDialog";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { formatBytes, formatDate, timeAgo } from "@/utils/format";
import { Badge, Button, Field, Input, Select, Switch } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

type Catalogue = { modules: Record<string, { label: string; group?: string; parent?: string }>; metrics: Record<string, string> };
type LicenceView = { plan: { code: string; name: string } | null; metrics: { metric: string; label: string; included: number; limit: number; extra: number; used: number | null }[];
                     grants: { id: string; metric: string; quantity: number; reason: string | null; expires_at: string | null; status: string; created_at: string }[] };
type PUser = { id: string; is_tenant_admin: boolean; email: string; full_name: string; department: string | null; job_title: string | null; locale: string; status: string; roles: string[]; last_login_at: string | null; must_change_password: boolean };
type Plan = { id: string; code: string; name: string };
type TConn = { id: string; name: string; kind_label: string; last_status: string | null; last_run_at: string | null; is_active: boolean };

const fmtMetric = (m: string, v: number | null) => (v == null ? "—" : m.includes("storage") ? formatBytes(v) : v.toLocaleString("fr-FR"));

export function TenantManager({ tenant, canAdmin, onClose }: { tenant: { id: string; name: string }; canAdmin: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [tab, setTab] = useState<"licences" | "modules" | "users" | "connectors">("licences");
  const { data: cat } = useQuery({ queryKey: ["pilot-modules"], queryFn: () => api<Catalogue>("/platform/modules") });
  const { data: plans = [] } = useQuery({ queryKey: ["pilot-plans"], queryFn: () => api<Plan[]>("/platform/plans") });
  const lic = useQuery({ queryKey: ["pilot-lic", tenant.id], queryFn: () => api<LicenceView>(`/platform/tenants/${tenant.id}/licenses`) });
  const mods = useQuery({ queryKey: ["pilot-mods", tenant.id], queryFn: () => api<Record<string, boolean>>(`/platform/tenants/${tenant.id}/modules`) });
  const users = useQuery({ queryKey: ["pilot-users", tenant.id], enabled: tab === "users", queryFn: () => api<PUser[]>(`/platform/tenants/${tenant.id}/users`) });
  const conns = useQuery({ queryKey: ["pilot-conns", tenant.id], enabled: tab === "connectors", queryFn: () => api<TConn[]>(`/platform/tenants/${tenant.id}/connectors`) });
  const [profileFor, setProfileFor] = useState<PUser | null>(null);
  const [newAdmin, setNewAdmin] = useState<{ email: string; full_name: string; job_title: string; mode: "invite" | "password"; temporary_password: string } | null>(null);
  const [adminLink, setAdminLink] = useState<string | null>(null);
  const createAdmin = async () => {
    if (!newAdmin) return;
    const r = await act(() => api<{ promoted: boolean; invitation_link?: string | null; invitation_status?: string }>(`/platform/tenants/${tenant.id}/admins`, { method: "POST", body: {
      email: newAdmin.email, full_name: newAdmin.full_name, job_title: newAdmin.job_title || null,
      temporary_password: newAdmin.mode === "password" ? newAdmin.temporary_password : null } }), { qc, keys: [["pilot-users", tenant.id]] });
    if (!r) return;
    toast.success(r.promoted ? "Membre existant promu administrateur" : r.invitation_status === "sent" ? "Administrateur créé, invitation envoyée par e-mail" : "Administrateur créé");
    setNewAdmin(null);
    if (r.invitation_link) setAdminLink(r.invitation_link);
  };
  const [grant, setGrant] = useState({ metric: "users", quantity: 5, reason: "", expires_at: "" });
  const keys = [["pilot-lic", tenant.id], ["pilot-mods", tenant.id], ["pilot-users", tenant.id], ["pilot-conns", tenant.id], ["platform-tenant"]];

  const setPlan = (plan_code: string) => window.confirm("Changer de pack réinitialise les modules sur ceux du pack. Continuer ?") &&
    act(() => api(`/platform/tenants/${tenant.id}/plan`, { method: "PUT", body: { plan_code, reset_modules: true } }), { ok: "Pack mis à jour", qc, keys });
  const addGrant = () => act(() => api(`/platform/tenants/${tenant.id}/licenses`, { method: "POST", body: {
    metric: grant.metric, quantity: grant.quantity, reason: grant.reason || null, expires_at: grant.expires_at ? `${grant.expires_at}T23:59:59Z` : null } }),
    { ok: "Licences ajoutées", qc, keys });
  const toggleModule = (m: string, on: boolean) => act(() => api(`/platform/tenants/${tenant.id}/modules`, { method: "PUT", body: { modules: { [m]: on } } }), { qc, keys });
  const reset = (u: PUser) => act(() => api<{ temporary_password: string | null }>(`/platform/tenants/${tenant.id}/users/${u.id}/reset-password`, { method: "POST", body: {} }), { qc, keys })
    .then((r) => r?.temporary_password && window.prompt(`Mot de passe temporaire de ${u.full_name} (à transmettre par un canal sûr, changement imposé à la connexion) :`, r.temporary_password));

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Gérer « ${tenant.name} »`} size="xl">
      <div className="mb-4 flex gap-1 border-b">
        {([["licences", "Pack & licences"], ["modules", "Modules & composants"], ["users", "Utilisateurs"], ["connectors", "Connecteurs"]] as const).map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === k ? "border-primary font-medium" : "border-transparent text-muted-foreground"}`}>{l}</button>))}
      </div>
      {tab === "licences" && lic.data && (
        <div className="space-y-5">
          <div className="flex items-end gap-3">
            <Field label="Pack de licences"><Select value={lic.data.plan?.code ?? ""} disabled={!canAdmin} onChange={(e) => setPlan(e.target.value)}>
              {plans.map((p) => <option key={p.id} value={p.code}>{p.name}</option>)}</Select></Field>
          </div>
          <table className="w-full text-sm">
            <thead className="border-b text-xs text-muted-foreground"><tr><th className="py-2 text-left font-medium">Licence</th><th className="text-right font-medium">Incluses</th><th className="text-right font-medium">Supplémentaires</th><th className="text-right font-medium">Limite</th><th className="text-right font-medium">Utilisé</th></tr></thead>
            <tbody className="divide-y">{lic.data.metrics.map((m) => (
              <tr key={m.metric}><td className="py-2">{m.label}</td><td className="text-right tabular-nums">{fmtMetric(m.metric, m.included)}</td>
                <td className="text-right tabular-nums">{m.extra ? `+${fmtMetric(m.metric, m.extra)}` : "—"}</td><td className="text-right font-medium tabular-nums">{fmtMetric(m.metric, m.limit)}</td>
                <td className="text-right tabular-nums">{fmtMetric(m.metric, m.used)}</td></tr>))}</tbody>
          </table>
          {canAdmin && (
            <div className="rounded-lg border p-3">
              <div className="mb-2 text-sm font-semibold">Affecter des licences supplémentaires</div>
              <div className="grid gap-2 sm:grid-cols-[1fr_100px_1fr_150px_auto]">
                <Select value={grant.metric} onChange={(e) => setGrant({ ...grant, metric: e.target.value })}>{Object.entries(cat?.metrics ?? {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
                <Input type="number" min={1} value={grant.quantity} onChange={(e) => setGrant({ ...grant, quantity: Number(e.target.value) })} />
                <Input placeholder="Motif (commande, geste commercial…)" value={grant.reason} onChange={(e) => setGrant({ ...grant, reason: e.target.value })} />
                <Input type="date" value={grant.expires_at} onChange={(e) => setGrant({ ...grant, expires_at: e.target.value })} aria-label="Expiration" />
                <Button onClick={addGrant}><Plus /> Ajouter</Button>
              </div>
            </div>)}
          {lic.data.grants.length > 0 && (
            <ul className="divide-y rounded-lg border text-sm">{lic.data.grants.map((g) => (
              <li key={g.id} className="flex items-center gap-3 px-3 py-2">
                <span className="flex-1">+{g.quantity} {cat?.metrics[g.metric] ?? g.metric}{g.reason ? ` · ${g.reason}` : ""}<span className="text-xs text-muted-foreground"> · {formatDate(g.created_at)}{g.expires_at ? ` → ${formatDate(g.expires_at)}` : ""}</span></span>
                <Badge tone={g.status === "active" ? "green" : "neutral"}>{g.status}</Badge>
                {canAdmin && g.status === "active" && <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/licenses/${g.id}/revoke`, { method: "POST" }), { ok: "Licence retirée", qc, keys })}>Retirer</Button>}
              </li>))}</ul>)}
        </div>)}
      {tab === "modules" && mods.data && cat && (
        <div className="grid gap-2 sm:grid-cols-2">
          {Object.entries(cat.modules).map(([code, m]) => (
            <label key={code} className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-sm">
              <span><span className="font-medium">{m.label}</span>{m.group && <span className="ml-1.5 text-xs text-muted-foreground">{m.group}</span>}
                {m.parent && <span className="block text-[11px] text-muted-foreground">nécessite {cat.modules[m.parent]?.label}</span>}</span>
              <Switch checked={!!mods.data[code]} disabled={!canAdmin} onChange={(v) => toggleModule(code, v)} label={m.label} />
            </label>))}
        </div>)}
      {tab === "users" && canAdmin && (
        <div className="mb-3 space-y-3">
          {!newAdmin ? (
            <Button size="sm" onClick={() => setNewAdmin({ email: "", full_name: "", job_title: "", mode: "invite", temporary_password: "" })}><UserPlus /> Nouvel administrateur</Button>
          ) : (
            <div className="space-y-3 rounded-lg border bg-muted/30 p-3" data-testid="new-admin-form">
              <div className="text-sm font-medium">Nouvel administrateur de {tenant.name}</div>
              <div className="grid gap-2 sm:grid-cols-3">
                <Input placeholder="Nom complet" value={newAdmin.full_name} onChange={(e) => setNewAdmin({ ...newAdmin, full_name: e.target.value })} />
                <Input type="email" placeholder="E-mail de connexion" value={newAdmin.email} onChange={(e) => setNewAdmin({ ...newAdmin, email: e.target.value })} />
                <Input placeholder="Fonction (facultatif)" value={newAdmin.job_title} onChange={(e) => setNewAdmin({ ...newAdmin, job_title: e.target.value })} />
              </div>
              <div className="flex flex-wrap items-center gap-4 text-sm">
                <label className="flex items-center gap-2"><input type="radio" checked={newAdmin.mode === "invite"} onChange={() => setNewAdmin({ ...newAdmin, mode: "invite" })} /> Envoyer une invitation (la personne choisit son mot de passe)</label>
                <label className="flex items-center gap-2"><input type="radio" checked={newAdmin.mode === "password"} onChange={() => setNewAdmin({ ...newAdmin, mode: "password" })} /> Mot de passe temporaire</label>
                {newAdmin.mode === "password" && <Input type="password" className="max-w-56" autoComplete="new-password" placeholder="Mot de passe temporaire" value={newAdmin.temporary_password} onChange={(e) => setNewAdmin({ ...newAdmin, temporary_password: e.target.value })} />}
              </div>
              <p className="text-xs text-muted-foreground">Si l'adresse appartient déjà à un membre de l'organisation, il est simplement promu administrateur. Un mot de passe temporaire devra être changé à la première connexion.</p>
              <div className="flex gap-2">
                <Button size="sm" disabled={!newAdmin.full_name.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(newAdmin.email) || (newAdmin.mode === "password" && !newAdmin.temporary_password)} onClick={createAdmin}><ShieldCheck /> Créer l'administrateur</Button>
                <Button size="sm" variant="outline" onClick={() => setNewAdmin(null)}>Annuler</Button>
              </div>
            </div>)}
          {adminLink && (
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              L'envoi d'e-mails n'est pas configuré : transmettez ce lien d'invitation à la personne (usage unique).
              <div className="mt-2 flex gap-2"><Input readOnly value={adminLink} onFocus={(e) => e.target.select()} />
                <Button size="sm" variant="outline" onClick={() => { void navigator.clipboard?.writeText(adminLink); toast.success("Lien copié"); }}>Copier</Button>
                <Button size="sm" variant="ghost" onClick={() => setAdminLink(null)}>Fermer</Button></div>
            </div>)}
        </div>)}
      {tab === "users" && (
        <ul className="divide-y rounded-lg border text-sm">{(users.data ?? []).map((u) => (
          <li key={u.id} className="space-y-1.5 px-3 py-2.5">
            <div className="flex flex-wrap items-start gap-2">
            <div className="min-w-0 flex-1"><div className="font-medium">{u.full_name} <span className="font-normal text-muted-foreground">{u.email}</span></div>
              <div className="text-xs text-muted-foreground">{u.roles.join(", ") || "Aucun rôle"} · {u.last_login_at ? `connecté ${timeAgo(u.last_login_at)}` : "jamais connecté"}{u.must_change_password ? " · changement de mot de passe imposé" : ""}</div></div>
            {u.is_tenant_admin && <Badge tone="blue">Administrateur</Badge>}
            <Badge tone={u.status === "active" ? "green" : u.status === "disabled" ? "red" : "neutral"}>{u.status}</Badge>
            </div>
            {canAdmin && <div className="-ml-2 flex flex-wrap gap-0.5">
              {u.is_tenant_admin
                ? <Button size="sm" variant="ghost" onClick={() => window.confirm(`Retirer le rôle administrateur à ${u.full_name} ?`) && act(() => api(`/platform/tenants/${tenant.id}/admins/${u.id}`, { method: "DELETE" }), { ok: "Rôle administrateur retiré", qc, keys: [["pilot-users", tenant.id]] })}><ShieldOff /> Retirer admin</Button>
                : <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/admins`, { method: "POST", body: { email: u.email, full_name: u.full_name } }), { ok: "Promu administrateur", qc, keys: [["pilot-users", tenant.id]] })}><ShieldCheck /> Rendre admin</Button>}
              {u.status === "disabled"
                ? <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/users/${u.id}/access`, { method: "PUT", body: { status: "active" } }), { ok: "Accès réactivé", qc, keys })}><Play /> Réactiver</Button>
                : <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/users/${u.id}/access`, { method: "PUT", body: { status: "disabled" } }), { ok: "Accès bloqué", qc, keys })}><Ban /> Bloquer</Button>}
              <Button size="sm" variant="ghost" onClick={() => setProfileFor(u)}><Pencil /> Modifier</Button>
              <Button size="sm" variant="ghost" onClick={() => reset(u)}><KeyRound /> Réinitialiser</Button>
              <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/users/${u.id}/revoke-sessions`, { method: "POST" }), { ok: "Sessions fermées" })}><LogOut /> Déconnecter</Button></div>}
          </li>))}{users.data?.length === 0 && <li className="p-4 text-muted-foreground">Aucun utilisateur.</li>}</ul>)}
      <UserProfileDialog open={!!profileFor} onClose={() => setProfileFor(null)} canEditEmail
                         initial={profileFor && { email: profileFor.email, full_name: profileFor.full_name, department: profileFor.department, job_title: profileFor.job_title, locale: profileFor.locale }}
                         emailHint="Adresse de connexion, valable pour toutes les organisations de la personne."
                         onSave={(changes) => api(`/platform/tenants/${tenant.id}/users/${profileFor!.id}`, { method: "PATCH", body: changes }).then(() => qc.invalidateQueries({ queryKey: ["pilot-users", tenant.id] }))} />
      {tab === "connectors" && (
        <ul className="divide-y rounded-lg border text-sm">{(conns.data ?? []).map((c) => (
          <li key={c.id} className="flex items-center gap-2 px-3 py-2">
            <span className="flex-1">{c.name} <span className="text-muted-foreground">· {c.kind_label}{c.last_run_at ? ` · ${timeAgo(c.last_run_at)}` : ""}</span></span>
            <Badge tone={c.last_status === "error" ? "red" : "green"}>{c.last_status ?? "—"}</Badge>
            {canAdmin && <>
              <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/connectors/${c.id}/run`, { method: "POST" }), { ok: "Exécuté", qc, keys })}><Play /></Button>
              <Button size="sm" variant="ghost" onClick={() => window.confirm("Supprimer ?") && act(() => api(`/platform/tenants/${tenant.id}/connectors/${c.id}`, { method: "DELETE" }), { qc, keys })}><Trash2 /></Button></>}
          </li>))}
          {conns.data?.length === 0 && <li className="p-4 text-muted-foreground">Aucun connecteur. Configurez-en depuis « Licences & facturation › Connecteurs ».</li>}</ul>)}
    </Dialog>
  );
}
