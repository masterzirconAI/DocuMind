import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Sparkles, Trash2, Wand2, Zap } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { useDocumentTypes, useFolders, useObjectTypes } from "@/hooks/queries";
import { formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, PageHeader, Select, SwitchField, Textarea } from "@/components/ui/primitives";
import { ScriptEditor } from "@/features/automation/ScriptEditor";
import { Dialog } from "@/components/ui/overlay";
import { AudiencePicker, type Audience } from "@/features/AudiencePicker";
import { confirm } from "@/components/ui/confirm";

type Action = { type: string; tag?: string; folder_id?: string; field?: string; value?: unknown; only_if_empty?: boolean; to?: Audience; message?: string; definition_id?: string; prompt?: string; output?: string; script?: string };
type Cond = { field: string; op: string; value: unknown };
type Rule = { id?: string; name: string; event: string; conditions: { document_type_id?: string; folder_id?: string; tag?: string; object_type_id?: string; conditions?: Cond[] };
              actions: Action[]; is_active: boolean; position: number; run_count?: number; last_run_at?: string | null };
type FollowUp = { enabled: boolean; rejected_days: number; on_hold_days: number; repeat_days: number; max_reminders: number; notify: string[]; escalate_to_admins: boolean };
const OPS = { eq: "=", neq: "≠", gt: ">", gte: "≥", lt: "<", lte: "≤", contains: "contient" };

