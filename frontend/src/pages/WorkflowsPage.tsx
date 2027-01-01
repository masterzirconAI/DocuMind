import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, GitBranch, Pencil, Plus, Trash2, X, Zap, Workflow, Wand2, Sparkles } from "lucide-react";
import { StateMachineDesigner, newStateMachine, type SMDefinition } from "@/features/workflows/StateMachineDesigner";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useDocumentTypes, useMembers, useRoles } from "@/hooks/queries";
import { useCan } from "@/stores/session";
import type { AssigneeRef, Member, Role, WorkflowCondition, WorkflowDefinition, WorkflowStep } from "@/types/api";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Select, SwitchField, Textarea } from "@/components/ui/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/overlay";

type Form = {
  id?: string; name: string; description: string; is_active: boolean; reject_document: boolean;
  mode: "manual" | "on_publish"; document_type_id: string; conditions: WorkflowCondition[]; steps: WorkflowStep[]; starter_role_ids: string[];
};
const OPS: { value: WorkflowCondition["op"]; label: string }[] = [
  { value: "eq", label: "=" }, { value: "neq", label: "≠" }, { value: "gt", label: ">" }, { value: "gte", label: "≥" },
  { value: "lt", label: "<" }, { value: "lte", label: "≤" }, { value: "contains", label: "contient" },
];
const emptyStep = (): WorkflowStep => ({ name: "", assignee: { kind: "role", id: "" }, mode: "any", due_hours: 48, remind_before_hours: 8, escalate_to: null });

function AssigneePicker({ value, onChange, allowNone, roles, members }: {
  value: AssigneeRef | null; onChange: (a: AssigneeRef | null) => void; allowNone?: boolean; roles: Role[]; members: Member[];
}) {
  return (
    <div className="flex gap-2">
      <Select className="w-32" value={value?.kind ?? "none"} aria-label="Type de valideur"
              onChange={(e) => onChange(e.target.value === "none" ? null : { kind: e.target.value as "user" | "role", id: "" })}>
        {allowNone && <option value="none">Aucune</option>}
        <option value="role">Rôle</option>
        <option value="user">Personne</option>
      </Select>
      {value && (
        <Select className="flex-1" value={value.id} aria-label="Valideur" onChange={(e) => onChange({ ...value, id: e.target.value })}>
          <option value="">Choisir…</option>
          {value.kind === "role"
            ? roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)
            : members.filter((m) => m.status === "active").map((m) => <option key={m.user.id} value={m.user.id}>{m.user.full_name}</option>)}
        </Select>
      )}
    </div>
  );
}

