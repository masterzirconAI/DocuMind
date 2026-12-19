import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { AlertTriangle, FolderKanban, ListChecks, Plus, Users } from "lucide-react";
import { api } from "@/api/client";
import { useCan } from "@/stores/session";
import { Badge, Button, Card, EmptyState, Field, Input, PageHeader, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { cn, formatDate } from "@/utils/format";
import { type CapacityRow, HEALTH, METHODOLOGY, type Methodology, type PortfolioItem, PROJECT_STATUS, type Task, TASK_STATUS } from "@/features/projects/types";

const TABS = [
  { id: "portfolio", label: "Portefeuille", icon: FolderKanban },
  { id: "mine", label: "Mes tâches", icon: ListChecks },
  { id: "capacity", label: "Charge des ressources", icon: Users },
] as const;

export default function ProjectsPage() {
  const can = useCan();
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("portfolio");
  const [creating, setCreating] = useState(false);
  return (
    <div className="space-y-4">
      <PageHeader title="Projets" description="Portefeuille, avancement, risques et charge des équipes — analysés en continu par le chef de projet IA."
                  actions={can("project:create") && <Button onClick={() => setCreating(true)}><Plus /> Nouveau projet</Button>} />
      <div className="flex gap-1 overflow-x-auto border-b" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
                  className={cn("-mb-px flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-sm", tab === t.id ? "border-primary font-medium text-primary" : "border-transparent text-muted-foreground hover:text-foreground")}>
            <t.icon className="size-4" /> {t.label}
          </button>
        ))}
      </div>
      {tab === "portfolio" && <Portfolio onCreate={() => setCreating(true)} />}
      {tab === "mine" && <MyTasks />}
      {tab === "capacity" && <Capacity />}
      {creating && <ProjectDialog onClose={() => setCreating(false)} />}
    </div>
  );
}

function Portfolio({ onCreate }: { onCreate: () => void }) {
  const can = useCan();
  const q = useQuery({ queryKey: ["projects"], queryFn: () => api<PortfolioItem[]>("/projects") });
  if (q.isLoading) return <Skeleton className="h-40" />;
  if (!q.data?.length)
    return <EmptyState icon={FolderKanban} title="Aucun projet" description="Créez un projet Scrum, Kanban, cycle en V ou hybride pour suivre son avancement."
                       action={can("project:create") ? <Button onClick={onCreate}><Plus /> Nouveau projet</Button> : undefined} />;
  return (
    <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      {q.data.map((p) => (
        <Link key={p.id} to={`/projects/${p.id}`} className="group">
          <Card className="h-full space-y-3 p-4 transition-shadow group-hover:shadow-md">
            <div className="flex items-start gap-2">
              <span className={cn("mt-1.5 size-2.5 shrink-0 rounded-full", HEALTH[p.health].dot)} title={HEALTH[p.health].label} />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{p.name}</p>
                <p className="text-xs text-muted-foreground">{p.code} · {METHODOLOGY[p.methodology]} · {PROJECT_STATUS[p.status] ?? p.status}</p>
              </div>
              <Badge tone={p.health === "green" ? "green" : p.health === "amber" ? "amber" : "red"}>{HEALTH[p.health].label}</Badge>
            </div>
            <div>
              <div className="mb-1 flex justify-between text-xs text-muted-foreground"><span>Avancement</span><span>{p.progress_percent} %</span></div>
              <div className="h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{ width: `${p.progress_percent}%` }} /></div>
            </div>
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div><p className="text-muted-foreground">Échéance</p><p>{p.end_date ? formatDate(p.end_date) : "—"}</p></div>
              <div><p className="text-muted-foreground">Fin prévue</p><p className={cn(p.forecast_end && p.end_date && p.forecast_end > p.end_date && "text-destructive")}>{p.forecast_end ? formatDate(p.forecast_end) : "—"}</p></div>
              {p.budget.amount != null && <div className="col-span-2"><p className="text-muted-foreground">Budget</p><p>{p.budget.percent} % consommé</p></div>}
            </div>
            {p.issues.length > 0 && (
              <ul className="space-y-0.5 text-xs text-warning">{p.issues.slice(0, 3).map((i) => <li key={i} className="flex gap-1"><AlertTriangle className="mt-0.5 size-3 shrink-0" />{i}</li>)}</ul>
            )}
          </Card>
        </Link>
      ))}
    </div>
  );
}

function MyTasks() {
  const q = useQuery({ queryKey: ["projects", "my-tasks"], queryFn: () => api<Task[]>("/projects/my-tasks") });
  if (q.isLoading) return <Skeleton className="h-40" />;
  if (!q.data?.length) return <EmptyState icon={ListChecks} title="Aucune tâche ouverte" description="Les éléments qui vous sont assignés dans vos projets apparaîtront ici." />;
  return (
    <Card className="divide-y">
      {q.data.map((t) => (
        <Link key={t.id} to={`/projects/${t.project_id}?task=${t.id}`} className="flex items-center gap-3 px-4 py-2.5 text-sm hover:bg-muted/50">
          <span className="w-20 shrink-0 font-mono text-xs text-muted-foreground">{t.key}</span>
          <span className="min-w-0 flex-1 truncate">{t.title}</span>
          <Badge tone="outline">{TASK_STATUS[t.status]}</Badge>
          <span className={cn("hidden w-24 text-right text-xs sm:block", t.overdue ? "text-destructive" : "text-muted-foreground")}>{t.due_date ? formatDate(t.due_date) : ""}</span>
        </Link>
      ))}
    </Card>
  );
}

