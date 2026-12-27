import { useState } from "react";
import { toast } from "sonner";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Blocks, Mail, Bot, Cable, Coins, Globe2, HardDrive, Hourglass, KeyRound, Layers, LogOut, Package, Pencil, Play, Plus, ShieldCheck, ShieldOff, Smartphone, Trash2, UserPlus, Users } from "lucide-react";
import { trialLeft } from "@/features/demo/trial";
import { UserProfileDialog } from "@/features/users/UserProfileDialog";
import { SectorsPanel } from "@/features/pilot/SectorsPanel";
import { DomainsPanel } from "@/features/domains/DomainsPanel";
import { TenantSsoPanel } from "@/features/sso/TenantSsoPanel";
import { EmailBrandingPanel } from "@/features/branding/EmailBrandingPanel";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { formatBytes, formatDate, timeAgo } from "@/utils/format";
import { Badge, Button, Input, Select, Switch, Tabs } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { ModuleIcon } from "@/components/ui/moduleIcons";
import { confirm } from "@/components/ui/confirm";

type Catalogue = { modules: Record<string, { label: string; group?: string; parent?: string }>; metrics: Record<string, string> };
type LicenceView = { plan: { code: string; name: string } | null; metrics: { metric: string; label: string; included: number; limit: number; extra: number; used: number | null }[];
                     grants: { id: string; metric: string; quantity: number; reason: string | null; expires_at: string | null; status: string; created_at: string }[] };
type PUser = { id: string; is_tenant_admin: boolean; email: string; full_name: string; department: string | null; job_title: string | null; locale: string; status: string; roles: string[]; last_login_at: string | null; must_change_password: boolean };
type Plan = { id: string; code: string; name: string };
type TConn = { id: string; name: string; kind_label: string; last_status: string | null; last_run_at: string | null; is_active: boolean };

const fmtMetric = (m: string, v: number | null) => (v == null ? "—" : m.includes("storage") ? formatBytes(v) : v.toLocaleString("fr-FR"));

