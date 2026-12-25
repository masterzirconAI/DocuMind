import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { useDocumentTypes, useGroups, useMembers, type SecurityGroup } from "@/hooks/queries";
import { useCan } from "@/stores/session";
import { Avatar, Badge, Button, Card, EmptyState, Field, Input, PageHeader, SwitchField, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { confirm } from "@/components/ui/confirm";

/** Document-type access picker shared by roles and security groups (null = all types). */
export function TypeScopePicker({ value, onChange }: { value: string[] | null; onChange: (v: string[] | null) => void }) {
  const { data: types = [] } = useDocumentTypes();
  const all = value === null;
  const toggle = (id: string) => onChange((value ?? []).includes(id) ? (value ?? []).filter((x) => x !== id) : [...(value ?? []), id]);
  return (
    <div className="space-y-2">
      <SwitchField checked={all} onChange={(v) => onChange(v ? null : [])} label="Tous les types de documents" />
      {!all && (
        <div className="grid max-h-56 gap-1 overflow-y-auto rounded-md border p-2 sm:grid-cols-2">
          {types.map((t) => (
            <label key={t.id} className="flex items-center gap-2 rounded px-2 py-1 text-sm hover:bg-muted">
              <input type="checkbox" checked={(value ?? []).includes(t.id)} onChange={() => toggle(t.id)} />
              <span className="size-2 rounded-full" style={{ background: t.color ?? "#64748b" }} />{t.name}
            </label>))}
          <label className="flex items-center gap-2 rounded px-2 py-1 text-sm hover:bg-muted">
            <input type="checkbox" checked={(value ?? []).includes("unclassified")} onChange={() => toggle("unclassified")} /> Documents non classés
          </label>
        </div>)}
    </div>
  );
}

export default function GroupsPage() {
  const can = useCan();
  const qc = useQueryClient();
  const { data: groups = [] } = useGroups();
  const { data: members = [] } = useMembers();
  const { data: types = [] } = useDocumentTypes();
  const [edit, setEdit] = useState<Partial<SecurityGroup> | null>(null);
  const [memberIds, setMemberIds] = useState<string[]>([]);
  const [filter, setFilter] = useState("");
  const open = (g: Partial<SecurityGroup>) => { setEdit(g); setMemberIds((g.members ?? []).map((m) => m.id)); };
  const save = () => act(() => api(edit?.id ? `/groups/${edit.id}` : "/groups", {
    method: edit?.id ? "PUT" : "POST",
    body: { name: edit?.name, description: edit?.description || null, member_ids: memberIds, document_type_scope: edit?.document_type_scope ?? null },
  }), { ok: "Groupe enregistré", qc, keys: [["groups"]] }).then((r) => r && setEdit(null));
  const remove = async (g: SecurityGroup) => (await confirm(`Supprimer le groupe « ${g.name} » ?`)) &&
    act(() => api(`/groups/${g.id}`, { method: "DELETE" }), { ok: "Groupe supprimé", qc, keys: [["groups"]] });

  return (
    <div>
      <PageHeader title="Groupes de sécurité" description="Regroupez des utilisateurs pour leur donner des droits sur des types de documents, des filtres partagés, des étapes de workflow ou des rapports."
                  actions={can("group:create") && <Button onClick={() => open({ name: "", document_type_scope: [] })}><Plus /> Nouveau groupe</Button>} />
      {groups.length === 0 ? <Card><EmptyState icon={ShieldCheck} title="Aucun groupe" /></Card> : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {groups.map((g) => (
            <Card key={g.id} className="group flex flex-col p-5 transition hover:-translate-y-0.5 hover:shadow-lift">
              <div className="flex items-start gap-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-primary/15 to-violet-500/15 text-primary"><ShieldCheck className="size-5" /></span>
                <div className="min-w-0 flex-1">
                  <div className="truncate font-semibold">{prettyName(g.name)}</div>
                  {g.description && <p className="line-clamp-2 text-xs text-muted-foreground">{g.description}</p>}
                </div>
                {can("group:delete") && <Button size="icon" variant="ghost" className="opacity-60 group-hover:opacity-100" onClick={() => remove(g)} aria-label="Supprimer"><Trash2 /></Button>}
              </div>
              <div className="mt-4 flex items-center gap-2">
                <div className="flex -space-x-2">{g.members.slice(0, 4).map((m) => <Avatar key={m.id} name={m.full_name || m.email} className="size-7 text-[10px]" />)}</div>
                <span className="text-xs text-muted-foreground">{g.members.length ? `${g.members.length} membre${g.members.length > 1 ? "s" : ""}` : "Aucun membre"}</span>
              </div>
              <div className="mt-3 flex flex-wrap gap-1">
                {g.document_type_scope === null ? <Badge tone="outline">Aucun droit supplémentaire</Badge>
                  : g.document_type_scope.map((id) => <Badge key={id} tone="blue">{id === "unclassified" ? "Non classés" : types.find((t) => t.id === id)?.name ?? "…"}</Badge>)}
              </div>
              {can("group:update") && <Button className="mt-4 self-start" size="sm" variant="outline" onClick={() => open(g)}><Pencil /> Modifier</Button>}
            </Card>))}
        </div>)}
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)} title={edit?.id ? `Groupe « ${edit.name} »` : "Nouveau groupe"} size="lg"
              footer={<><Button variant="outline" onClick={() => setEdit(null)}>Annuler</Button><Button onClick={save} disabled={!edit?.name?.trim()}>Enregistrer</Button></>}>
        {edit && (
          <div className="space-y-4">
            <Field label="Nom"><Input value={edit.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Description"><Textarea rows={2} value={edit.description ?? ""} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
            <Field label="Types de documents accessibles grâce à ce groupe" hint="Ces droits s'ajoutent à ceux des rôles. « Tous » désactive la restriction pour les membres.">
              <TypeScopePicker value={edit.document_type_scope === undefined ? [] : edit.document_type_scope} onChange={(v) => setEdit({ ...edit, document_type_scope: v })} />
            </Field>
            <Field label={`Membres (${memberIds.length})`}>
              <Input placeholder="Filtrer…" value={filter} onChange={(e) => setFilter(e.target.value)} className="mb-2" />
              <div className="max-h-56 space-y-0.5 overflow-y-auto rounded-md border p-2">
                {members.filter((m) => `${m.user.full_name} ${m.user.email}`.toLowerCase().includes(filter.toLowerCase())).map((m) => (
                  <label key={m.user.id} className="flex items-center gap-2 rounded px-2 py-1 text-sm hover:bg-muted">
                    <input type="checkbox" checked={memberIds.includes(m.user.id)} onChange={() => setMemberIds(memberIds.includes(m.user.id) ? memberIds.filter((x) => x !== m.user.id) : [...memberIds, m.user.id])} />
                    {m.user.full_name} <span className="text-xs text-muted-foreground">{m.user.email}</span>
                  </label>))}
              </div>
            </Field>
          </div>)}
      </Dialog>
    </div>
  );
}

/** Seeded groups use technical codes ("hr_confidential"); show them as readable names. */
function prettyName(n: string) {
  if (!/^[a-z0-9_]+$/.test(n)) return n;
  const t = n.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}
