/** Delegations to Victor (standing instructions) and the processing history. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, CalendarClock, CheckCircle2, CircleAlert, Clock, FileInput, ListChecks, Pencil, Play, Plus, Trash2, Workflow } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { cn, timeAgo } from "@/utils/format";
import { useDocumentTypes } from "@/hooks/queries";
import { Badge, Button, Card, CardHeader, ChoiceCard, EmptyState, Field, Input, Select, Switch } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { confirm } from "@/components/ui/confirm";
import { PendingCard, type Pending } from "@/features/victor/shared";

interface Rule {
  id: string; name: string; trigger: "document_received" | "workflow_task" | "daily"; instruction: string; assignee: string;
  mode: "propose" | "auto"; scope: "user" | "organisation"; enabled: boolean; filters: { document_type_id?: string; source?: string };
  daily_hour: number; runs: number; last_run_at: string | null; last_error?: string | null; owner_id: string;
}
interface Agent { code: string; name: string; role: string }
interface Run {
  conversation_id: string; title: string; user: string | null; at: string; origin: "asked" | "delegation"; delegation: string | null;
  trigger: string | null; request: string; answer: string; actions: { tool: string; ok: boolean }[];
  pending: { label: string; status: Pending["status"]; message_id: string; id: string; tool: string }[];
  agents: string[]; status: "done" | "waiting" | "error"; error: string | null;
}

const TRIGGERS = [
  { value: "document_received", label: "À la réception d'un document", hint: "Après le traitement d'un document reçu (dépôt, e-mail, scanner…)", icon: FileInput },
  { value: "workflow_task", label: "Quand une tâche m'est assignée", hint: "Une tâche de workflow attend le propriétaire de la délégation", icon: ListChecks },
  { value: "daily", label: "Chaque jour", hint: "Une fois par jour, à l'heure choisie", icon: CalendarClock },
] as const;
const TRIGGER_LABEL: Record<string, string> = { document_received: "Réception", workflow_task: "Tâche", daily: "Quotidien", manual: "Essai" };
const EMPTY: Omit<Rule, "id" | "runs" | "last_run_at" | "owner_id"> = {
  name: "", trigger: "document_received", instruction: "", assignee: "victor", mode: "propose", scope: "user", enabled: true, filters: {}, daily_hour: 7,
};

export function DelegationsPanel() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["victor", "delegations"], queryFn: () => api<{ delegations: Rule[]; agents: Agent[]; can_organisation: boolean }>("/victor/delegations") });
  const types = useDocumentTypes();
  const [edit, setEdit] = useState<(typeof EMPTY & { id?: string }) | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const reload = () => { qc.invalidateQueries({ queryKey: ["victor"] }); };
  const save = async () => {
    if (!edit) return;
    setBusy("save");
    try {
      const { id, ...body } = edit;
      await api(id ? `/victor/delegations/${id}` : "/victor/delegations", { method: id ? "PUT" : "POST", body });
      toast.success(t("Délégation enregistrée"));
      setEdit(null);
      reload();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const runNow = async (r: Rule) => {
    setBusy(r.id);
    try { await api(`/victor/delegations/${r.id}/run`, { method: "POST" }); toast.success(t("Délégation exécutée — voir l'historique")); reload(); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  const rules = q.data?.delegations ?? [];
  const agentName = (code: string) => code === "victor" ? "Victor (choisit lui-même)" : q.data?.agents.find((a) => a.code === code)?.name ?? code;

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader icon={Workflow} title={t("Délégations à Victor")}
                    description={t("Confiez une tâche récurrente : Victor comprend la consigne, répartit le travail entre Lina, les agents spécialisés et l'IA documentaire, et consigne chaque exécution dans l'historique.")}
                    actions={<Button onClick={() => setEdit({ ...EMPTY })} data-testid="delegation-new"><Plus className="size-4" /> {t("Nouvelle délégation")}</Button>} />
        {rules.length === 0 ? (
          <EmptyState icon={Bot} title={t("Aucune délégation")} description={t("Exemple : « À la réception d'une facture, résume-la et ajoute le tag à-payer ».")} />
        ) : (
          <div className="divide-y divide-border/60 border-t border-border/60">
            {rules.map((r) => {
              const Icon = TRIGGERS.find((x) => x.value === r.trigger)?.icon ?? Workflow;
              return (
                <div key={r.id} className={cn("flex items-start gap-3 px-5 py-4", !r.enabled && "opacity-60")}>
                  <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary"><Icon className="size-4" /></span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2 font-medium">{r.name}
                      <Badge tone="neutral">{t(TRIGGER_LABEL[r.trigger])}</Badge>
                      {r.scope === "organisation" && <Badge tone="blue">{t("Organisation")}</Badge>}
                      <Badge tone={r.mode === "auto" ? "green" : "amber"}>{r.mode === "auto" ? t("Automatique") : t("Avec confirmation")}</Badge>
                    </div>
                    <p className="mt-0.5 line-clamp-2 text-sm text-muted-foreground">{r.instruction}</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {agentName(r.assignee)} · {r.runs} {t("exécution(s)")}{r.last_run_at && ` · ${t("dernière")} ${timeAgo(r.last_run_at)}`}
                      {r.last_error && <span className="text-destructive"> · {r.last_error}</span>}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <Button size="sm" variant="ghost" onClick={() => runNow(r)} loading={busy === r.id} aria-label={t("Essayer maintenant")}><Play className="size-4" /></Button>
                    <Button size="sm" variant="ghost" onClick={() => setEdit({ ...r })} aria-label={t("Modifier")}><Pencil className="size-4" /></Button>
                    <Button size="sm" variant="ghost" aria-label={t("Supprimer")} onClick={async () => {
                      if (await confirm(t("Supprimer cette délégation ?"))) { await api(`/victor/delegations/${r.id}`, { method: "DELETE" }); reload(); }
                    }}><Trash2 className="size-4" /></Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      <Dialog open={!!edit} onOpenChange={(o: boolean) => { if (!o) setEdit(null); }} title={edit?.id ? t("Modifier la délégation") : t("Nouvelle délégation")} size="lg">
        {edit && (
          <div className="space-y-4">
            <div className="grid gap-2 sm:grid-cols-3">
              {TRIGGERS.map((x) => (
                <ChoiceCard key={x.value} checked={edit.trigger === x.value} onChange={() => setEdit({ ...edit, trigger: x.value })} icon={x.icon} title={t(x.label)} description={t(x.hint)} />
              ))}
            </div>
            <Field label={t("Consigne pour Victor")} required hint={t("Écrivez comme à un collègue : ce qu'il faut faire, sur quoi, et le résultat attendu.")}>
              <textarea value={edit.instruction} onChange={(e) => setEdit({ ...edit, instruction: e.target.value })} rows={4} maxLength={2000}
                        placeholder={t("Résume le document, vérifie que le montant et l'échéance sont renseignés, et ajoute le tag à-payer.")}
                        className="w-full rounded-xl border bg-background px-3 py-2 text-sm focus-visible:border-primary focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/10" />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("Nom")}><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder={t("Factures reçues")} /></Field>
              <Field label={t("Confier à")}>
                <Select value={edit.assignee} onChange={(e) => setEdit({ ...edit, assignee: e.target.value })}>
                  <option value="victor">{t("Victor (choisit la bonne IA)")}</option>
                  {(q.data?.agents ?? []).map((a) => <option key={a.code} value={a.code}>{a.name} — {a.role}</option>)}
                </Select>
              </Field>
              {edit.trigger === "document_received" && (
                <>
                  <Field label={t("Type de document")} optional>
                    <Select value={edit.filters.document_type_id ?? ""} onChange={(e) => setEdit({ ...edit, filters: { ...edit.filters, document_type_id: e.target.value || undefined } })}>
                      <option value="">{t("Tous les types")}</option>
                      {(types.data ?? []).map((ty) => <option key={ty.id} value={ty.id}>{ty.name}</option>)}
                    </Select>
                  </Field>
                  <Field label={t("Provenance")} optional>
                    <Select value={edit.filters.source ?? ""} onChange={(e) => setEdit({ ...edit, filters: { ...edit.filters, source: e.target.value || undefined } })}>
                      <option value="">{t("Toutes")}</option><option value="upload">{t("Dépôts manuels")}</option>
                      <option value="email">{t("E-mails")}</option><option value="connector">{t("Scanners et connecteurs")}</option>
                    </Select>
                  </Field>
                </>
              )}
              {edit.trigger === "daily" && (
                <Field label={t("Heure")}><Input type="number" min={0} max={23} suffix="h" value={edit.daily_hour} onChange={(e) => setEdit({ ...edit, daily_hour: Number(e.target.value) })} /></Field>
              )}
              <Field label={t("Exécution")} hint={edit.mode === "auto" ? t("Tags, traitement et démarrage de workflow sont appliqués directement ; les décisions de workflow attendent toujours une personne.") : t("Victor prépare ; vous confirmez chaque modification dans l'historique.")}>
                <Select value={edit.mode} onChange={(e) => setEdit({ ...edit, mode: e.target.value as Rule["mode"] })}>
                  <option value="propose">{t("Avec confirmation")}</option><option value="auto">{t("Automatique")}</option>
                </Select>
              </Field>
              {q.data?.can_organisation && (
                <Field label={t("Portée")} hint={t("« Organisation » : s'applique à tous les documents reçus, avec vos droits.")}>
                  <Select value={edit.scope} onChange={(e) => setEdit({ ...edit, scope: e.target.value as Rule["scope"] })}>
                    <option value="user">{t("Mes documents et mes tâches")}</option><option value="organisation">{t("Toute l'organisation")}</option>
                  </Select>
                </Field>
              )}
              <Field label={t("Active")}><Switch checked={edit.enabled} onChange={(v) => setEdit({ ...edit, enabled: v })} label={t("Active")} /></Field>
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={() => setEdit(null)}>{t("Annuler")}</Button>
              <Button onClick={save} loading={busy === "save"} disabled={edit.instruction.trim().length < 5} data-testid="delegation-save">{t("Enregistrer")}</Button>
            </div>
          </div>
        )}
      </Dialog>
    </div>
  );
}

const STATUS = { done: ["Terminé", CheckCircle2, "text-emerald-600"], waiting: ["À confirmer", Clock, "text-amber-600"], error: ["Erreur", CircleAlert, "text-red-600"] } as const;

export function HistoryPanel({ admin }: { admin: boolean }) {
  const [scope, setScope] = useState<"me" | "all">("me");
  const [origin, setOrigin] = useState<"" | "asked" | "delegation">("");
  const q = useQuery({ queryKey: ["victor", "history", scope], queryFn: () => api<Run[]>(`/victor/history?scope=${scope}`) });
  const qc = useQueryClient();
  const runs = (q.data ?? []).filter((r) => !origin || r.origin === origin);
  return (
    <Card>
      <CardHeader icon={Clock} title={t("Historique des traitements")} description={t("Chaque demande et chaque délégation : ce que Victor a fait, avec quelles IA, ce qui attend votre confirmation.")}
                  actions={<div className="flex gap-2">
                    <Select value={origin} onChange={(e) => setOrigin(e.target.value as typeof origin)} className="w-44">
                      <option value="">{t("Toutes les origines")}</option><option value="asked">{t("Demandes")}</option><option value="delegation">{t("Délégations")}</option>
                    </Select>
                    {admin && <Select value={scope} onChange={(e) => setScope(e.target.value as "me" | "all")} className="w-44">
                      <option value="me">{t("Mes traitements")}</option><option value="all">{t("Toute l'organisation")}</option></Select>}
                  </div>} />
      {runs.length === 0 ? <EmptyState icon={Clock} title={t("Aucun traitement")} description={t("Les demandes à Victor et les délégations apparaîtront ici.")} /> : (
        <ol className="divide-y divide-border/60 border-t border-border/60" data-testid="victor-history">
          {runs.map((r) => {
            const [label, Icon, color] = STATUS[r.status];
            return (
              <li key={r.conversation_id} className="px-5 py-4">
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <Icon className={cn("size-4", color)} />
                  <span className="font-medium">{r.origin === "delegation" ? r.delegation : r.request.slice(0, 90)}</span>
                  <Badge tone={r.origin === "delegation" ? "blue" : "neutral"}>{r.origin === "delegation" ? `${t("Délégation")} · ${t(TRIGGER_LABEL[r.trigger ?? ""] ?? r.trigger ?? "")}` : t("Demande")}</Badge>
                  {r.agents.map((a) => <Badge key={a} tone="outline"><Bot className="size-3" /> {a}</Badge>)}
                  <span className="ml-auto text-xs text-muted-foreground">{r.user && `${r.user} · `}{timeAgo(r.at)} · {t(label)}</span>
                </div>
                {r.answer && <p className="mt-1 line-clamp-3 whitespace-pre-wrap text-sm text-muted-foreground">{r.answer}</p>}
                {r.error && <p className="mt-1 text-xs text-destructive">{r.error}</p>}
                {r.actions.length > 0 && (
                  <p className="mt-1 text-xs text-muted-foreground">{r.actions.length} {t("étape(s)")} : {r.actions.map((a) => a.tool).join(" → ")}</p>)}
                {r.pending.length > 0 && (
                  <div className="mt-2 grid gap-2 md:grid-cols-2">
                    {r.pending.map((p) => (
                      <PendingCard key={p.id} messageId={p.message_id} p={{ id: p.id, tool: p.tool, label: p.label, args: {}, status: p.status }}
                                   onChange={() => qc.invalidateQueries({ queryKey: ["victor", "history"] })} />))}
                  </div>
                )}
                <Link to={`/victor?c=${r.conversation_id}`} className="mt-2 inline-block text-xs font-medium text-primary hover:underline">{t("Ouvrir la conversation")}</Link>
              </li>
            );
          })}
        </ol>
      )}
    </Card>
  );
}
