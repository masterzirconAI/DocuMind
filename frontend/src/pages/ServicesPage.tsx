import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { AlertTriangle, Building2, CalendarDays, CheckCircle2, Layers, Package, Pencil, Plus, Search, Trash2, Users } from "lucide-react";
import { api } from "@/api/client";
import { useMembers } from "@/hooks/queries";
import { act } from "@/lib/act";
import { useCan } from "@/stores/session";
import { Avatar, Badge, Button, Card, EmptyState, Field, Input, PageHeader, Skeleton, SwitchField, Textarea } from "@/components/ui/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/overlay";
import { cn, formatDateTime } from "@/utils/format";

interface ServiceOut { id: string; code: string; name: string; description: string | null; is_active: boolean; member_ids: string[]; created_at: string }
interface CatalogItem { code: string; name: string; version: string; description: string | null; dependencies: string[] }
interface Installation { id: string; socle_code: string; catalog_version: string; status: string; completed_at: string | null; last_error: string | null }
interface Preview {
  socle: string; version: string; dependencies: { code: string; installed: boolean }[];
  actions: { kind: string; code: string; action: string }[]; conflicts: { kind: string; code: string }[];
  missing_dependencies: { code: string }[]; requires_follow_up: boolean;
}

const KIND: Record<string, string> = { role: "Rôle", group: "Groupe", document_type: "Type documentaire", object_type: "Type d'objet" };

