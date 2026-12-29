import { confirm } from "@/components/ui/confirm";
import { TypeScopePicker } from "@/pages/GroupsPage";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, Briefcase, Building2, FileSpreadsheet, Search, UserRound, Globe2, KeyRound, KeySquare, Lock, LockOpen, MonitorSmartphone, Smartphone, Users, Mail, MoreHorizontal, Pencil, Plus, ShieldCheck, UserMinus, UserX, UserCheck } from "lucide-react";
import { UserProfileDialog } from "@/features/users/UserProfileDialog";
import { DomainsPanel } from "@/features/domains/DomainsPanel";
import { TenantSsoPanel } from "@/features/sso/TenantSsoPanel";
import { ImportUsersDialog } from "@/features/users/ImportUsersDialog";
import { LicencesDialog, SessionsDialog } from "@/features/users/MemberAccessDialogs";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useMembers, useRoles } from "@/hooks/queries";
import { useCan, useSessionStore } from "@/stores/session";
import type { Member, Role } from "@/types/api";
import { formatDateTime } from "@/utils/format";
import { Avatar, Badge, Button, Card, ChoiceCard, Field, FormSection, Input, PageHeader, Switch, SwitchField, Tabs } from "@/components/ui/primitives";
import { ConfirmDialog, Dialog, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger } from "@/components/ui/overlay";

export default function UsersPage() {
  const [tab, setTab] = useState<"members" | "roles" | "domains" | "sso">("members");
  const can = useCan();
  return (
    <>
      <PageHeader title="Utilisateurs & rôles" description="Gérez les membres de votre organisation, leurs rôles et leurs permissions." />
      <Tabs value={tab} onChange={setTab} items={([
        { value: "members", label: "Membres", icon: Users }, { value: "roles", label: "Rôles & permissions", icon: ShieldCheck },
        { value: "domains", label: "Domaines autorisés", icon: Globe2 }, { value: "sso", label: "Connexion SSO", icon: KeySquare },
      ] as const).filter((x) => x.value === "members" || (x.value === "roles" ? can("role:read") : x.value === "sso" ? can("tenant_settings:administer") : can("user:read"))).map((x) => ({ ...x }))} />
      {tab === "members" ? <Members /> : tab === "roles" ? <Roles /> : tab === "sso" ? <TenantSsoPanel mode="tenant" canManage={can("tenant_settings:administer")} /> : <DomainsPanel mode="tenant" canManage={can("tenant_settings:administer")} />}
    </>
  );
}