export default function AutomationPage() {
  const qc = useQueryClient();
  const { data: cat } = useQuery({ queryKey: ["rules-catalogue"], queryFn: () => api<{ events: Record<string, string>; actions: Record<string, string> }>("/automation/catalogue") });
  const { data: rules = [] } = useQuery({ queryKey: ["rules"], queryFn: () => api<Rule[]>("/automation/rules") });
  const { data: workflows = [] } = useQuery({ queryKey: ["wf-defs"], queryFn: () => api<{ id: string; name: string }[]>("/workflows/definitions") });
  const { data: followUp } = useQuery({ queryKey: ["follow-up-rule"], queryFn: () => api<FollowUp>("/documents/follow-up-rule") });
  const { data: types = [] } = useDocumentTypes();
  const { data: objectTypes = [] } = useObjectTypes();
  const { data: folders = [] } = useFolders();
  const [edit, setEdit] = useState<Rule | null>(null);
  const [fu, setFu] = useState<FollowUp | null>(null);
  const [runs, setRuns] = useState<{ rule: Rule; items: { status: string; event: string; detail: unknown; created_at: string }[] } | null>(null);

  const save = () => edit && act(() => api(edit.id ? `/automation/rules/${edit.id}` : "/automation/rules", { method: edit.id ? "PUT" : "POST", body: edit }),
                                 { ok: "Règle enregistrée", qc, keys: [["rules"]] }).then((r) => r && setEdit(null));
  const remove = async (r: Rule) => (await confirm(`Supprimer « ${r.name} » ?`)) && act(() => api(`/automation/rules/${r.id}`, { method: "DELETE" }), { ok: "Règle supprimée", qc, keys: [["rules"]] });
  const toggle = (r: Rule) => act(() => api(`/automation/rules/${r.id}`, { method: "PUT", body: { ...r, is_active: !r.is_active } }), { qc, keys: [["rules"]] });
  const saveFu = () => fu && act(() => api("/documents/follow-up-rule", { method: "PUT", body: fu }), { ok: "Règle de relance enregistrée", qc, keys: [["follow-up-rule"]] }).then(() => setFu(null));
  const setAction = (i: number, patch: Partial<Action>) => edit && setEdit({ ...edit, actions: edit.actions.map((a, j) => (j === i ? { ...a, ...patch } : a)) });
  const conds = edit?.conditions.conditions ?? [];
  const [ask, setAsk] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const generate = async () => {
    if (!ask) return;
    setAsking(true);
    try {
      const r = await api<{ valid: boolean; error?: string; draft: Rule }>("/automation/assist", { method: "POST", body: { kind: "rule", request: ask } });
      if (!r.valid) { toast.error(`Proposition incomplète : ${r.error}. Reformulez ou complétez-la à la main.`); }
      const d = r.draft;
      setEdit({ name: d.name ?? ask.slice(0, 60), event: d.event ?? "document.created", conditions: d.conditions ?? { conditions: [] }, actions: d.actions?.length ? d.actions : [{ type: "add_tag", tag: "" }], is_active: true, position: 0 });
      setAsk(null);
    } catch (e) { toast.error((e as Error).message); } finally { setAsking(false); }
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Événements & règles" description="Gestionnaires d'événements : à la création, modification, ouverture, suppression… appliquez automatiquement des actions selon vos règles."
                  actions={<><Button variant="outline" onClick={() => setAsk("")}><Wand2 /> Décrire une règle à l'IA</Button><Button onClick={() => setEdit({ name: "", event: "document.created", conditions: { conditions: [] }, actions: [{ type: "add_tag", tag: "" }], is_active: true, position: 0 })}><Plus /> Nouvelle règle</Button></>} />
      <Card>
        <CardHeader title="Relance des documents refusés ou en attente" description="Pour ne jamais oublier un document bloqué : relances automatiques puis escalade aux administrateurs."
                    actions={followUp && <Button size="sm" variant="outline" onClick={() => setFu(followUp)}>Paramétrer</Button>} />
        {followUp && <p className="px-5 py-3 text-sm text-muted-foreground">{followUp.enabled
          ? `Première relance ${followUp.rejected_days} j après un refus, ${followUp.on_hold_days} j après une mise en attente, puis tous les ${followUp.repeat_days} j (max ${followUp.max_reminders})${followUp.escalate_to_admins ? ", la dernière aux administrateurs" : ""}.`
          : "Relances désactivées."}</p>}
      </Card>
      {rules.length === 0 ? <Card><EmptyState icon={Zap} title="Aucune règle" description="Ex. : à la création d'une facture de plus de 10 000 €, ajouter le tag « contrôle » et lancer le circuit DAF." /></Card> : (
        <Card className="divide-y">{rules.map((r) => (
          <div key={r.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
            <SwitchField checked={r.is_active} onChange={() => toggle(r)} label="" />
            <div className="min-w-0 flex-1"><div className="font-medium">{r.name}</div>
              <div className="text-xs text-muted-foreground">{cat?.events[r.event] ?? r.event} → {r.actions.map((a) => cat?.actions[a.type] ?? a.type).join(", ")}
                {" · "}{r.run_count ?? 0} exécution(s){r.last_run_at ? ` · dernière ${timeAgo(r.last_run_at)}` : ""}</div></div>
            <Button size="sm" variant="ghost" onClick={async () => setRuns({ rule: r, items: await api(`/automation/rules/${r.id}/runs`) })}>Historique</Button>
            <Button size="sm" variant="outline" onClick={() => setEdit(r)}>Modifier</Button>
            <Button size="icon" variant="ghost" onClick={() => remove(r)} aria-label="Supprimer"><Trash2 /></Button>
          </div>))}</Card>)}

      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)} title={edit?.id ? "Modifier la règle" : "Nouvelle règle"} size="xl"
              footer={<><Button variant="outline" onClick={() => setEdit(null)}>Annuler</Button><Button onClick={save} disabled={!edit?.name.trim() || !edit?.actions.length}>Enregistrer</Button></>}>
        {edit && (
          <div className="space-y-5">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Nom"><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
              <Field label="Quand"><Select value={edit.event} onChange={(e) => {
                const ev = e.target.value;
                const obj = ev.startsWith("object.");
                setEdit({ ...edit, event: ev, conditions: obj ? { conditions: edit.conditions.conditions } : { ...edit.conditions, object_type_id: undefined },
                          actions: obj ? edit.actions.map((a) => (["notify", "set_metadata"].includes(a.type) ? a : { type: "notify" })) : edit.actions });
              }}>
                {Object.entries(cat?.events ?? {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
            </div>
            <div className="rounded-lg border p-4">
              <div className="mb-3 text-sm font-semibold">Si (toutes les conditions)</div>
              {edit.event.startsWith("object.") ? (
              <div className="grid gap-3 sm:grid-cols-3">
                <Select value={edit.conditions.object_type_id ?? ""} onChange={(e) => setEdit({ ...edit, conditions: { ...edit.conditions, object_type_id: e.target.value || undefined } })}>
                  <option value="">Toute classe de référence</option>{objectTypes.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select>
              </div>
              ) : (
              <div className="grid gap-3 sm:grid-cols-3">
                <Select value={edit.conditions.document_type_id ?? ""} onChange={(e) => setEdit({ ...edit, conditions: { ...edit.conditions, document_type_id: e.target.value || undefined } })}>
                  <option value="">Tout type</option>{types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</Select>
                <Select value={edit.conditions.folder_id ?? ""} onChange={(e) => setEdit({ ...edit, conditions: { ...edit.conditions, folder_id: e.target.value || undefined } })}>
                  <option value="">Tout dossier</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</Select>
                <Input placeholder="Avec le tag…" value={edit.conditions.tag ?? ""} onChange={(e) => setEdit({ ...edit, conditions: { ...edit.conditions, tag: e.target.value || undefined } })} />
              </div>
              )}
              {conds.map((c, i) => (
                <div key={i} className="mt-2 flex gap-2">
                  <Input placeholder={edit.event.startsWith("object.") ? "attribut (nom technique)" : "métadonnée (nom technique)"} value={c.field} onChange={(e) => setEdit({ ...edit, conditions: { ...edit.conditions, conditions: conds.map((x, j) => j === i ? { ...x, field: e.target.value } : x) } })} />
                  <Select className="w-32" value={c.op} onChange={(e) => setEdit({ ...edit, conditions: { ...edit.conditions, conditions: conds.map((x, j) => j === i ? { ...x, op: e.target.value } : x) } })}>
                    {Object.entries(OPS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
                  <Input placeholder="valeur" value={String(c.value ?? "")} onChange={(e) => setEdit({ ...edit, conditions: { ...edit.conditions, conditions: conds.map((x, j) => j === i ? { ...x, value: e.target.value } : x) } })} />
                  <Button size="icon" variant="ghost" onClick={() => setEdit({ ...edit, conditions: { ...edit.conditions, conditions: conds.filter((_, j) => j !== i) } })}><Trash2 /></Button>
                </div>))}
              <Button className="mt-2" size="sm" variant="ghost" onClick={() => setEdit({ ...edit, conditions: { ...edit.conditions, conditions: [...conds, { field: "", op: "eq", value: "" }] } })}><Plus /> Condition sur une métadonnée</Button>
            </div>
            <div className="rounded-lg border p-4">
              <div className="mb-3 text-sm font-semibold">Alors</div>
              {edit.actions.map((a, i) => (
                <div key={i} className="mb-3 flex flex-wrap items-start gap-2 border-b pb-3 last:border-0">
                  <Select className="w-56" value={a.type} onChange={(e) => setAction(i, { type: e.target.value })}>
                    {Object.entries(cat?.actions ?? {}).filter(([k]) => !edit.event.startsWith("object.") || ["notify", "set_metadata"].includes(k)).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
                  <div className="min-w-[240px] flex-1">
                    {(a.type === "add_tag" || a.type === "remove_tag") && <Input placeholder="tag" value={a.tag ?? ""} onChange={(e) => setAction(i, { tag: e.target.value })} />}
                    {a.type === "move_to_folder" && <Select value={a.folder_id ?? ""} onChange={(e) => setAction(i, { folder_id: e.target.value })}><option value="">Dossier…</option>{folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}</Select>}
                    {a.type === "set_metadata" && <div className="flex gap-2"><Input placeholder="nom technique" value={a.field ?? ""} onChange={(e) => setAction(i, { field: e.target.value })} /><Input placeholder="valeur" value={String(a.value ?? "")} onChange={(e) => setAction(i, { value: e.target.value })} /></div>}
                    {a.type === "start_workflow" && <Select value={a.definition_id ?? ""} onChange={(e) => setAction(i, { definition_id: e.target.value })}><option value="">Circuit…</option>{workflows.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</Select>}
                    {a.type === "ai_prompt" && <div className="space-y-2">
                      <Textarea rows={3} placeholder="Consigne pour l'IA, ex. : « Résume le document en 3 lignes » ou « Déduis le service concerné et le niveau d'urgence »" value={a.prompt ?? ""} onChange={(e) => setAction(i, { prompt: e.target.value })} />
                      <div className="flex flex-wrap items-center gap-3 text-xs"><span className="text-muted-foreground">Résultat :</span>
                        <Select className="h-8 w-60" value={a.output ?? "note"} onChange={(e) => setAction(i, { output: e.target.value })}>
                          <option value="note">Note sur le document</option><option value="metadata">Remplir des métadonnées</option><option value="tags">Ajouter des tags</option></Select>
                        {a.output === "metadata" && <label className="flex items-center gap-1"><input type="checkbox" checked={a.only_if_empty ?? true} onChange={(e) => setAction(i, { only_if_empty: e.target.checked })} /> Seulement les champs vides</label>}</div></div>}
                    {a.type === "script" && <ScriptEditor value={a.script ?? ""} onChange={(v) => setAction(i, { script: v })} />}
                    {a.type === "notify" && <div className="space-y-2"><AudiencePicker value={a.to ? [a.to] : []} onChange={(v) => setAction(i, { to: v[v.length - 1] })} />
                      <Input placeholder="Message" value={a.message ?? ""} onChange={(e) => setAction(i, { message: e.target.value })} /></div>}
                  </div>
                  <Button size="icon" variant="ghost" onClick={() => setEdit({ ...edit, actions: edit.actions.filter((_, j) => j !== i) })}><Trash2 /></Button>
                </div>))}
              <Button size="sm" variant="ghost" onClick={() => setEdit({ ...edit, actions: [...edit.actions, { type: "add_tag", tag: "" }] })}><Plus /> Action</Button>
            </div>
          </div>)}
      </Dialog>

      <Dialog open={ask !== null} onOpenChange={(o) => !o && setAsk(null)} title="Décrire une règle"
              footer={<><Button variant="outline" onClick={() => setAsk(null)}>Annuler</Button><Button onClick={generate} disabled={asking || (ask ?? "").trim().length < 5}>{asking ? <Sparkles className="animate-pulse" /> : <Wand2 />} Proposer la règle</Button></>}>
        <div className="space-y-2">
          <p className="text-sm text-muted-foreground">Écrivez la règle en français, ou collez du code (C#, pseudo-code). L'IA propose une règle que vous relisez avant de l'enregistrer ; rien n'est appliqué sans votre validation.</p>
          <Textarea rows={5} value={ask ?? ""} onChange={(e) => setAsk(e.target.value)} placeholder="Ex. : quand une facture est créée avec un montant TTC supérieur à 10 000 €, ajouter le tag « contrôle », prévenir le rôle Comptabilité et lancer le circuit de validation DAF." />
        </div>
      </Dialog>

      <Dialog open={!!fu} onOpenChange={(o) => !o && setFu(null)} title="Règle de relance"
              footer={<><Button variant="outline" onClick={() => setFu(null)}>Annuler</Button><Button onClick={saveFu}>Enregistrer</Button></>}>
        {fu && (
          <div className="space-y-3">
            <SwitchField checked={fu.enabled} onChange={(v) => setFu({ ...fu, enabled: v })} label="Relances actives" />
            <div className="grid grid-cols-2 gap-3">
              <Field label="1re relance après un refus (jours)"><Input type="number" min={1} value={fu.rejected_days} onChange={(e) => setFu({ ...fu, rejected_days: Number(e.target.value) })} /></Field>
              <Field label="1re relance après une mise en attente (jours)"><Input type="number" min={1} value={fu.on_hold_days} onChange={(e) => setFu({ ...fu, on_hold_days: Number(e.target.value) })} /></Field>
              <Field label="Puis tous les (jours)"><Input type="number" min={0} value={fu.repeat_days} onChange={(e) => setFu({ ...fu, repeat_days: Number(e.target.value) })} /></Field>
              <Field label="Nombre maximum de relances"><Input type="number" min={1} value={fu.max_reminders} onChange={(e) => setFu({ ...fu, max_reminders: Number(e.target.value) })} /></Field>
            </div>
            <SwitchField checked={fu.notify.includes("owner")} onChange={(v) => setFu({ ...fu, notify: v ? [...fu.notify, "owner"] : fu.notify.filter((x) => x !== "owner") })} label="Relancer le propriétaire du document" />
            <SwitchField checked={fu.notify.includes("reason_author")} onChange={(v) => setFu({ ...fu, notify: v ? [...fu.notify, "reason_author"] : fu.notify.filter((x) => x !== "reason_author") })} label="Relancer la personne qui a refusé / mis en attente" />
            <SwitchField checked={fu.escalate_to_admins} onChange={(v) => setFu({ ...fu, escalate_to_admins: v })} label="Dernière relance aux administrateurs" />
          </div>)}
      </Dialog>

      <Dialog open={!!runs} onOpenChange={(o) => !o && setRuns(null)} title={`Historique — ${runs?.rule.name ?? ""}`} size="lg">
        <ul className="divide-y text-sm">{(runs?.items ?? []).map((x, i) => (
          <li key={i} className="flex justify-between gap-3 py-2"><span><Badge tone={x.status === "ok" ? "green" : "red"}>{x.status}</Badge> {x.event}</span>
            <span className="text-xs text-muted-foreground">{formatDateTime(x.created_at)}</span></li>))}
          {!runs?.items.length && <li className="py-6 text-center text-muted-foreground">Jamais exécutée.</li>}</ul>
      </Dialog>
    </div>
  );
}