/** Services (departments) of the organisation: members, and business "socles" installed per service. */
export default function ServicesPage() {
  const qc = useQueryClient();
  const can = useCan();
  const q = useQuery({ queryKey: ["services", "admin"], queryFn: () => api<ServiceOut[]>("/services") });
  const [selected, setSelected] = useState<string | null>(null);
  const [editing, setEditing] = useState<ServiceOut | "new" | null>(null);
  const services = q.data ?? [];
  const current = services.find((s) => s.id === selected) ?? services[0] ?? null;
  const refresh = () => qc.invalidateQueries({ queryKey: ["services"] });

  return (
    <div className="space-y-4">
      <PageHeader title="Services" description="Départements de l'organisation. Chaque service voit l'espace commun et ses propres documents, types et workflows ; les autres services restent invisibles."
                  actions={can("service:create") && <Button onClick={() => setEditing("new")}><Plus /> Nouveau service</Button>} />
      {q.isLoading ? <Skeleton className="h-48" /> : services.length === 0 ? (
        <EmptyState icon={Building2} title="Aucun service" description="Sans service, toute l'organisation partage un espace commun. Créez des services pour cloisonner les départements (RH, Comptabilité, Juridique…)." />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <Card className="h-fit p-2">
            <ul className="space-y-0.5">
              {services.map((s) => (
                <li key={s.id}>
                  <button onClick={() => setSelected(s.id)}
                          className={cn("flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left text-sm transition", current?.id === s.id ? "bg-primary/10 text-primary ring-1 ring-primary/20" : "hover:bg-muted")}>
                    <span className={cn("flex size-8 shrink-0 items-center justify-center rounded-lg", current?.id === s.id ? "gradient-brand text-white" : "bg-muted text-muted-foreground")}><Building2 className="size-4" /></span>
                    <span className="min-w-0 flex-1"><span className="block truncate font-medium">{s.name}</span><span className="block text-[11px] text-muted-foreground">{s.code} · {s.member_ids.length} membre{s.member_ids.length > 1 ? "s" : ""}</span></span>
                    {!s.is_active && <Badge tone="neutral">Inactif</Badge>}
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          {current && <ServiceDetail key={current.id} service={current} onEdit={() => setEditing(current)} onChanged={refresh} />}
        </div>
      )}
      {editing && <ServiceDialog service={editing === "new" ? null : editing} onClose={() => setEditing(null)}
                                 onSaved={(id) => { refresh(); setSelected(id); setEditing(null); }} />}
    </div>
  );
}

function ServiceDetail({ service, onEdit, onChanged }: { service: ServiceOut; onEdit: () => void; onChanged: () => void }) {
  const qc = useQueryClient();
  const can = useCan();
  const { data: members = [] } = useMembers();
  const [picked, setPicked] = useState<Set<string>>(new Set(service.member_ids));
  const [filter, setFilter] = useState("");
  const [deleting, setDeleting] = useState(false);
  const dirty = picked.size !== service.member_ids.length || service.member_ids.some((id) => !picked.has(id));
  const active = members.filter((m) => m.status === "active");
  const shown = useMemo(() => active.filter((m) => `${m.user.full_name} ${m.user.email}`.toLowerCase().includes(filter.toLowerCase())), [active, filter]);

  const saveMembers = () => act(() => api(`/services/${service.id}/members`, { method: "PUT", body: { user_ids: [...picked] } }),
    { ok: "Membres enregistrés", qc, keys: [["services"]] }).then(onChanged);

  return (
    <div className="space-y-4">
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center gap-4 bg-gradient-to-r from-primary/10 via-violet-500/5 to-transparent p-5">
          <span className="flex size-12 items-center justify-center rounded-2xl gradient-brand text-white shadow-sm"><Building2 className="size-6" /></span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2"><h2 className="text-lg font-semibold">{service.name}</h2><Badge tone="outline">{service.code}</Badge>
              {service.is_active ? <Badge tone="green">Actif</Badge> : <Badge tone="neutral">Inactif</Badge>}</div>
            {service.description && <p className="text-sm text-muted-foreground">{service.description}</p>}
            <p className="mt-0.5 flex items-center gap-1 text-xs text-muted-foreground"><CalendarDays className="size-3" /> Créé le {formatDateTime(service.created_at)}</p>
          </div>
          <div className="flex gap-1">
            {can("service:update") && <Button size="sm" variant="outline" onClick={onEdit}><Pencil /> Modifier</Button>}
            {can("service:delete") && <Button size="sm" variant="ghost" aria-label="Supprimer le service" onClick={() => setDeleting(true)}><Trash2 /></Button>}
          </div>
        </div>
      </Card>

      <Card className="space-y-3 p-5">
        <div className="flex items-center gap-2"><Users className="size-4" /><h3 className="font-medium">Membres ({picked.size})</h3>
          {can("service:manage_members") && dirty && <Button size="sm" className="ml-auto" onClick={saveMembers}>Enregistrer</Button>}
        </div>
        <p className="text-xs text-muted-foreground">Seuls les membres affectés peuvent sélectionner ce service dans la barre du haut.</p>
        <Input icon={Search} placeholder="Rechercher une personne" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filtrer les membres" />
        <ul className="grid max-h-72 gap-1.5 overflow-auto sm:grid-cols-2">
          {shown.map((m) => (
            <li key={m.user.id}>
              <label className={cn("flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2 text-sm transition", picked.has(m.user.id) ? "border-primary/40 bg-primary/[0.04]" : "border-transparent hover:bg-muted")}>
                <input type="checkbox" disabled={!can("service:manage_members")}
                       checked={picked.has(m.user.id)}
                       onChange={(e) => setPicked((prev) => { const n = new Set(prev); e.target.checked ? n.add(m.user.id) : n.delete(m.user.id); return n; })} />
                <Avatar name={m.user.full_name} className="size-7 text-[10px]" />
                <span className="min-w-0 flex-1"><span className="block truncate font-medium">{m.user.full_name}</span><span className="block truncate text-xs text-muted-foreground">{m.user.email}</span></span>
              </label>
            </li>
          ))}
        </ul>
      </Card>

      <Socles service={service} />

      <ConfirmDialog open={deleting} onOpenChange={setDeleting} title={`Supprimer le service « ${service.name} » ?`}
                     description="La suppression est refusée tant que des documents, dossiers ou paramétrages appartiennent à ce service. Désactivez-le plutôt pour le masquer."
                     confirmLabel="Supprimer" destructive
                     onConfirm={() => act(() => api(`/services/${service.id}`, { method: "DELETE" }), { ok: "Service supprimé", qc, keys: [["services"]] }).then(onChanged)} />
    </div>
  );
}

function Socles({ service }: { service: ServiceOut }) {
  const qc = useQueryClient();
  const can = useCan();
  const catalog = useQuery({ queryKey: ["services", service.id, "catalog"], queryFn: () => api<CatalogItem[]>(`/services/${service.id}/socles/catalog`) });
  const installed = useQuery({ queryKey: ["services", service.id, "socles"], queryFn: () => api<Installation[]>(`/services/${service.id}/socles`) });
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const done = new Map((installed.data ?? []).map((i) => [i.socle_code, i]));

  const open = async (code: string) => {
    setBusy(true);
    try { setPreview(await api<Preview>(`/services/${service.id}/socles/${code}/preview`, { method: "POST" })); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const install = async () => {
    if (!preview) return;
    const r = await act(() => api<{ status: string }>(`/services/${service.id}/socles/${preview.socle}/install`, { method: "POST" }),
      { qc, keys: [["services", service.id, "socles"], ["document-types"], ["object-types"]] });
    if (r) { toast.success(r.status === "completed" ? "Socle installé" : `Installation : ${r.status}`); setPreview(null); }
  };

  return (
    <Card className="space-y-3 p-5">
      <div className="flex items-center gap-2"><Package className="size-4" /><h3 className="font-medium">Socles métier</h3></div>
      <p className="text-xs text-muted-foreground">Un socle apporte des types documentaires, types d'objets, rôles et groupes prêts à l'emploi pour un métier. L'installation est idempotente : les éléments existants sont réutilisés, jamais écrasés.</p>
      {!service.is_active && <p className="text-xs text-warning">Activez le service pour installer un socle.</p>}
      <ul className="grid gap-2 md:grid-cols-2">
        {[...(catalog.data ?? [])].sort((a, b) => a.dependencies.length - b.dependencies.length || a.name.localeCompare(b.name)).map((c) => {
          const inst = done.get(c.code);
          return (
            <li key={c.code} className={cn("flex flex-col gap-2 rounded-xl border p-4 transition", inst ? "border-emerald-500/30 bg-emerald-500/[0.03]" : "border-border/80 hover:border-primary/30")}>
              <div className="flex items-start gap-3">
                <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg", inst ? "bg-emerald-500/15 text-emerald-600" : "bg-primary/10 text-primary")}><Layers className="size-4" /></span>
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium">{c.name}</p>
                  <p className="line-clamp-2 text-xs text-muted-foreground">{c.description}</p>
                </div>
                <Badge tone="outline">v{c.version}</Badge>
              </div>
              {c.dependencies.length > 0 && <p className="text-[11px] text-muted-foreground">Requiert : {c.dependencies.join(", ")}</p>}
              <div className="mt-auto flex items-center gap-2">
                {inst ? <span className="flex items-center gap-1 text-xs text-success"><CheckCircle2 className="size-3.5" /> Installé{inst.completed_at ? ` le ${formatDateTime(inst.completed_at)}` : ""}</span>
                      : <span className="text-xs text-muted-foreground">Non installé</span>}
                {can("service:update") && service.is_active && (
                  <Button size="sm" variant="outline" className="ml-auto" disabled={busy} onClick={() => open(c.code)}>{inst ? "Revoir" : "Installer…"}</Button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {preview && (
        <Dialog open onOpenChange={(o) => !o && setPreview(null)} size="lg" title={`Installer « ${catalog.data?.find((c) => c.code === preview.socle)?.name ?? preview.socle} »`}
                description={`Version ${preview.version} dans le service ${service.name}. Rien n'est modifié avant votre confirmation.`}
                footer={<><Button variant="outline" onClick={() => setPreview(null)}>Annuler</Button>
                  <Button onClick={install} disabled={preview.conflicts.length > 0 || preview.missing_dependencies.length > 0}>Installer</Button></>}>
          <div className="space-y-3">
            {preview.missing_dependencies.length > 0 && (
              <p className="flex items-center gap-2 rounded-md bg-warning/10 p-2 text-sm"><AlertTriangle className="size-4 text-warning" /> Installez d'abord : {preview.missing_dependencies.map((d) => d.code).join(", ")}</p>
            )}
            {preview.conflicts.length > 0 && (
              <p className="flex items-center gap-2 rounded-md bg-destructive/10 p-2 text-sm"><AlertTriangle className="size-4 text-destructive" /> {preview.conflicts.length} conflit(s) : un élément du même code existe déjà avec un autre contenu ou dans un autre service.</p>
            )}
            <ul className="max-h-72 divide-y overflow-auto rounded-md border text-sm">
              {preview.actions.map((a, i) => (
                <li key={i} className="flex items-center gap-2 px-3 py-1.5">
                  <span className="w-36 shrink-0 text-xs text-muted-foreground">{KIND[a.kind] ?? a.kind}</span>
                  <span className="min-w-0 flex-1 truncate font-mono text-xs">{a.code}</span>
                  <Badge tone={a.action === "create" ? "blue" : a.action === "conflict" ? "red" : "neutral"}>
                    {a.action === "create" ? "Créé" : a.action === "conflict" ? "Conflit" : "Réutilisé"}
                  </Badge>
                </li>
              ))}
            </ul>
            {preview.requires_follow_up && <p className="text-xs text-muted-foreground">Certains éléments du socle (champs détaillés, workflows, listes de valeurs) seront à compléter dans les designers après l'installation.</p>}
          </div>
        </Dialog>
      )}
    </Card>
  );
}

function ServiceDialog({ service, onClose, onSaved }: { service: ServiceOut | null; onClose: () => void; onSaved: (id: string) => void }) {
  const [code, setCode] = useState(service?.code ?? "");
  const [name, setName] = useState(service?.name ?? "");
  const [description, setDescription] = useState(service?.description ?? "");
  const [active, setActive] = useState(service?.is_active ?? true);
  const [busy, setBusy] = useState(false);
  const validCode = /^[A-Z][A-Z0-9_]{1,59}$/.test(code);
  const save = async () => {
    setBusy(true);
    try {
      const out = service
        ? await api<ServiceOut>(`/services/${service.id}`, { method: "PUT", body: { name, description: description || null, is_active: active } })
        : await api<ServiceOut>("/services", { method: "POST", body: { code, name, description: description || null } });
      toast.success(service ? "Service mis à jour" : "Service créé");
      onSaved(out.id);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={service ? "Modifier le service" : "Nouveau service"}
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button disabled={busy || !name.trim() || (!service && !validCode)} onClick={save}>Enregistrer</Button></>}>
      <div className="space-y-4">
        <Field label="Nom" required><Input icon={Building2} value={name} onChange={(e) => setName(e.target.value)} placeholder="Ressources humaines" /></Field>
        {!service && (
          <Field label="Code" required hint="Majuscules, chiffres et _ ; non modifiable ensuite." error={code && !validCode ? "Commencez par une lettre, 2 caractères minimum." : undefined}>
            <Input value={code} onChange={(e) => setCode(e.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, ""))} placeholder="RH" />
          </Field>
        )}
        <Field label="Description" optional><Textarea rows={2} placeholder="Périmètre, documents traités…" value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
        {service && <SwitchField checked={active} onChange={setActive} label="Service actif" />}
      </div>
    </Dialog>
  );
}