function Members() {
  const { data: members = [] } = useMembers();
  const { data: roles = [] } = useRoles();
  const can = useCan();
  const me = useSessionStore((s) => s.session?.user.id);
  const qc = useQueryClient();
  const [inviteOpen, setInviteOpen] = useState(false);
  const [editing, setEditing] = useState<Member | null>(null);
  const [pwdFor, setPwdFor] = useState<Member | null>(null);
  const [profileFor, setProfileFor] = useState<Member | null>(null);
  const [removing, setRemoving] = useState<Member | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [sessionsFor, setSessionsFor] = useState<Member | null>(null);
  const [licencesFor, setLicencesFor] = useState<Member | null>(null);
  const [q, setQ] = useState("");
  const shown = members.filter((m) => !q || `${m.user.full_name} ${m.user.email} ${m.job_title ?? ""}`.toLowerCase().includes(q.toLowerCase()));
  const [form, setForm] = useState({ email: "", full_name: "", password: "", department: "", job_title: "", roles: ["standard_user"] });
  const [inviteLink, setInviteLink] = useState<string | null>(null);
  const [pwd, setPwd] = useState("");
  const [busy, setBusy] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["members"] });

  const run = async (fn: () => Promise<unknown>, ok: string, after?: () => void) => {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      refresh();
      after?.();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const toggleRole = (code: string) =>
    setForm((f) => ({ ...f, roles: f.roles.includes(code) ? f.roles.filter((r) => r !== code) : [...f.roles, code] }));

  return (
    <Card>
      <div className="flex items-center justify-between border-b px-5 py-3">
        <div className="flex items-center gap-3">
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher un membre…" className="h-9 w-56" aria-label="Rechercher un membre" />
          <span className="hidden text-sm text-muted-foreground sm:inline">{members.length} membre(s)</span>
        </div>
        {can("user:create") && (
          <div className="flex gap-2">
            <Button size="sm" variant="outline" onClick={() => setImportOpen(true)} data-testid="import-users"><FileSpreadsheet /> Importer depuis Excel</Button>
            <Button size="sm" onClick={() => { setForm({ email: "", full_name: "", password: "", department: "", job_title: "", roles: ["standard_user"] }); setInviteOpen(true); }}>
              <Plus /> Ajouter un utilisateur
            </Button>
          </div>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="border-b bg-muted/40 text-xs text-muted-foreground">
            <tr>
              <th className="px-5 py-2.5 text-left font-medium">Utilisateur</th>
              <th className="px-4 py-2.5 text-left font-medium">Rôles</th>
              <th className="hidden px-4 py-2.5 text-left font-medium md:table-cell">Service</th>
              <th className="px-4 py-2.5 text-left font-medium">Statut</th>
              <th className="hidden px-4 py-2.5 text-left font-medium lg:table-cell">Dernière connexion</th>
              <th className="w-10" />
            </tr>
          </thead>
          <tbody className="divide-y">
            {shown.map((m) => (
              <tr key={m.user.id}>
                <td className="px-5 py-3">
                  <div className="flex items-center gap-3">
                    <Avatar name={m.user.full_name} />
                    <div>
                      <div className="font-medium">{m.user.full_name} {m.user.id === me && <span className="text-xs text-muted-foreground">(vous)</span>}</div>
                      <div className="text-xs text-muted-foreground">{m.user.email}</div>
                    </div>
                  </div>
                </td>
                <td className="px-4 py-3"><div className="flex flex-wrap gap-1">{m.roles.map((r) => <Badge key={r.id} tone="blue">{r.name}</Badge>)}</div></td>
                <td className="hidden px-4 py-3 text-muted-foreground md:table-cell">{m.department ?? "—"}</td>
                <td className="px-4 py-3">
                  <div className="flex flex-wrap items-center gap-1">
                    <Badge tone={m.status === "active" ? "green" : m.status === "invited" ? "amber" : "neutral"}>
                      {m.status === "active" ? "Actif" : m.status === "invited" ? "Invité" : "Désactivé"}
                    </Badge>
                    {m.locked_until && <Badge tone="red" ><Lock className="size-3" /> Bloqué</Badge>}
                    {!!m.active_sessions && <Badge tone="outline" title="Sessions ouvertes">{m.active_sessions} session(s)</Badge>}
                    {!!m.mobile_devices && <Badge tone="green" title="Connexions validées depuis l'application mobile"><Smartphone className="size-3" /> {m.mobile_devices}</Badge>}
                    {(m.licences ?? []).length > 0 && <Badge tone="blue" title={(m.licences ?? []).join(", ")}>{(m.licences ?? []).length} licence(s)</Badge>}
                  </div>
                </td>
                <td className="hidden px-4 py-3 text-muted-foreground lg:table-cell">{formatDateTime(m.user.last_login_at)}</td>
                <td className="px-2 py-3">
                  {(m.user.id !== me || can("user:update")) && (can("user:update") || can("user:delete")) && (
                    <DropdownMenu>
                      <DropdownTrigger asChild><button className="rounded p-1 hover:bg-muted" aria-label="Actions"><MoreHorizontal className="size-4" /></button></DropdownTrigger>
                      <DropdownContent>
                        {can("user:update") && (
                          <DropdownItem onSelect={() => setProfileFor(m)}><Pencil /> Modifier les informations</DropdownItem>
                        )}
                        {m.user.id !== me && (<>
                        {can("user:update") && (
                          <DropdownItem onSelect={() => { setEditing(m); setForm({ ...form, roles: m.roles.map((r) => r.code) }); }}>
                            <ShieldCheck /> Modifier les rôles
                          </DropdownItem>
                        )}
                        {can("user:update") && <DropdownItem onSelect={() => setLicencesFor(m)}><BadgeCheck /> Licences</DropdownItem>}
                        {can("user:update") && <DropdownItem onSelect={() => setSessionsFor(m)}><MonitorSmartphone /> Sessions ({m.active_sessions ?? 0})</DropdownItem>}
                        {can("user:update") && m.locked_until && (
                          <DropdownItem onSelect={() => run(() => api(`/users/${m.user.id}/unlock`, { method: "POST" }), "Compte débloqué")}><LockOpen /> Débloquer le compte</DropdownItem>
                        )}
                        {can("user:administer") && !!m.mobile_devices && (
                          <DropdownItem onSelect={async () => {
                            if (await confirm(`Dissocier le(s) téléphone(s) de ${m.user.full_name} ? À faire en cas de perte : ses connexions ne demanderont plus de validation jusqu'à sa prochaine connexion dans l'application.`))
                              await run(() => api(`/users/${m.user.id}/devices`, { method: "DELETE" }), "Téléphone(s) dissocié(s)");
                          }}><Smartphone /> Dissocier le téléphone</DropdownItem>
                        )}
                        {can("user:administer") && (
                          <DropdownItem onSelect={() => { setPwd(""); setPwdFor(m); }}><KeyRound /> Définir le mot de passe</DropdownItem>
                        )}
                        {can("user:create") && m.status === "invited" && (
                          <DropdownItem onSelect={() => run(async () => {
                            const r = await api<{ invitation_status: string; invitation_link: string | null }>(`/users/${m.user.id}/invite`, { method: "POST" });
                            if (r.invitation_link) setInviteLink(r.invitation_link);
                          }, "Invitation renvoyée")}><Mail /> Renvoyer l'invitation</DropdownItem>
                        )}
                        {can("user:update") && (
                          m.status === "disabled" ? (
                            <DropdownItem onSelect={() => run(() => api(`/users/${m.user.id}`, { method: "PATCH", body: { status: "active" } }), "Compte réactivé")}><UserCheck /> Réactiver</DropdownItem>
                          ) : (
                            <DropdownItem onSelect={() => run(() => api(`/users/${m.user.id}`, { method: "PATCH", body: { status: "disabled" } }), "Compte désactivé")}><UserX /> Désactiver</DropdownItem>
                          )
                        )}
                        {can("user:delete") && (<><DropdownSeparator /><DropdownItem destructive onSelect={() => setRemoving(m)}><UserMinus /> Retirer de l'organisation</DropdownItem></>)}
                        </>)}
                      </DropdownContent>
                    </DropdownMenu>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ImportUsersDialog open={importOpen} onOpenChange={setImportOpen} />
      {sessionsFor && <SessionsDialog member={sessionsFor} onClose={() => setSessionsFor(null)} />}
      {licencesFor && <LicencesDialog member={licencesFor} onClose={() => setLicencesFor(null)} />}
      <Dialog open={inviteOpen} onOpenChange={setInviteOpen} title="Ajouter un utilisateur" size="lg"
              description="Sans mot de passe, la personne reçoit un lien pour choisir le sien (par e-mail si configuré, sinon un lien à lui transmettre)."
              footer={<><Button variant="outline" onClick={() => setInviteOpen(false)}>Annuler</Button>
                <Button loading={busy} onClick={() => run(async () => {
                  const r = await api<{ invitation_status?: string; invitation_link?: string | null }>("/users", { method: "POST", body: { email: form.email, full_name: form.full_name, password: form.password || null, department: form.department || null, job_title: form.job_title || null, role_codes: form.roles } });
                  if (r.invitation_link) setInviteLink(r.invitation_link);
                  else if (r.invitation_status === "sent") toast.success("Invitation envoyée par e-mail");
                }, "Utilisateur ajouté", () => setInviteOpen(false))}>Ajouter</Button></>}>
        <div className="space-y-6">
          <FormSection title="Identité" description="Comment cette personne apparaîtra dans l'application." icon={UserRound}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Nom complet" required><Input icon={UserRound} placeholder="Camille Dupont" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
              <Field label="E-mail professionnel" required><Input icon={Mail} type="email" placeholder="camille.dupont@entreprise.fr" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
            </div>
          </FormSection>
          <FormSection title="Organisation" icon={Building2}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Service" optional><Input icon={Building2} placeholder="Comptabilité" value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })} /></Field>
              <Field label="Fonction" optional><Input icon={Briefcase} placeholder="Responsable achats" value={form.job_title} onChange={(e) => setForm({ ...form, job_title: e.target.value })} /></Field>
            </div>
          </FormSection>
          <FormSection title="Accès" description="Laissez le mot de passe vide pour envoyer une invitation." icon={ShieldCheck}>
            <Field label="Mot de passe initial" optional hint="10 caractères min., majuscule, minuscule et chiffre"><Input icon={KeyRound} type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} autoComplete="new-password" /></Field>
            <RolePicker roles={roles} selected={form.roles} onToggle={toggleRole} />
          </FormSection>
        </div>
      </Dialog>

      <Dialog open={!!editing} onOpenChange={(o) => !o && setEditing(null)} title={`Rôles de ${editing?.user.full_name}`} size="sm"
              footer={<><Button variant="outline" onClick={() => setEditing(null)}>Annuler</Button>
                <Button loading={busy} onClick={() => run(() => api(`/users/${editing!.user.id}`, { method: "PATCH", body: { role_codes: form.roles } }), "Rôles mis à jour", () => setEditing(null))}>Enregistrer</Button></>}>
        <RolePicker roles={roles} selected={form.roles} onToggle={toggleRole} />
      </Dialog>

      <Dialog open={!!pwdFor} onOpenChange={(o) => !o && setPwdFor(null)} title="Définir le mot de passe" size="sm"
              footer={<><Button variant="outline" onClick={() => setPwdFor(null)}>Annuler</Button>
                <Button loading={busy} onClick={() => run(() => api(`/users/${pwdFor!.user.id}/password`, { method: "POST", body: { password: pwd } }), "Mot de passe défini", () => setPwdFor(null))}>Enregistrer</Button></>}>
        <Field label="Nouveau mot de passe"><Input type="password" value={pwd} onChange={(e) => setPwd(e.target.value)} autoComplete="new-password" /></Field>
      </Dialog>

      <UserProfileDialog open={!!profileFor} onClose={() => setProfileFor(null)}
                         initial={profileFor && { email: profileFor.user.email, full_name: profileFor.user.full_name, department: profileFor.department, job_title: profileFor.job_title, locale: profileFor.user.locale }}
                         canEditEmail={can("user:administer") && !profileFor?.user.platform_role}
                         emailHint="Si la personne appartient à plusieurs organisations, seul le support plateforme peut changer son e-mail."
                         onSave={async (changes) => { await api(`/users/${profileFor!.user.id}`, { method: "PATCH", body: changes }); refresh(); }} />

      <ConfirmDialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)} destructive loading={busy}
                     title="Retirer l'utilisateur ?" confirmLabel="Retirer"
                     description={`${removing?.user.full_name} perdra immédiatement l'accès à l'organisation. Ses documents sont conservés.`}
                     onConfirm={() => run(() => api(`/users/${removing!.user.id}`, { method: "DELETE" }), "Utilisateur retiré", () => setRemoving(null))} />
      <Dialog open={!!inviteLink} onOpenChange={(o) => !o && setInviteLink(null)} title="Lien d'invitation"
              description="L'envoi d'e-mails n'est pas configuré : transmettez ce lien à la personne par un canal sûr. Il est valable 7 jours et ne fonctionne qu'une fois.">
        <div className="flex gap-2"><code className="flex-1 break-all rounded-md bg-muted p-3 text-xs">{inviteLink}</code>
          <Button variant="outline" onClick={() => { navigator.clipboard.writeText(inviteLink ?? ""); toast.success("Lien copié"); }}>Copier</Button></div>
      </Dialog>
    </Card>
  );
}

function RolePicker({ roles, selected, onToggle }: { roles: Role[]; selected: string[]; onToggle: (c: string) => void }) {
  const [q, setQ] = useState("");
  const shown = roles.filter((r) => !q || `${r.name} ${r.code}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <div className="space-y-2.5">
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-medium">Rôles <span className="font-normal text-muted-foreground">· {selected.length} sélectionné{selected.length > 1 ? "s" : ""}</span></span>
        {roles.length > 6 && <Input icon={Search} placeholder="Filtrer les rôles" value={q} onChange={(e) => setQ(e.target.value)} className="w-52" />}
      </div>
      <div className="grid max-h-72 gap-2 overflow-y-auto pr-1 sm:grid-cols-2">
        {shown.map((r) => (
          <ChoiceCard key={r.id} checked={selected.includes(r.code)} onChange={() => onToggle(r.code)} icon={ShieldCheck}
                      title={r.name}
                      description={r.description || (r.permissions.length ? `${r.permissions.length} permission${r.permissions.length > 1 ? "s" : ""}` : r.is_system ? "Rôle standard" : "Rôle personnalisé")} />
        ))}
        {!shown.length && <p className="col-span-full py-4 text-center text-sm text-muted-foreground">Aucun rôle ne correspond.</p>}
      </div>
    </div>
  );
}

const ACTION_LABELS: Record<string, string> = {
  create: "Créer", read: "Lire", update: "Modifier", delete: "Supprimer", download: "Télécharger", share: "Partager",
  validate: "Valider", approve: "Approuver", administer: "Administrer",
};

function Roles() {
  const { data: roles = [] } = useRoles();
  const { data: perms = [] } = useQuery({ queryKey: ["permissions"], queryFn: () => api<{ code: string; resource: string; action: string }[]>("/permissions") });
  const can = useCan();
  const qc = useQueryClient();
  const [edit, setEdit] = useState<{ id?: string; code: string; name: string; description: string; permissions: string[]; document_type_scope: string[] | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const byResource = useMemo(() => {
    const m = new Map<string, string[]>();
    perms.forEach((p) => m.set(p.resource, [...(m.get(p.resource) ?? []), p.action]));
    return m;
  }, [perms]);
  const actions = Object.keys(ACTION_LABELS);

  const save = async () => {
    if (!edit) return;
    setBusy(true);
    try {
      await api(edit.id ? `/roles/${edit.id}` : "/roles", { method: edit.id ? "PUT" : "POST", body: edit });
      toast.success("Rôle enregistré");
      qc.invalidateQueries({ queryKey: ["roles"] });
      setEdit(null);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="mb-4 flex justify-end">
        {can("role:create") && <Button size="sm" onClick={() => setEdit({ code: "", name: "", description: "", permissions: [], document_type_scope: null })}><Plus /> Rôle personnalisé</Button>}
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {roles.map((r) => (
          <Card key={r.id} className="p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="font-semibold">{r.name}</h3>
                <p className="mt-0.5 text-xs text-muted-foreground">{r.description}</p>
              </div>
              {r.is_system && <Badge tone="outline">Système</Badge>}
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5 text-xs text-muted-foreground">
              <span>{r.permissions.length} permissions</span>
              <span>· {r.document_type_scope == null ? "tous les types de documents" : `${r.document_type_scope.length} type(s) de documents`}</span>
              <span>· {r.permissions.includes("document:download") ? "téléchargement autorisé" : "pas de téléchargement"}</span>
            </div>
            {can("role:update") && r.code !== "tenant_admin" && (
              <Button variant="outline" size="sm" className="mt-4"
                      onClick={() => setEdit({ id: r.id, code: r.code, name: r.name, description: r.description ?? "", permissions: [...r.permissions], document_type_scope: r.document_type_scope ?? null })}>
                Modifier les permissions
              </Button>
            )}
          </Card>
        ))}
      </div>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)} title={edit?.id ? `Rôle : ${edit.name}` : "Nouveau rôle"} size="xl"
              footer={<><Button variant="outline" onClick={() => setEdit(null)}>Annuler</Button><Button loading={busy} onClick={save}>Enregistrer</Button></>}>
        {edit && (
          <>
            <div className="mb-5 grid gap-4 sm:grid-cols-3">
              <Field label="Nom"><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
              <Field label="Code" hint="minuscules et _"><Input value={edit.code} disabled={!!edit.id} onChange={(e) => setEdit({ ...edit, code: e.target.value })} className="font-mono text-xs" /></Field>
              <Field label="Description"><Input value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
            </div>
            <div className="mb-5 rounded-md border p-4">
              <div className="mb-1 text-sm font-semibold">Types de documents accessibles</div>
              <p className="mb-3 text-xs text-muted-foreground">Matrice d'accès : un utilisateur voit l'union des types autorisés par ses rôles et ses groupes de sécurité. Les autres documents lui sont invisibles (liste, recherche, Lina, Victor, rapports).</p>
              <TypeScopePicker value={edit.document_type_scope} onChange={(v) => setEdit({ ...edit, document_type_scope: v })} />
              <div className="mt-3"><SwitchField checked={edit.permissions.includes("document:download")} label="Autoriser le téléchargement des documents"
                onChange={(v) => setEdit({ ...edit, permissions: v ? [...new Set([...edit.permissions, "document:download"])] : edit.permissions.filter((p) => p !== "document:download") })} /></div>
            </div>
            <div className="overflow-x-auto rounded-md border">
              <table className="w-full text-xs">
                <thead className="bg-muted/40"><tr><th className="px-3 py-2 text-left">Ressource</th>{actions.map((a) => <th key={a} className="px-2 py-2">{ACTION_LABELS[a]}</th>)}</tr></thead>
                <tbody className="divide-y">
                  {[...byResource.entries()].map(([res, acts]) => (
                    <tr key={res}>
                      <td className="px-3 py-2 font-medium">{res}</td>
                      {actions.map((a) => {
                        const code = `${res}:${a}`;
                        return (
                          <td key={a} className="px-2 py-2 text-center">
                            {acts.includes(a) && (
                              <Switch checked={edit.permissions.includes(code)} label={code}
                                      onChange={(v) => setEdit({ ...edit, permissions: v ? [...edit.permissions, code] : edit.permissions.filter((p) => p !== code) })} />
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Dialog>
    </>
  );
}