function Capacity() {
  const q = useQuery({ queryKey: ["projects", "capacity"], queryFn: () => api<CapacityRow[]>("/projects/capacity", { query: { weeks: 8 } }) });
  if (q.isLoading) return <Skeleton className="h-40" />;
  if (!q.data?.length) return <EmptyState icon={Users} title="Pas encore de charge planifiée" description="Ajoutez des affectations et des estimations aux tâches pour voir la charge par personne et par semaine." />;
  const weeks = q.data[0].weeks.map((w) => w.week);
  return (
    <Card className="overflow-x-auto p-0">
      <table className="w-full min-w-[720px] text-xs">
        <thead><tr className="border-b bg-muted/40 text-muted-foreground"><th className="px-3 py-2 text-left font-medium">Personne</th>
          {weeks.map((w) => <th key={w} className="px-2 py-2 font-medium">sem. {formatDate(w).replace(/ \d{4}$/, "")}</th>)}</tr></thead>
        <tbody>
          {q.data.map((row) => (
            <tr key={row.user_id} className="border-b last:border-0">
              <td className="px-3 py-2 font-medium">{row.name}{row.conflicts.length > 0 && <Badge tone="red" className="ml-2">conflit</Badge>}</td>
              {row.weeks.map((w) => {
                const load = Math.max(w.allocation_percent, Math.round((100 * w.planned_hours) / Math.max(w.capacity_hours, 1)));
                return (
                  <td key={w.week} className="px-1 py-1 text-center" title={`${w.allocation_percent} % affecté · ${w.planned_hours} h de travail / ${w.capacity_hours} h${w.projects.length ? " · " + w.projects.join(", ") : ""}`}>
                    <div className={cn("rounded px-1 py-1.5 tabular-nums", load === 0 ? "text-muted-foreground" : load <= 80 ? "bg-success/15" : load <= 100 ? "bg-warning/20" : "bg-destructive/20 font-semibold text-destructive")}>
                      {load ? `${load} %` : "—"}
                    </div>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="border-t px-3 py-2 text-[11px] text-muted-foreground">Charge = le plus élevé entre l'affectation planifiée (tous projets) et le travail restant estimé rapporté à la capacité hebdomadaire. Au-delà de 100 % : surcharge.</p>
    </Card>
  );
}

function ProjectDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const [form, setForm] = useState({ code: "", name: "", description: "", methodology: "scrum" as Methodology, start_date: "", end_date: "", budget_amount: "", sprint_length_days: 14 });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof form, v: string | number) => setForm((f) => ({ ...f, [k]: v }));
  const save = async () => {
    setBusy(true);
    try {
      const p = await api<{ id: string }>("/projects", { method: "POST", body: {
        code: form.code, name: form.name, description: form.description || null, methodology: form.methodology,
        start_date: form.start_date || null, end_date: form.end_date || null, budget_amount: form.budget_amount ? Number(form.budget_amount) : null,
        sprint_length_days: form.sprint_length_days } });
      toast.success("Projet créé");
      navigate(`/projects/${p.id}`);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Nouveau projet" size="lg"
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button disabled={busy || !form.name || form.code.length < 2} onClick={save}>Créer</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nom"><Input value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="Refonte du portail client" /></Field>
        <Field label="Code" hint="Préfixe des tâches (ex. CRM-12)"><Input value={form.code} onChange={(e) => set("code", e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 12))} placeholder="CRM" /></Field>
        <Field label="Méthodologie"><Select value={form.methodology} onChange={(e) => set("methodology", e.target.value)}>
          {Object.entries(METHODOLOGY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Durée des sprints (jours)"><Input type="number" min={1} max={60} value={form.sprint_length_days} onChange={(e) => set("sprint_length_days", Number(e.target.value) || 14)} /></Field>
        <Field label="Début"><Input type="date" value={form.start_date} onChange={(e) => set("start_date", e.target.value)} /></Field>
        <Field label="Échéance"><Input type="date" value={form.end_date} onChange={(e) => set("end_date", e.target.value)} /></Field>
        <Field label="Budget (€)"><Input type="number" min={0} value={form.budget_amount} onChange={(e) => set("budget_amount", e.target.value)} /></Field>
        <div className="sm:col-span-2"><Field label="Description"><Textarea rows={3} value={form.description} onChange={(e) => set("description", e.target.value)} /></Field></div>
      </div>
    </Dialog>
  );
}