export default function WorkflowsPage() {
  const can = useCan();
  const qc = useQueryClient();
  const { data: defs = [] } = useQuery({ queryKey: ["workflow-defs"], queryFn: () => api<WorkflowDefinition[]>("/workflows/definitions") });
  const { data: overview } = useQuery({ queryKey: ["workflow-overview"], queryFn: () => api<{ running: number; email_configured: boolean }>("/workflows/overview") });
  const { data: types = [] } = useDocumentTypes();
  const { data: roles = [] } = useRoles();
  const { data: members = [] } = useMembers();
  const [form, setForm] = useState<Form | null>(null);
  const [busy, setBusy] = useState(false);
  const [toDelete, setToDelete] = useState<WorkflowDefinition | null>(null);
  const [sm, setSm] = useState<SMDefinition | null>(null);
  const [aiWf, setAiWf] = useState<string | null>(null);
  const [aiBusy, setAiBusy] = useState(false);
  const generateWf = async () => {
    if (!aiWf) return;
    setAiBusy(true);
    try {
      const r = await api<{ valid: boolean; error?: string; draft: Partial<SMDefinition> }>("/automation/assist", { method: "POST", body: { kind: "workflow", request: aiWf } });
      if (!r.valid) { toast.error(`Proposition à compléter : ${r.error}`); return; }
      const base = newStateMachine();
      setSm({ ...base, name: r.draft.name ?? "", description: aiWf.slice(0, 500),
              states: (r.draft.states ?? []).map((st) => ({ ...base.states[0], ...st, mail_template: st.mail_template ?? null, on_hold: st.on_hold ?? false })),
              transitions: (r.draft.transitions ?? []).map((t) => ({ ...base.transitions[0], ...t, notify: t.notify ?? [], conditions: t.conditions ?? [] })) });
      setAiWf(null);
    } catch (e) { toast.error((e as Error).message); } finally { setAiBusy(false); }
  };
  const editable = can("workflow:update") || can("workflow:create");
  const type = types.find((t) => t.id === form?.document_type_id);

  const label = (a: AssigneeRef | null) => {
    if (!a) return "—";
    if (a.kind === "role") return `Rôle ${roles.find((r) => r.id === a.id)?.name ?? "?"}`;
    if (a.kind === "user") return members.find((m) => m.user.id === a.id)?.user.full_name ?? "Utilisateur";
    return "Groupe";
  };
  const open = (d?: WorkflowDefinition) => setForm(d ? {
    id: d.id, name: d.name, description: d.description ?? "", is_active: d.is_active, reject_document: d.reject_document,
    mode: d.trigger.mode, document_type_id: d.trigger.document_type_id ?? "",
    conditions: d.trigger.conditions.map((c) => ({ ...c, value: String(c.value ?? "") })), steps: d.steps, starter_role_ids: d.trigger.starter_role_ids ?? [],
  } : { name: "", description: "", is_active: true, reject_document: true, mode: "manual", document_type_id: "", conditions: [], steps: [emptyStep()], starter_role_ids: [] });

  const setStep = (i: number, patch: Partial<WorkflowStep>) => form && setForm({ ...form, steps: form.steps.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  const setCond = (i: number, patch: Partial<WorkflowCondition>) => form && setForm({ ...form, conditions: form.conditions.map((c, j) => (j === i ? { ...c, ...patch } : c)) });
  const save = async () => {
    if (!form) return;
    setBusy(true);
    try {
      const body = {
        name: form.name, description: form.description || null, is_active: form.is_active, reject_document: form.reject_document,
        trigger: { mode: form.mode, document_type_id: form.document_type_id || null, conditions: form.conditions.filter((c) => c.field), starter_role_ids: form.starter_role_ids },
        steps: form.steps.map((s, i) => ({ ...s, name: s.name || `Étape ${i + 1}`, escalate_to: s.escalate_to?.id ? s.escalate_to : null })),
      };
      await api(form.id ? `/workflows/definitions/${form.id}` : "/workflows/definitions", { method: form.id ? "PUT" : "POST", body });
      toast.success("Circuit enregistré");
      setForm(null);
      qc.invalidateQueries({ queryKey: ["workflow-defs"] });
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!toDelete) return;
    const r = await api<{ message: string }>(`/workflows/definitions/${toDelete.id}`, { method: "DELETE" });
    toast.success(r.message.includes("deactivated") ? "Circuit désactivé (des instances sont en cours)" : "Circuit supprimé");
    setToDelete(null);
    qc.invalidateQueries({ queryKey: ["workflow-defs"] });
  };

  return (
    <div>
      <PageHeader title="Workflows" description="Circuits de validation : qui approuve quoi, dans quel ordre et avant quand."
                  actions={can("workflow:create") && <>
                    <Button variant="outline" onClick={() => setAiWf("")}><Wand2 /> Décrire un workflow à l'IA</Button>
                    <Button variant="outline" onClick={() => setSm(newStateMachine())}><Workflow /> Workflow à états</Button>
                    <Button onClick={() => open()}><Plus /> Circuit d'approbation</Button></>} />
      {overview && !overview.email_configured && (
        <p className="mb-4 rounded-lg border bg-muted/40 px-4 py-2 text-xs text-muted-foreground">
          E-mail non configuré (SMTP) : les participants sont prévenus par les notifications de l'application uniquement.
        </p>
      )}
      {defs.length === 0 ? (
        <Card><EmptyState icon={GitBranch} title="Aucun circuit" description="Créez un circuit, par exemple : facture > 5 000 € → manager puis DAF."
                          action={can("workflow:create") ? <Button onClick={() => open()}><Plus /> Nouveau circuit</Button> : undefined} /></Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {defs.map((d) => (
            <Card key={d.id} className="p-5">
              <div className="flex items-start gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="font-semibold">{d.name}</h3>
                    {!d.is_active && <Badge>inactif</Badge>}
                    {d.trigger.mode === "on_publish" ? <Badge tone="blue"><Zap className="size-3" /> automatique</Badge> : <Badge tone="outline">manuel</Badge>}
                    {d.running_instances > 0 && <Badge tone="amber">{d.running_instances} en cours</Badge>}
                  </div>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {d.trigger.document_type_id ? types.find((t) => t.id === d.trigger.document_type_id)?.name : "Tous types"}
                    {d.trigger.conditions.length > 0 && ` · si ${d.trigger.conditions.map((c) => `${c.field} ${OPS.find((o) => o.value === c.op)?.label} ${c.value}`).join(" et ")}`}
                    {` · v${d.version}`}
                  </p>
                </div>
                {editable && (
                  <div className="flex gap-1">
                    <Button size="icon" variant="ghost" aria-label="Modifier" onClick={() => d.kind === "state_machine" ? setSm(d as unknown as SMDefinition) : open(d)}><Pencil /></Button>
                    {can("workflow:delete") && <Button size="icon" variant="ghost" aria-label="Supprimer" onClick={() => setToDelete(d)}><Trash2 className="text-destructive" /></Button>}
                  </div>
                )}
              </div>
              <ol className="mt-4 space-y-1.5">
                {d.steps.map((s, i) => (
                  <li key={i} className="flex items-center gap-2 text-sm">
                    <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[11px] font-semibold text-primary">{i + 1}</span>
                    <span className="font-medium">{s.name}</span>
                    <span className="truncate text-xs text-muted-foreground">
                      {label(s.assignee)}{s.mode === "all" ? " (tous)" : ""}{s.due_hours ? ` · ${s.due_hours} h` : ""}{s.escalate_to ? ` · escalade : ${label(s.escalate_to)}` : ""}
                    </span>
                  </li>
                ))}
              </ol>
            </Card>
          ))}
        </div>
      )}

      <Dialog open={!!form} onOpenChange={(o) => !o && setForm(null)} title={form?.id ? "Modifier le circuit" : "Nouveau circuit"} size="lg"
              footer={<><Button variant="outline" onClick={() => setForm(null)}>Annuler</Button>
                <Button loading={busy} disabled={!form?.name || form.steps.some((s) => !s.assignee.id)} onClick={save}>Enregistrer</Button></>}>
        {form && (
          <div className="space-y-5">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Nom"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="ex. Factures > 5 000 €" /></Field>
              <Field label="Déclenchement">
                <Select value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value as Form["mode"] })}>
                  <option value="manual">Manuel (lancé depuis un document)</option>
                  <option value="on_publish">Automatique à la publication</option>
                </Select>
              </Field>
              <Field label="Type documentaire">
                <Select value={form.document_type_id} onChange={(e) => setForm({ ...form, document_type_id: e.target.value, conditions: [] })}>
                  <option value="">Tous les types</option>
                  {types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </Select>
              </Field>
              <Field label="Description"><Textarea rows={1} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
            </div>
            <div data-testid="wf-starters">
              <h4 className="mb-1 text-sm font-medium">Qui peut lancer ce circuit à la main ?</h4>
              <p className="mb-2 text-xs text-muted-foreground">Aucun rôle coché : toute personne pouvant modifier le document. Proposé après l'import aux seuls rôles cochés.</p>
              <div className="flex flex-wrap gap-1.5">
                {roles.map((r) => {
                  const on = form.starter_role_ids.includes(r.id);
                  return (
                    <button key={r.id} type="button" aria-pressed={on}
                            onClick={() => setForm({ ...form, starter_role_ids: on ? form.starter_role_ids.filter((x) => x !== r.id) : [...form.starter_role_ids, r.id] })}
                            className={on ? "rounded-full border border-primary bg-primary/10 px-3 py-1 text-xs font-medium text-primary" : "rounded-full border px-3 py-1 text-xs text-muted-foreground hover:border-primary/40"}>
                      {r.name}
                    </button>
                  );
                })}
              </div>
            </div>

            {form.mode === "on_publish" && (
              <div>
                <h4 className="mb-2 text-sm font-medium">Conditions (toutes doivent être vraies)</h4>
                {!type && <p className="text-xs text-muted-foreground">Choisissez un type documentaire pour poser des conditions sur ses métadonnées.</p>}
                {type && form.conditions.map((c, i) => (
                  <div key={i} className="mb-2 flex gap-2">
                    <Select className="flex-1" value={c.field} onChange={(e) => setCond(i, { field: e.target.value })}>
                      <option value="">Champ…</option>
                      {type.fields.map((f) => <option key={f.technical_name} value={f.technical_name}>{f.display_name}</option>)}
                    </Select>
                    <Select className="w-28" value={c.op} onChange={(e) => setCond(i, { op: e.target.value as WorkflowCondition["op"] })}>
                      {OPS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </Select>
                    <Input className="w-36" value={c.value} onChange={(e) => setCond(i, { value: e.target.value })} />
                    <Button variant="ghost" size="icon" aria-label="Retirer" onClick={() => setForm({ ...form, conditions: form.conditions.filter((_, j) => j !== i) })}><X /></Button>
                  </div>
                ))}
                {type && <Button variant="outline" size="sm" onClick={() => setForm({ ...form, conditions: [...form.conditions, { field: "", op: "gt", value: "" }] })}><Plus /> Condition</Button>}
              </div>
            )}

            <div>
              <h4 className="mb-2 text-sm font-medium">Étapes</h4>
              <div className="space-y-2">
                {form.steps.map((s, i) => (
                  <div key={i}>
                    {i > 0 && <ArrowDown className="mx-auto mb-2 size-4 text-muted-foreground" />}
                    <div className="space-y-3 rounded-lg border p-3">
                      <div className="flex items-center gap-2">
                        <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">{i + 1}</span>
                        <Input className="flex-1" placeholder={`Étape ${i + 1} (ex. Validation manager)`} value={s.name} onChange={(e) => setStep(i, { name: e.target.value })} />
                        {form.steps.length > 1 && <Button variant="ghost" size="icon" aria-label="Retirer l'étape" onClick={() => setForm({ ...form, steps: form.steps.filter((_, j) => j !== i) })}><Trash2 /></Button>}
                      </div>
                      <div className="grid gap-3 sm:grid-cols-2">
                        <Field label="Valideur"><AssigneePicker roles={roles} members={members} value={s.assignee} onChange={(a) => a && setStep(i, { assignee: a })} /></Field>
                        <Field label="Décision">
                          <Select value={s.mode} onChange={(e) => setStep(i, { mode: e.target.value as "any" | "all" })}>
                            <option value="any">Un seul valideur suffit</option>
                            <option value="all">Tous doivent approuver</option>
                          </Select>
                        </Field>
                        <Field label="Délai (heures)"><Input type="number" min={1} value={s.due_hours ?? ""} onChange={(e) => setStep(i, { due_hours: e.target.value ? Number(e.target.value) : null })} /></Field>
                        <Field label="Rappel avant échéance (h)"><Input type="number" min={1} value={s.remind_before_hours ?? ""} onChange={(e) => setStep(i, { remind_before_hours: e.target.value ? Number(e.target.value) : null })} /></Field>
                        <div className="sm:col-span-2">
                          <Field label="Escalade si en retard"><AssigneePicker roles={roles} members={members} allowNone value={s.escalate_to} onChange={(a) => setStep(i, { escalate_to: a })} /></Field>
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
              <Button className="mt-3" variant="outline" size="sm" onClick={() => setForm({ ...form, steps: [...form.steps, emptyStep()] })}><Plus /> Étape</Button>
            </div>
            <div className="flex flex-wrap gap-6">
              <SwitchField checked={form.reject_document} onChange={(v) => setForm({ ...form, reject_document: v })} label="Un refus rejette le document" />
              <SwitchField checked={form.is_active} onChange={(v) => setForm({ ...form, is_active: v })} label="Actif" />
            </div>
          </div>
        )}
      </Dialog>
      <ConfirmDialog open={!!toDelete} onOpenChange={(o) => !o && setToDelete(null)} title="Supprimer ce circuit ?"
                     description="L'historique des documents déjà traités est conservé." destructive onConfirm={remove} confirmLabel="Supprimer" />
      <Dialog open={aiWf !== null} onOpenChange={(o) => !o && setAiWf(null)} title="Décrire un workflow"
              footer={<><Button variant="outline" onClick={() => setAiWf(null)}>Annuler</Button><Button onClick={generateWf} disabled={aiBusy || (aiWf ?? "").trim().length < 5}>{aiBusy ? <Sparkles className="animate-pulse" /> : <Wand2 />} Proposer le workflow</Button></>}>
        <div className="space-y-2">
          <p className="text-sm text-muted-foreground">Décrivez les étapes, qui intervient et les issues possibles. L'IA dessine un workflow à états que vous ajustez dans l'éditeur avant de l'enregistrer.</p>
          <Textarea rows={5} value={aiWf ?? ""} onChange={(e) => setAiWf(e.target.value)} placeholder="Ex. : une facture reçue est vérifiée par la comptabilité, puis validée par le manager au-delà de 5 000 €, et enfin payée ; la comptabilité peut la rejeter ou la mettre en attente." />
        </div>
      </Dialog>
      {sm && <StateMachineDesigner initial={sm} onClose={() => setSm(null)} onSaved={() => { setSm(null); qc.invalidateQueries({ queryKey: ["workflow-defs"] }); }} />}
    </div>
  );
}