export function TenantManager({ tenant, canAdmin, onClose }: { tenant: { id: string; name: string; trial_ends_at?: string | null }; canAdmin: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [trialEnd, setTrialEnd] = useState<string | null>(tenant.trial_ends_at ?? null);
  const [convertTo, setConvertTo] = useState("business");
  const [tab, setTab] = useState<"licences" | "modules" | "sectors" | "users" | "domains" | "sso" | "emails" | "connectors">("licences");
  const { data: cat } = useQuery({ queryKey: ["pilot-modules"], queryFn: () => api<Catalogue>("/platform/modules") });
  const { data: plans = [] } = useQuery({ queryKey: ["pilot-plans"], queryFn: () => api<Plan[]>("/platform/plans") });
  const lic = useQuery({ queryKey: ["pilot-lic", tenant.id], queryFn: () => api<LicenceView>(`/platform/tenants/${tenant.id}/licenses`) });
  const mods = useQuery({ queryKey: ["pilot-mods", tenant.id], queryFn: () => api<Record<string, boolean>>(`/platform/tenants/${tenant.id}/modules`) });
  const users = useQuery({ queryKey: ["pilot-users", tenant.id], enabled: tab === "users", queryFn: () => api<PUser[]>(`/platform/tenants/${tenant.id}/users`) });
  const conns = useQuery({ queryKey: ["pilot-conns", tenant.id], enabled: tab === "connectors", queryFn: () => api<TConn[]>(`/platform/tenants/${tenant.id}/connectors`) });
  const [profileFor, setProfileFor] = useState<PUser | null>(null);
  type Row = { full_name: string; email: string; role_code: string; job_title: string };
  const emptyRow = (role = "standard_user"): Row => ({ full_name: "", email: "", role_code: role, job_title: "" });
  const [rows, setRows] = useState<Row[] | null>(null);
  const [mode, setMode] = useState<"invite" | "password">("invite");
  const [tempPwd, setTempPwd] = useState("");
  const [paste, setPaste] = useState("");
  const [bulkResult, setBulkResult] = useState<{ email: string; status: string; error?: string; code?: string; invitation_link?: string | null }[] | null>(null);
  const ROW_ERRORS: Record<string, string> = { already_member: "Déjà membre de l'organisation", domain_claimed: "Adresse d'un domaine géré par une autre organisation", quota_exceeded: "Quota d'utilisateurs atteint : ajoutez des licences",
                                               unknown_role: "Rôle inconnu dans cette organisation" };
  const roles = useQuery({ queryKey: ["pilot-roles", tenant.id], enabled: tab === "users" && !!rows,
                           queryFn: () => api<{ code: string; name: string }[]>(`/platform/tenants/${tenant.id}/roles`) });
  const validEmail = (e: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(e.trim());
  const filled = (rows ?? []).filter((r) => r.full_name.trim() || r.email.trim());
  const canSubmit = filled.length > 0 && filled.every((r) => r.full_name.trim() && validEmail(r.email)) && (mode === "invite" || !!tempPwd);
  const importPaste = () => {
    // One person per line: "Nom ; e-mail ; rôle (facultatif) ; fonction (facultatif)" — also accepts tabs or commas.
    const codes = new Map((roles.data ?? []).flatMap((r) => [[r.code.toLowerCase(), r.code], [r.name.toLowerCase(), r.code]] as [string, string][]));
    const parsed = paste.split(/\r?\n/).map((l) => l.split(/[;\t,]/).map((x) => x.trim())).filter((c) => c.length >= 2 && c.some(Boolean))
      .map(([a, b, role, job]) => { const [full_name, email] = validEmail(a) ? [b, a] : [a, b];
        return { full_name, email, role_code: codes.get((role ?? "").toLowerCase()) ?? "standard_user", job_title: job ?? "" }; });
    setRows([...(rows ?? []).filter((r) => r.full_name || r.email), ...parsed]);
    setPaste("");
  };
  const submitUsers = async () => {
    const r = await act(() => api<{ created: number; errors: number; results: { email: string; status: string; error?: string; code?: string; invitation_link?: string | null }[] }>(
      `/platform/tenants/${tenant.id}/users/bulk`, { method: "POST", body: {
        users: filled.map((x) => ({ full_name: x.full_name.trim(), email: x.email.trim(), role_code: x.role_code, job_title: x.job_title.trim() || null })),
        temporary_password: mode === "password" ? tempPwd : null } }), { qc, keys: [["pilot-users", tenant.id]] });
    if (!r) return;
    toast[r.errors ? "warning" : "success"](`${r.created} utilisateur(s) créé(s)${r.errors ? `, ${r.errors} en erreur` : ""}`);
    setBulkResult(r.results);
    const failed = new Set(r.results.filter((x) => x.status === "error").map((x) => x.email.toLowerCase()));
    const rest = filled.filter((x) => failed.has(x.email.trim().toLowerCase()));
    setRows(rest.length ? rest : null);
  };

  const [grant, setGrant] = useState({ metric: "users", quantity: 5, reason: "", expires_at: "" });
  const keys = [["pilot-lic", tenant.id], ["pilot-mods", tenant.id], ["pilot-users", tenant.id], ["pilot-conns", tenant.id], ["platform-tenant"]];

  const setPlan = async (plan_code: string) => (await confirm("Changer de pack réinitialise les modules sur ceux du pack. Continuer ?")) &&
    act(() => api(`/platform/tenants/${tenant.id}/plan`, { method: "PUT", body: { plan_code, reset_modules: true } }), { ok: "Pack mis à jour", qc, keys });
  const addGrant = () => act(() => api(`/platform/tenants/${tenant.id}/licenses`, { method: "POST", body: {
    metric: grant.metric, quantity: grant.quantity, reason: grant.reason || null, expires_at: grant.expires_at ? `${grant.expires_at}T23:59:59Z` : null } }),
    { ok: "Licences ajoutées", qc, keys });
  const toggleModule = (m: string, on: boolean) => act(() => api(`/platform/tenants/${tenant.id}/modules`, { method: "PUT", body: { modules: { [m]: on } } }), { qc, keys });
  const reset = (u: PUser) => act(() => api<{ temporary_password: string | null }>(`/platform/tenants/${tenant.id}/users/${u.id}/reset-password`, { method: "POST", body: {} }), { qc, keys })
    .then((r) => r?.temporary_password && window.prompt(`Mot de passe temporaire de ${u.full_name} (à transmettre par un canal sûr, changement imposé à la connexion) :`, r.temporary_password));

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Gérer « ${tenant.name} »`} size="xl">
      <Tabs value={tab} onChange={setTab} items={[
        { value: "licences", label: "Pack & licences", icon: Package }, { value: "modules", label: "Modules", icon: Blocks },
        { value: "sectors", label: "Secteurs & socles", icon: Layers }, { value: "users", label: "Utilisateurs", icon: Users },
        { value: "domains", label: "Domaines", icon: Globe2 }, { value: "sso", label: "SSO", icon: KeyRound }, { value: "emails", label: "E-mails", icon: Mail },
        { value: "connectors", label: "Connecteurs", icon: Cable },
      ]} />
      {tab === "domains" && <DomainsPanel mode="pilot" tenantId={tenant.id} canManage={canAdmin} />}
      {tab === "sso" && <TenantSsoPanel mode="pilot" tenantId={tenant.id} canManage={canAdmin} />}
      {tab === "emails" && <EmailBrandingPanel mode="pilot" tenantId={tenant.id} canManage={canAdmin} />}
      {tab === "licences" && lic.data && (
        <div className="space-y-5">
          {trialEnd && (
            <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-indigo-200 bg-indigo-50 p-4 text-sm text-indigo-950 dark:border-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-100" data-testid="pilot-trial">
              <Hourglass className="size-4 text-indigo-600" />
              <div className="min-w-0 flex-1">
                <div className="font-medium">{trialLeft(trialEnd).urgency === "over" ? "Démo gratuite expirée — connexion bloquée" : `Démo gratuite · il reste ${trialLeft(trialEnd).label}`}</div>
                <div className="text-xs text-indigo-950/70">Fin : {new Date(trialEnd).toLocaleString("fr-FR")}</div>
              </div>
              {canAdmin && (
                <div className="flex flex-wrap items-center gap-2">
                  <Button size="sm" variant="outline" onClick={() => act(() => api<{ trial_ends_at: string | null }>(`/platform/tenants/${tenant.id}/trial`, { method: "POST", body: { extend_days: 3 } }), { qc, keys, ok: "Démo prolongée de 3 jours" })
                    .then((r) => r && setTrialEnd(r.trial_ends_at))}>Prolonger de 3 jours</Button>
                  <Select value={convertTo} onChange={(e) => setConvertTo(e.target.value)} aria-label="Pack de conversion" className="h-8 w-36">
                    {plans.filter((p) => p.code !== "demo").map((p) => <option key={p.id} value={p.code}>{p.name}</option>)}
                  </Select>
                  <Button size="sm" onClick={async () => (await confirm(`Convertir « ${tenant.name} » en client sur ce pack ? La date de fin de démo sera supprimée.`)) &&
                    act(() => api<{ trial_ends_at: string | null }>(`/platform/tenants/${tenant.id}/trial`, { method: "POST", body: { convert_plan: convertTo } }), { qc, keys, ok: "Démo convertie en client" })
                      .then((r) => r && setTrialEnd(r.trial_ends_at))}>Convertir en client</Button>
                </div>
              )}
            </div>
          )}
          <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-border/80 bg-gradient-to-br from-accent/70 to-card p-4">
            <span className="flex size-11 items-center justify-center rounded-xl gradient-brand text-white shadow-glow"><Package className="size-5" /></span>
            <div className="min-w-0 flex-1">
              <div className="text-xs font-medium text-muted-foreground">Pack de licences</div>
              <div className="text-lg font-semibold tracking-tight">{lic.data.plan?.name ?? "Aucun"}</div>
            </div>
            <div className="w-48"><Select value={lic.data.plan?.code ?? ""} disabled={!canAdmin} onChange={(e) => setPlan(e.target.value)} aria-label="Changer de pack">
              {plans.map((p) => <option key={p.id} value={p.code}>{p.name}</option>)}</Select></div>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            {lic.data.metrics.map((m) => {
              const Icon = m.metric.includes("storage") ? HardDrive : m.metric.includes("ai") ? Bot : m.metric === "users" ? Users : Coins;
              const pct = m.used != null && m.limit ? Math.min(1, m.used / m.limit) : null;
              return (
                <div key={m.metric} className="rounded-2xl border border-border/80 bg-card p-4 shadow-sm">
                  <div className="flex items-center justify-between text-[13px] font-medium text-muted-foreground">{m.label.replace(" (octets)", "")}
                    <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary"><Icon className="size-4" /></span></div>
                  <div className="mt-2 flex items-baseline gap-1.5"><span className="text-2xl font-semibold tabular-nums">{fmtMetric(m.metric, m.used)}</span>
                    <span className="text-sm text-muted-foreground">/ {fmtMetric(m.metric, m.limit)}</span></div>
                  <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted">{pct !== null && <div className={`h-full rounded-full ${pct > 0.9 ? "bg-destructive" : "gradient-brand"}`} style={{ width: `${Math.max(pct * 100, 2)}%` }} />}</div>
                  <div className="mt-2 text-xs text-muted-foreground">{fmtMetric(m.metric, m.included)} inclus{m.extra ? ` · +${fmtMetric(m.metric, m.extra)} supplémentaires` : ""}{m.used == null ? " · consommation non suivie" : ""}</div>
                </div>
              );
            })}
          </div>
          {canAdmin && (
            <div className="rounded-2xl border border-dashed border-primary/30 bg-primary/[0.03] p-4">
              <div className="mb-3 flex items-center gap-2 text-sm font-semibold"><Plus className="size-4 text-primary" /> Affecter des licences supplémentaires</div>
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
            <label key={code} className="flex items-center gap-3 rounded-xl border bg-card px-3 py-2.5 text-sm transition hover:border-primary/30">
              <ModuleIcon code={code} />
              <span className="min-w-0 flex-1"><span className="font-medium">{m.label}</span>{m.group && <span className="ml-1.5 text-xs text-muted-foreground">{m.group}</span>}
                {m.parent && <span className="block text-[11px] text-muted-foreground">nécessite {cat.modules[m.parent]?.label}</span>}</span>
              <Switch checked={!!mods.data[code]} disabled={!canAdmin} onChange={(v) => toggleModule(code, v)} label={m.label} />
            </label>))}
        </div>)}
      {tab === "users" && canAdmin && (
        <div className="mb-3 space-y-3">
          {!rows ? (
            <div className="flex flex-wrap gap-2">
              <Button size="sm" onClick={() => { setRows([emptyRow(), emptyRow()]); setBulkResult(null); }}><UserPlus /> Ajouter des utilisateurs</Button>
              <Button size="sm" variant="outline" onClick={() => { setRows([emptyRow("tenant_admin")]); setBulkResult(null); }}><ShieldCheck /> Nouvel administrateur</Button>
            </div>
          ) : (
            <div className="space-y-3 rounded-lg border bg-muted/30 p-3" data-testid="bulk-users-form">
              <div className="text-sm font-medium">Nouveaux utilisateurs de {tenant.name}</div>
              <div className="space-y-2">
                {rows.map((r, i) => (
                  <div key={i} className="grid gap-2 sm:grid-cols-[1fr_1.2fr_170px_1fr_auto]">
                    <Input aria-label="Nom complet" placeholder="Nom complet" value={r.full_name} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, full_name: e.target.value } : x))} />
                    <Input aria-label="E-mail" type="email" placeholder="E-mail de connexion" value={r.email} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, email: e.target.value } : x))} />
                    <Select aria-label="Rôle" value={r.role_code} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, role_code: e.target.value } : x))}>
                      {(roles.data ?? [{ code: "tenant_admin", name: "Tenant Admin" }, { code: "standard_user", name: "Standard User" }]).map((ro) => <option key={ro.code} value={ro.code}>{ro.code === "tenant_admin" ? "Administrateur" : ro.name}</option>)}
                    </Select>
                    <Input aria-label="Fonction" placeholder="Fonction (facultatif)" value={r.job_title} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, job_title: e.target.value } : x))} />
                    <Button size="sm" variant="ghost" aria-label="Retirer la ligne" onClick={() => setRows(rows.length > 1 ? rows.filter((_, j) => j !== i) : [emptyRow()])}><Trash2 /></Button>
                  </div>))}
                <Button size="sm" variant="ghost" onClick={() => setRows([...rows, emptyRow()])}><Plus /> Ajouter une ligne</Button>
              </div>
              <details className="text-sm">
                <summary className="cursor-pointer text-muted-foreground">Coller une liste (une personne par ligne : nom ; e-mail ; rôle ; fonction)</summary>
                <div className="mt-2 space-y-2">
                  <textarea className="min-h-24 w-full rounded-md border bg-background p-2 font-mono text-xs" value={paste} onChange={(e) => setPaste(e.target.value)}
                            placeholder={"Marie Durand ; marie@exemple.fr ; standard_user ; Comptable\nPaul Martin ; paul@exemple.fr ; tenant_admin"} />
                  <Button size="sm" variant="outline" disabled={!paste.trim()} onClick={importPaste}>Importer dans le tableau</Button>
                </div>
              </details>
              <div className="flex flex-wrap items-center gap-4 text-sm">
                <label className="flex items-center gap-2"><input type="radio" checked={mode === "invite"} onChange={() => setMode("invite")} /> Envoyer une invitation (chacun choisit son mot de passe)</label>
                <label className="flex items-center gap-2"><input type="radio" checked={mode === "password"} onChange={() => setMode("password")} /> Mot de passe temporaire commun</label>
                {mode === "password" && <Input type="password" className="max-w-56" autoComplete="new-password" placeholder="Mot de passe temporaire" value={tempPwd} onChange={(e) => setTempPwd(e.target.value)} />}
              </div>
              <p className="text-xs text-muted-foreground">Chaque ligne est traitée séparément : un doublon ou un quota atteint est signalé sans bloquer les autres. Un mot de passe temporaire devra être changé à la première connexion. Les licences de l'organisation s'appliquent.</p>
              <div className="flex gap-2">
                <Button size="sm" disabled={!canSubmit} onClick={submitUsers}><UserPlus /> Créer {filled.length || ""} utilisateur{filled.length > 1 ? "s" : ""}</Button>
                <Button size="sm" variant="outline" onClick={() => setRows(null)}>Annuler</Button>
              </div>
            </div>)}
          {bulkResult && (
            <div className="space-y-1 rounded-lg border p-3 text-sm" data-testid="bulk-result">
              <div className="flex items-center justify-between"><span className="font-medium">Résultat</span><Button size="sm" variant="ghost" onClick={() => setBulkResult(null)}>Fermer</Button></div>
              {bulkResult.map((x) => (
                <div key={x.email} className="flex flex-wrap items-center gap-2 py-0.5">
                  <Badge tone={x.status === "error" ? "red" : "green"}>{x.status === "error" ? "erreur" : x.status === "added" ? "ajouté" : "créé"}</Badge>
                  <span>{x.email}</span>
                  {x.error && <span className="text-destructive">{(x.code && ROW_ERRORS[x.code]) || x.error}</span>}
                  {x.invitation_link && <><Input readOnly className="h-7 min-w-48 flex-1 text-xs" value={x.invitation_link} onFocus={(e) => e.target.select()} />
                    <Button size="sm" variant="outline" onClick={() => { void navigator.clipboard?.writeText(x.invitation_link!); toast.success("Lien copié"); }}>Copier le lien</Button></>}
                </div>))}
              {bulkResult.some((x) => x.invitation_link) && <p className="text-xs text-muted-foreground">L'envoi d'e-mails n'est pas configuré : transmettez ces liens d'invitation (usage unique).</p>}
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
                ? <Button size="sm" variant="ghost" onClick={async () => (await confirm(`Retirer le rôle administrateur à ${u.full_name} ?`)) && act(() => api(`/platform/tenants/${tenant.id}/admins/${u.id}`, { method: "DELETE" }), { ok: "Rôle administrateur retiré", qc, keys: [["pilot-users", tenant.id]] })}><ShieldOff /> Retirer admin</Button>
                : <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/admins`, { method: "POST", body: { email: u.email, full_name: u.full_name } }), { ok: "Promu administrateur", qc, keys: [["pilot-users", tenant.id]] })}><ShieldCheck /> Rendre admin</Button>}
              {u.status === "disabled"
                ? <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/users/${u.id}/access`, { method: "PUT", body: { status: "active" } }), { ok: "Accès réactivé", qc, keys })}><Play /> Réactiver</Button>
                : <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/users/${u.id}/access`, { method: "PUT", body: { status: "disabled" } }), { ok: "Accès bloqué", qc, keys })}><Ban /> Bloquer</Button>}
              <Button size="sm" variant="ghost" onClick={() => setProfileFor(u)}><Pencil /> Modifier</Button>
              <Button size="sm" variant="ghost" onClick={() => reset(u)}><KeyRound /> Réinitialiser</Button>
              <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/users/${u.id}/revoke-sessions`, { method: "POST" }), { ok: "Sessions fermées" })}><LogOut /> Déconnecter</Button>
              <Button size="sm" variant="ghost" onClick={async () => (await confirm(`Dissocier les téléphones de ${u.full_name} ? À faire en cas de perte ou de remplacement.`)) && act(() => api(`/platform/tenants/${tenant.id}/users/${u.id}/reset-devices`, { method: "POST" }), { ok: "Téléphones dissociés" })}><Smartphone /> Dissocier le téléphone</Button></div>}
          </li>))}{users.data?.length === 0 && <li className="p-4 text-muted-foreground">Aucun utilisateur.</li>}</ul>)}
      <UserProfileDialog open={!!profileFor} onClose={() => setProfileFor(null)} canEditEmail
                         initial={profileFor && { email: profileFor.email, full_name: profileFor.full_name, department: profileFor.department, job_title: profileFor.job_title, locale: profileFor.locale }}
                         emailHint="Adresse de connexion, valable pour toutes les organisations de la personne."
                         onSave={(changes) => api(`/platform/tenants/${tenant.id}/users/${profileFor!.id}`, { method: "PATCH", body: changes }).then(() => qc.invalidateQueries({ queryKey: ["pilot-users", tenant.id] }))} />
      {tab === "sectors" && <SectorsPanel tenantId={tenant.id} canAdmin={canAdmin} />}
      {tab === "connectors" && (
        <ul className="divide-y rounded-lg border text-sm">{(conns.data ?? []).map((c) => (
          <li key={c.id} className="flex items-center gap-2 px-3 py-2">
            <span className="flex-1">{c.name} <span className="text-muted-foreground">· {c.kind_label}{c.last_run_at ? ` · ${timeAgo(c.last_run_at)}` : ""}</span></span>
            <Badge tone={c.last_status === "error" ? "red" : "green"}>{c.last_status ?? "—"}</Badge>
            {canAdmin && <>
              <Button size="sm" variant="ghost" onClick={() => act(() => api(`/platform/tenants/${tenant.id}/connectors/${c.id}/run`, { method: "POST" }), { ok: "Exécuté", qc, keys })}><Play /></Button>
              <Button size="sm" variant="ghost" onClick={async () => (await confirm("Supprimer ?")) && act(() => api(`/platform/tenants/${tenant.id}/connectors/${c.id}`, { method: "DELETE" }), { qc, keys })}><Trash2 /></Button></>}
          </li>))}
          {conns.data?.length === 0 && <li className="p-4 text-muted-foreground">Aucun connecteur. Configurez-en depuis « Licences & facturation › Connecteurs ».</li>}</ul>)}
    </Dialog>
  );
}
