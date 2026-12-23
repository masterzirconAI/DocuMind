import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, ChevronRight, Database, FileText, HardDrive, Pause, Play, Plus, Search, Settings2, Users } from "lucide-react";
import { TenantManager } from "@/features/pilot/TenantManager";
import { trialLeft } from "@/features/demo/trial";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useSessionStore } from "@/stores/session";
import type { Plan, TenantDetail } from "@/types/api";
import { cn, formatBytes, formatDate, initials } from "@/utils/format";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, PageHeader, Select, StatCard } from "@/components/ui/primitives";

const STATUS: Record<string, { label: string; tone: "green" | "amber" | "neutral" | "blue" }> = {
  active: { label: "Actif", tone: "green" }, suspended: { label: "Suspendu", tone: "amber" },
  provisioning: { label: "En création", tone: "blue" }, archived: { label: "Archivé", tone: "neutral" },
};
const AVATARS = ["from-blue-500 to-indigo-600", "from-violet-500 to-fuchsia-600", "from-emerald-500 to-teal-600", "from-amber-500 to-orange-600", "from-sky-500 to-cyan-600", "from-rose-500 to-pink-600"];
const avatarFor = (id: string) => AVATARS[parseInt(id.replace(/-/g, "").slice(-4), 16) % AVATARS.length];

function StatusBadge({ status }: { status: string }) {
  const s = STATUS[status] ?? { label: status, tone: "neutral" as const };
  return <Badge tone={s.tone}><span className="size-1.5 rounded-full bg-current" />{s.label}</Badge>;
}
import { Dialog } from "@/components/ui/overlay";
import { ModuleChip } from "@/components/ui/moduleIcons";

const MODULE_NAMES: Record<string, string> = { ged: "GED", ocr: "OCR", search: "Recherche", sharing: "Partage", workflows: "Workflows", signature: "Signature", ai: "IA", lina: "Lina", victor: "Victor", connectors: "Connecteurs", api: "API", webhooks: "Webhooks", projects: "Projets", reporting: "Reporting", sso: "SSO", support: "Support" };

export default function PlatformPage() {
  const caps = useSessionStore((s) => s.session?.platform_capabilities ?? []);
  const canAdmin = caps.includes("platform:administer");
  const qc = useQueryClient();
  const tenants = useQuery({ queryKey: ["platform-tenants"], queryFn: () => api<TenantDetail[]>("/platform/tenants") });
  const plans = useQuery({ queryKey: ["platform-plans"], queryFn: () => api<Plan[]>("/platform/plans") });
  const metrics = useQuery({ queryKey: ["platform-metrics"], queryFn: () => api<{ tenants: Record<string, number>; users: number; documents: number; storage_bytes: number }>("/platform/metrics") });
  const [selected, setSelected] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const list = useMemo(() => (tenants.data ?? []).filter((t) => !q || `${t.name} ${t.slug}`.toLowerCase().includes(q.toLowerCase())), [tenants.data, q]);
  useEffect(() => { if (!selected && tenants.data?.length) setSelected(tenants.data[0].id); }, [selected, tenants.data]);
  const detail = useQuery({ queryKey: ["platform-tenant", selected], queryFn: () => api<TenantDetail>(`/platform/tenants/${selected}`), enabled: !!selected });
  const [open, setOpen] = useState(false);
  const [managing, setManaging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ name: "", slug: "", plan_code: "business", admin_email: "", admin_full_name: "", admin_password: "" });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["platform-tenants"] });
    qc.invalidateQueries({ queryKey: ["platform-metrics"] });
    qc.invalidateQueries({ queryKey: ["platform-tenant"] });
  };

  const create = async () => {
    setBusy(true);
    try {
      const t = await api<TenantDetail>("/platform/tenants", { method: "POST", body: { ...form, admin_password: form.admin_password || null } });
      toast.success(`Tenant ${t.name} provisionné`);
      setOpen(false);
      setSelected(t.id);
      refresh();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const setStatus = async (id: string, status: string) => {
    try {
      await api(`/platform/tenants/${id}/status`, { method: "POST", body: { status } });
      toast.success(status === "suspended" ? "Tenant suspendu" : "Tenant réactivé");
      refresh();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const m = metrics.data;
  return (
    <>
      <PageHeader title="Console Pilote" description="Vos organisations clientes, leurs packs, quotas et consommation, en un coup d'œil."
                  actions={canAdmin && <Button onClick={() => setOpen(true)}><Plus /> Nouveau tenant</Button>} />
      <div className="mb-7 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard icon={Building2} tone="blue" label="Tenants actifs" value={m?.tenants.active ?? "—"} hint={m ? `${m.tenants.suspended} suspendu(s)` : undefined} />
        <StatCard icon={Users} tone="violet" label="Utilisateurs" value={m?.users ?? "—"} hint="Toutes organisations confondues" />
        <StatCard icon={FileText} tone="emerald" label="Documents" value={m?.documents.toLocaleString("fr-FR") ?? "—"} hint="Versions courantes" />
        <StatCard icon={Database} tone="amber" label="Stockage" value={formatBytes(m?.storage_bytes)} hint="Fichiers et versions" />
      </div>

      <div className="grid gap-6 xl:grid-cols-[1fr_400px]">
        <Card className="overflow-hidden">
          <CardHeader icon={Building2} title="Organisations" description={`${tenants.data?.length ?? 0} tenant(s)`}
                      actions={<div className="relative w-56 max-w-full"><Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher…" className="h-9 pl-9" aria-label="Rechercher un tenant" /></div>} />
          {tenants.data && !tenants.data.length ? (
            <EmptyState icon={Building2} title="Aucune organisation" description="Créez votre premier tenant : il recevra ses quotas, ses rôles et son administrateur."
                        action={canAdmin && <Button onClick={() => setOpen(true)}><Plus /> Nouveau tenant</Button>} />
          ) : (
            <ul className="divide-y divide-border/70">
              {list.map((t) => (
                <li key={t.id}>
                  <button type="button" onClick={() => setSelected(t.id)}
                          className={cn("group relative flex w-full items-center gap-4 px-5 py-3.5 text-left transition",
                                        selected === t.id ? "bg-primary/[0.05]" : "hover:bg-muted/50")}>
                    {selected === t.id && <span className="absolute inset-y-2 left-0 w-[3px] rounded-r-full gradient-brand" aria-hidden="true" />}
                    <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br text-sm font-semibold text-white shadow-sm", avatarFor(t.id))}>{initials(t.name)}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-semibold">{t.name}</span>
                      <span className="block truncate font-mono text-xs text-muted-foreground">{t.slug}</span>
                    </span>
                    <span className="hidden w-28 text-sm sm:block"><span className="rounded-md bg-muted px-2 py-0.5 text-xs font-medium">{t.plan?.name ?? "—"}</span></span>
                    <span className="flex w-40 flex-wrap justify-end gap-1">
                      <StatusBadge status={t.status} />
                      {t.trial_ends_at && <Badge tone={new Date(t.trial_ends_at) < new Date() ? "red" : "blue"}>{new Date(t.trial_ends_at) < new Date() ? "Démo expirée" : `Démo · ${trialLeft(t.trial_ends_at).label}`}</Badge>}
                    </span>
                    <span className="hidden w-28 text-right text-xs text-muted-foreground md:block">{formatDate(t.created_at)}</span>
                    <ChevronRight className="size-4 text-muted-foreground/60 transition group-hover:translate-x-0.5" />
                  </button>
                </li>
              ))}
              {tenants.data && !list.length && <li className="px-5 py-8 text-center text-sm text-muted-foreground">Aucun tenant ne correspond à « {q} ».</li>}
            </ul>
          )}
        </Card>

        <Card className="h-fit overflow-hidden xl:sticky xl:top-2">
          {!detail.data ? (
            <EmptyState icon={Building2} title="Détail du tenant" description="Sélectionnez une organisation pour voir ses quotas et la gérer." />
          ) : (
            <>
              <div className="relative overflow-hidden px-5 pb-5 pt-6">
                <div className="absolute inset-x-0 top-0 h-20 gradient-brand opacity-[0.12]" aria-hidden="true" />
                <div className="relative flex items-center gap-4">
                  <span className={cn("flex size-14 items-center justify-center rounded-2xl bg-gradient-to-br text-lg font-semibold text-white shadow-lift", avatarFor(detail.data.id))}>{initials(detail.data.name)}</span>
                  <div className="min-w-0">
                    <div className="truncate text-lg font-semibold tracking-tight">{detail.data.name}</div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5"><StatusBadge status={detail.data.status} /><Badge tone="outline">Pack {detail.data.plan?.name ?? "—"}</Badge></div>
                  </div>
                </div>
              </div>
              <div className="space-y-5 border-t border-border/70 p-5 text-sm">
                {[
                  { label: "Utilisateurs", icon: Users, used: detail.data.usage?.users ?? 0, limit: detail.data.quotas?.users, fmt: (v: number) => String(v) },
                  { label: "Stockage", icon: HardDrive, used: detail.data.usage?.storage_bytes ?? 0, limit: detail.data.quotas?.storage_bytes, fmt: formatBytes },
                ].map((qq) => {
                  const pct = qq.limit ? Math.min(100, (qq.used / qq.limit) * 100) : 0;
                  return (
                    <div key={qq.label}>
                      <div className="mb-2 flex items-center justify-between text-[13px]">
                        <span className="inline-flex items-center gap-2 font-medium"><qq.icon className="size-4 text-muted-foreground" />{qq.label}</span>
                        <span className="tabular-nums text-muted-foreground">{qq.fmt(qq.used)} / {qq.limit !== undefined ? qq.fmt(qq.limit) : "∞"}</span>
                      </div>
                      <div className="h-2 overflow-hidden rounded-full bg-muted"><div className={cn("h-full rounded-full", pct > 90 ? "bg-destructive" : "gradient-brand")} style={{ width: `${Math.max(pct, 2)}%` }} /></div>
                    </div>
                  );
                })}
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-xl border border-border/70 bg-muted/30 p-3"><div className="text-xs text-muted-foreground">Documents</div><div className="mt-1 text-lg font-semibold tabular-nums">{detail.data.usage?.documents ?? 0}</div></div>
                  <div className="rounded-xl border border-border/70 bg-muted/30 p-3"><div className="text-xs text-muted-foreground">Crédits IA / mois</div><div className="mt-1 text-lg font-semibold tabular-nums">{detail.data.quotas?.ai_credits_monthly?.toLocaleString("fr-FR") ?? "—"}</div></div>
                </div>
                <div>
                  <div className="mb-2 text-[13px] font-medium">Modules activés</div>
                  <div className="flex flex-wrap gap-1.5">{detail.data.modules?.map((x) => <ModuleChip key={x} code={x} label={MODULE_NAMES[x] ?? x} />)}</div>
                </div>
                <div className="grid gap-2 pt-1">
                  <Button onClick={() => setManaging(true)}><Settings2 /> Gérer l'organisation</Button>
                  {canAdmin && (
                    detail.data.status === "active" ? (
                      <Button variant="outline" onClick={() => setStatus(detail.data!.id, "suspended")}><Pause /> Suspendre</Button>
                    ) : detail.data.status === "suspended" ? (
                      <Button variant="outline" onClick={() => setStatus(detail.data!.id, "active")}><Play /> Réactiver</Button>
                    ) : null
                  )}
                </div>
              </div>
            </>
          )}
        </Card>
      </div>

      <Dialog open={open} onOpenChange={setOpen} title="Provisionner un tenant" size="lg"
              description="Crée l'organisation, ses quotas, ses modules, ses rôles système, son administrateur et son espace documentaire initial."
              footer={<><Button variant="outline" onClick={() => setOpen(false)}>Annuler</Button><Button loading={busy} onClick={create}>Créer</Button></>}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Nom de l'organisation"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value, slug: form.slug || e.target.value.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") })} /></Field>
          <Field label="Identifiant (slug)"><Input value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} className="font-mono text-xs" /></Field>
          <Field label="Plan">
            <Select value={form.plan_code} onChange={(e) => setForm({ ...form, plan_code: e.target.value })}>
              {plans.data?.map((p) => <option key={p.code} value={p.code}>{p.name} — {p.max_users} utilisateurs, {formatBytes(p.max_storage_bytes)}</option>)}
            </Select>
          </Field>
          <div />
          <Field label="Nom de l'administrateur"><Input value={form.admin_full_name} onChange={(e) => setForm({ ...form, admin_full_name: e.target.value })} /></Field>
          <Field label="E-mail de l'administrateur"><Input type="email" value={form.admin_email} onChange={(e) => setForm({ ...form, admin_email: e.target.value })} /></Field>
          <div className="sm:col-span-2">
            <Field label="Mot de passe initial" hint="Facultatif si l'utilisateur existe déjà sur la plateforme"><Input type="password" autoComplete="new-password" value={form.admin_password} onChange={(e) => setForm({ ...form, admin_password: e.target.value })} /></Field>
          </div>
        </div>
      </Dialog>
      {managing && detail.data && <TenantManager tenant={detail.data} canAdmin={canAdmin} onClose={() => { setManaging(false); detail.refetch(); }} />}
    </>
  );
}
