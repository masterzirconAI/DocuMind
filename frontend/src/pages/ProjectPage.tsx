import { LaunchVictor } from "@/features/victor/LaunchVictor";
import { Fragment, useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, ArrowLeft, Bot, CalendarClock, CheckCircle2, Flag, GitBranch, Play, Plus, ShieldAlert, Square, Trash2, Users } from "lucide-react";
import { api } from "@/api/client";
import { act } from "@/lib/act";
import { Badge, Button, Card, CardHeader, EmptyState, Field, Input, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/overlay";
import { cn, formatDate } from "@/utils/format";
import {
  type Analysis, HEALTH, METHODOLOGY, type Milestone, PRIORITY, type ProjectDetail, PROJECT_STATUS, type Risk, type Sprint,
  type Task, TASK_KIND, TASK_STATUS, type TaskKind, type TaskStatus,
} from "@/features/projects/types";

const TABS = [
  { id: "overview", label: "Vue d'ensemble" }, { id: "board", label: "Tableau" }, { id: "backlog", label: "Backlog & sprints" },
  { id: "planning", label: "Planning" }, { id: "risks", label: "Risques" }, { id: "team", label: "Équipe" },
] as const;
type Tab = (typeof TABS)[number]["id"];
const BOARD: TaskStatus[] = ["todo", "in_progress", "review", "blocked", "done"];

export default function ProjectPage() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab) || "overview";
  const qc = useQueryClient();
  const project = useQuery({ queryKey: ["project", id], queryFn: () => api<ProjectDetail>(`/projects/${id}`) });
  const tasks = useQuery({ queryKey: ["project", id, "tasks"], queryFn: () => api<Task[]>(`/projects/${id}/tasks`) });
  const sprints = useQuery({ queryKey: ["project", id, "sprints"], queryFn: () => api<Sprint[]>(`/projects/${id}/sprints`) });
  const [editing, setEditing] = useState<Partial<Task> | null>(null);
  useEffect(() => {
    const tid = params.get("task");
    if (tid && tasks.data) { const t = tasks.data.find((x) => x.id === tid); if (t) setEditing(t); }
  }, [params, tasks.data]);
  const refresh = () => qc.invalidateQueries({ queryKey: ["project", id] });
  if (project.isLoading) return <Skeleton className="h-64" />;
  if (project.error || !project.data) return <EmptyState icon={AlertTriangle} title="Projet introuvable" description="Il n'existe pas ou vous n'en êtes pas membre." />;
  const p = project.data;
  const canEdit = p.my_role === "manager" || p.my_role === "member";
  const isManager = p.my_role === "manager";
  const go = (t: Tab) => { const n = new URLSearchParams(params); n.set("tab", t); n.delete("task"); setParams(n, { replace: true }); };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/projects" className="rounded-md p-2 hover:bg-muted" aria-label="Retour aux projets"><ArrowLeft className="size-4" /></Link>
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-lg font-semibold">{p.name}</h1>
          <p className="text-xs text-muted-foreground">{p.code} · {METHODOLOGY[p.methodology]} · {PROJECT_STATUS[p.status]} · responsable {p.owner_name}</p>
        </div>
        <LaunchVictor compact context={{ module: "Projets", label: `${p.code} · ${p.name}`, entity_type: "project", entity_id: p.code }} />
        <Link to={`/agents?agent=project_manager&project=${p.code}`}><Button variant="outline" size="sm"><Bot /> Chef de projet IA</Button></Link>
        {canEdit && <Button size="sm" onClick={() => setEditing({ kind: p.methodology === "kanban" ? "task" : "story", status: "backlog", priority: 3 })}><Plus /> Nouvel élément</Button>}
      </div>
      <div className="flex gap-1 overflow-x-auto border-b" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => go(t.id)}
                  className={cn("-mb-px shrink-0 border-b-2 px-3 py-2 text-sm", tab === t.id ? "border-primary font-medium text-primary" : "border-transparent text-muted-foreground hover:text-foreground")}>{t.label}</button>
        ))}
      </div>
      {tab === "overview" && <Overview project={p} sprints={sprints.data ?? []} />}
      {tab === "board" && <Board project={p} tasks={tasks.data ?? []} sprints={sprints.data ?? []} canEdit={canEdit} onOpen={setEditing} onChanged={refresh} />}
      {tab === "backlog" && <Backlog project={p} tasks={tasks.data ?? []} sprints={sprints.data ?? []} canEdit={canEdit} isManager={isManager} onOpen={setEditing} onChanged={refresh} />}
      {tab === "planning" && <Planning project={p} tasks={tasks.data ?? []} sprints={sprints.data ?? []} isManager={isManager} onOpen={setEditing} />}
      {tab === "risks" && <Risks project={p} canEdit={canEdit} />}
      {tab === "team" && <Team project={p} isManager={isManager} canEdit={canEdit} />}
      {editing && <TaskDialog project={p} task={editing} tasks={tasks.data ?? []} sprints={sprints.data ?? []} canEdit={canEdit}
                              onClose={() => { setEditing(null); if (params.get("task")) { const n = new URLSearchParams(params); n.delete("task"); setParams(n, { replace: true }); } }}
                              onSaved={() => { refresh(); qc.invalidateQueries({ queryKey: ["projects"] }); }} />}
    </div>
  );
}

// ---------------------------------------------------------------- overview
function Overview({ project, sprints }: { project: ProjectDetail; sprints: Sprint[] }) {
  const a = useQuery({ queryKey: ["project", project.id, "analysis"], queryFn: () => api<Analysis>(`/projects/${project.id}/analysis`) });
  const active = sprints.find((s) => s.status === "active");
  const burn = useQuery({ queryKey: ["project", project.id, "burndown", active?.id], enabled: !!active,
                          queryFn: () => api<{ day: string; ideal: number; remaining: number | null }[]>(`/projects/${project.id}/sprints/${active!.id}/burndown`) });
  if (a.isLoading || !a.data) return <Skeleton className="h-64" />;
  const d = a.data;
  const kpi = [
    { label: "Avancement", value: `${d.progress_percent} %` },
    { label: "Éléments ouverts", value: d.counts.open },
    { label: "En retard", value: d.counts.overdue, alert: d.counts.overdue > 0 },
    { label: "Bloqués", value: d.counts.blocked, alert: d.counts.blocked > 0 },
    { label: "Vélocité moyenne", value: d.average_velocity ?? "—" },
    { label: "Budget consommé", value: d.budget.percent != null ? `${d.budget.percent} %` : "—", alert: (d.budget.percent ?? 0) > 100 },
  ];
  return (
    <div className="space-y-4">
      <Card className="flex flex-wrap items-center gap-3 p-4">
        <span className={cn("size-3 rounded-full", HEALTH[d.health].dot)} />
        <span className="font-medium">{HEALTH[d.health].label}</span>
        {d.issues.length ? <span className="text-sm text-muted-foreground">— {d.issues.join(" · ")}</span> : <span className="text-sm text-muted-foreground">— aucun signal d'alerte</span>}
        {d.forecast_end && <span className="ml-auto text-sm">Fin prévue <strong>{formatDate(d.forecast_end)}</strong>{project.end_date && <> · échéance {formatDate(project.end_date)}</>}</span>}
      </Card>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {kpi.map((k) => <Card key={k.label} className="p-3"><p className="text-xs text-muted-foreground">{k.label}</p><p className={cn("text-xl font-semibold tabular-nums", k.alert && "text-destructive")}>{k.value}</p></Card>)}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title={active ? `Burndown — ${active.name}` : "Burndown"} description={active ? `${formatDate(active.start_date)} → ${formatDate(active.end_date)}` : "Aucun sprint actif"} />
          <div className="h-56 px-2 pb-3">
            {active && burn.data ? (
              <ResponsiveContainer><LineChart data={burn.data}><CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                <XAxis dataKey="day" tickFormatter={(v) => v.slice(5)} fontSize={11} /><YAxis fontSize={11} allowDecimals={false} /><Tooltip /><Legend />
                <Line type="monotone" dataKey="ideal" name="Idéal" stroke="#94a3b8" strokeDasharray="4 4" dot={false} />
                <Line type="monotone" dataKey="remaining" name="Restant" stroke="#2563eb" strokeWidth={2} connectNulls={false} /></LineChart></ResponsiveContainer>
            ) : <p className="pt-16 text-center text-sm text-muted-foreground">Démarrez un sprint pour suivre le burndown.</p>}
          </div>
        </Card>
        <Card>
          <CardHeader title="Vélocité" description="Points engagés et réalisés par sprint terminé" />
          <div className="h-56 px-2 pb-3">
            {d.velocity.length ? (
              <ResponsiveContainer><BarChart data={d.velocity}><CartesianGrid strokeDasharray="3 3" className="stroke-border" />
                <XAxis dataKey="sprint" fontSize={11} /><YAxis fontSize={11} allowDecimals={false} /><Tooltip /><Legend />
                <Bar dataKey="committed" name="Engagés" fill="#cbd5e1" /><Bar dataKey="completed" name="Réalisés" fill="#2563eb" /></BarChart></ResponsiveContainer>
            ) : <p className="pt-16 text-center text-sm text-muted-foreground">La vélocité apparaît après le premier sprint terminé.</p>}
          </div>
        </Card>
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <ListCard title="En retard" icon={CalendarClock} empty="Rien en retard." items={d.overdue.map((o) => `${o.task} · ${o.title} — ${o.days_late} j`)} alert />
        <ListCard title="Risques principaux" icon={ShieldAlert} empty="Aucun risque ouvert." items={d.top_risks.map((r) => `${r.title} (score ${r.score})`)} />
        <ListCard title="En attente de dépendances" icon={GitBranch} empty="Aucune." items={d.waiting_on_dependencies.map((w) => `${w.task} attend ${w.waits_for.join(", ")}`)} />
      </div>
      {d.overloaded_people.length > 0 && (
        <Card className="p-4 text-sm"><p className="mb-1 font-medium text-warning">Surcharges</p>
          {d.overloaded_people.map((o) => <p key={o.name}>{o.name} : semaines du {o.weeks.map((w) => formatDate(w)).join(", ")}</p>)}</Card>
      )}
    </div>
  );
}

function ListCard({ title, icon: Icon, items, empty, alert }: { title: string; icon: React.ComponentType<{ className?: string }>; items: string[]; empty: string; alert?: boolean }) {
  return (
    <Card className="p-4">
      <p className="mb-2 flex items-center gap-2 text-sm font-medium"><Icon className="size-4" /> {title}</p>
      {items.length ? <ul className="space-y-1 text-sm">{items.slice(0, 8).map((i) => <li key={i} className={cn(alert && "text-destructive")}>{i}</li>)}</ul>
        : <p className="text-sm text-muted-foreground">{empty}</p>}
    </Card>
  );
}

// ---------------------------------------------------------------- board (Kanban)
function TaskCard({ t, onOpen, draggable }: { t: Task; onOpen: (t: Task) => void; draggable: boolean }) {
  return (
    <button draggable={draggable} onDragStart={(e) => { e.dataTransfer.setData("text/task", t.id); e.dataTransfer.effectAllowed = "move"; }}
            onClick={() => onOpen(t)} data-testid={`task-${t.key}`}
            className="w-full rounded-md border bg-card p-2.5 text-left text-sm shadow-sm transition-shadow hover:shadow">
      <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
        <span className="font-mono">{t.key}</span><span>· {TASK_KIND[t.kind]}</span>
        {t.priority <= 2 && <Badge tone={t.priority === 1 ? "red" : "amber"} className="ml-auto">{PRIORITY[t.priority]}</Badge>}
      </div>
      <p className="mt-1 line-clamp-2">{t.title}</p>
      <div className="mt-1.5 flex items-center gap-2 text-[11px] text-muted-foreground">
        {t.story_points != null && <span className="rounded bg-muted px-1">{t.story_points} pts</span>}
        {t.due_date && <span className={cn(t.overdue && "font-medium text-destructive")}>{formatDate(t.due_date)}</span>}
        {(t.depends_on?.length ?? 0) > 0 && <GitBranch className="size-3" />}
        <span className="ml-auto truncate">{t.assignee_name ?? ""}</span>
      </div>
    </button>
  );
}

function Board({ project, tasks, sprints, canEdit, onOpen, onChanged }: { project: ProjectDetail; tasks: Task[]; sprints: Sprint[]; canEdit: boolean; onOpen: (t: Task) => void; onChanged: () => void }) {
  const active = sprints.find((s) => s.status === "active");
  const [scope, setScope] = useState<string>(active && project.methodology !== "kanban" ? active.id : "all");
  useEffect(() => { if (active && project.methodology !== "kanban") setScope(active.id); }, [active?.id, project.methodology]); // eslint-disable-line react-hooks/exhaustive-deps
  const columns = project.methodology === "kanban" ? (["backlog", ...BOARD] as TaskStatus[]) : BOARD;
  const visible = tasks.filter((t) => t.kind !== "epic" && (scope === "all" || t.sprint_id === scope) && (columns.includes(t.status)));
  const drop = async (status: TaskStatus, taskId: string) => {
    const col = visible.filter((t) => t.status === status && t.id !== taskId).map((t) => t.id);
    await act(() => api(`/projects/${project.id}/tasks/reorder`, { method: "POST", body: { status, ids: [...col, taskId] } }));
    onChanged();
  };
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <Select aria-label="Périmètre du tableau" className="w-56" value={scope} onChange={(e) => setScope(e.target.value)}>
          <option value="all">Tous les éléments</option>
          {sprints.filter((s) => s.status !== "closed").map((s) => <option key={s.id} value={s.id}>{s.name}{s.status === "active" ? " (actif)" : ""}</option>)}
        </Select>
        {canEdit && <span className="text-xs text-muted-foreground">Glissez les cartes d'une colonne à l'autre.</span>}
      </div>
      <div className="flex gap-3 overflow-x-auto pb-2">
        {columns.map((status) => {
          const items = visible.filter((t) => t.status === status).sort((a, b) => a.position - b.position);
          return (
            <div key={status} className="flex w-72 shrink-0 flex-col rounded-lg bg-muted/50" data-testid={`column-${status}`}
                 onDragOver={(e) => { if (canEdit) e.preventDefault(); }}
                 onDrop={(e) => { const tid = e.dataTransfer.getData("text/task"); if (tid && canEdit) drop(status, tid); }}>
              <div className="flex items-center justify-between px-3 py-2 text-xs font-semibold text-muted-foreground">
                <span>{TASK_STATUS[status]}</span><span>{items.length} · {items.reduce((s, t) => s + (t.story_points ?? 0), 0)} pts</span>
              </div>
              <div className="flex min-h-24 flex-col gap-2 px-2 pb-2">{items.map((t) => <TaskCard key={t.id} t={t} onOpen={onOpen} draggable={canEdit} />)}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- backlog & sprints
function Backlog({ project, tasks, sprints, canEdit, isManager, onOpen, onChanged }: { project: ProjectDetail; tasks: Task[]; sprints: Sprint[]; canEdit: boolean; isManager: boolean; onOpen: (t: Partial<Task>) => void; onChanged: () => void }) {
  const qc = useQueryClient();
  const [newSprint, setNewSprint] = useState(false);
  const [closing, setClosing] = useState<Sprint | null>(null);
  const epics = tasks.filter((t) => t.kind === "epic");
  const items = tasks.filter((t) => t.kind !== "epic");
  const backlog = items.filter((t) => !t.sprint_id && t.status !== "done");
  const assign = (t: Task, sprintId: string) =>
    act(() => api(`/projects/${project.id}/tasks/${t.id}`, { method: "PUT", body: { sprint_id: sprintId || null } }), { qc, keys: [["project", project.id]] });
  const row = (t: Task) => (
    <li key={t.id} className="flex items-center gap-2 px-3 py-2 text-sm">
      <span className="w-16 shrink-0 font-mono text-xs text-muted-foreground">{t.key}</span>
      <button className="min-w-0 flex-1 truncate text-left hover:underline" onClick={() => onOpen(t)}>{t.title}</button>
      {t.parent_id && <Badge tone="outline" className="hidden sm:inline-flex">{epics.find((e) => e.id === t.parent_id)?.title ?? "Epic"}</Badge>}
      <span className="w-12 text-right text-xs tabular-nums text-muted-foreground">{t.story_points ?? "–"} pts</span>
      {canEdit && project.methodology !== "kanban" && (
        <Select aria-label={`Sprint de ${t.key}`} className="h-8 w-36 text-xs" value={t.sprint_id ?? ""} onChange={(e) => assign(t, e.target.value)}>
          <option value="">Backlog</option>{sprints.filter((s) => s.status !== "closed").map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </Select>
      )}
    </li>
  );
  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
      <div className="space-y-4">
        {project.methodology !== "kanban" && sprints.filter((s) => s.status !== "closed").map((s) => {
          const sItems = items.filter((t) => t.sprint_id === s.id);
          return (
            <Card key={s.id}>
              <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3">
                <p className="font-medium">{s.name}</p>
                <Badge tone={s.status === "active" ? "blue" : "outline"}>{s.status === "active" ? "Actif" : "Planifié"}</Badge>
                <span className="text-xs text-muted-foreground">{formatDate(s.start_date)} → {formatDate(s.end_date)} · {s.points} pts</span>
                {isManager && s.status === "planned" && <Button size="sm" className="ml-auto" onClick={() => act(() => api(`/projects/${project.id}/sprints/${s.id}/start`, { method: "POST" }), { ok: "Sprint démarré", qc, keys: [["project", project.id]] })}><Play /> Démarrer</Button>}
                {isManager && s.status === "active" && <Button size="sm" variant="outline" className="ml-auto" onClick={() => setClosing(s)}><Square /> Clôturer</Button>}
              </div>
              {s.goal && <p className="px-4 pt-2 text-xs text-muted-foreground">Objectif : {s.goal}</p>}
              <ul className="divide-y">{sItems.length ? sItems.map(row) : <li className="px-4 py-4 text-sm text-muted-foreground">Affectez des éléments du backlog à ce sprint.</li>}</ul>
            </Card>
          );
        })}
        <Card>
          <div className="flex items-center gap-2 border-b px-4 py-3"><p className="font-medium">Product backlog</p><span className="text-xs text-muted-foreground">{backlog.length} éléments · {backlog.reduce((s, t) => s + (t.story_points ?? 0), 0)} pts</span>
            {isManager && project.methodology !== "kanban" && <Button size="sm" variant="outline" className="ml-auto" onClick={() => setNewSprint(true)}><Plus /> Sprint</Button>}</div>
          <ul className="divide-y">{backlog.length ? backlog.map(row) : <li className="px-4 py-4 text-sm text-muted-foreground">Backlog vide.</li>}</ul>
        </Card>
      </div>
      <div className="space-y-4">
        <Card>
          <CardHeader title="Epics" actions={canEdit && <Button size="sm" variant="ghost" onClick={() => onOpen({ kind: "epic", status: "backlog", priority: 3 })}><Plus /></Button>} />
          <ul className="divide-y">{epics.map((e) => {
            const children = items.filter((t) => t.parent_id === e.id);
            const done = children.filter((t) => t.status === "done").length;
            return (
              <li key={e.id} className="px-4 py-2.5 text-sm">
                <button className="hover:underline" onClick={() => onOpen(e)}>{e.title}</button>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{ width: `${children.length ? (100 * done) / children.length : 0}%` }} /></div>
                <p className="mt-0.5 text-[11px] text-muted-foreground">{done}/{children.length} terminés</p>
              </li>);
          })}{!epics.length && <li className="px-4 py-3 text-sm text-muted-foreground">Regroupez les user stories en epics.</li>}</ul>
        </Card>
        {sprints.filter((s) => s.status === "closed").length > 0 && (
          <Card>
            <CardHeader title="Sprints terminés" />
            <ul className="divide-y">{sprints.filter((s) => s.status === "closed").reverse().map((s) => (
              <li key={s.id} className="space-y-1 px-4 py-2.5 text-sm">
                <p className="font-medium">{s.name} <span className="font-normal text-muted-foreground">· {s.done_points}/{s.committed_points ?? s.points} pts</span></p>
                {s.review_notes && <p className="text-xs"><span className="text-muted-foreground">Revue : </span>{s.review_notes}</p>}
                {(s.retrospective.actions?.length ?? 0) > 0 && <p className="text-xs"><span className="text-muted-foreground">Actions de rétro : </span>{s.retrospective.actions!.join(" · ")}</p>}
              </li>))}</ul>
          </Card>
        )}
        <Daily project={project} canEdit={canEdit} />
      </div>
      {newSprint && <SprintDialog project={project} count={sprints.length} onClose={() => setNewSprint(false)} onSaved={onChanged} />}
      {closing && <CloseSprintDialog project={project} sprint={closing} others={sprints.filter((s) => s.status === "planned")} onClose={() => setClosing(null)} onSaved={onChanged} />}
    </div>
  );
}

function SprintDialog({ project, count, onClose, onSaved }: { project: ProjectDetail; count: number; onClose: () => void; onSaved: () => void }) {
  const today = new Date().toISOString().slice(0, 10);
  const end = new Date(Date.now() + (project.sprint_length_days - 1) * 86400000).toISOString().slice(0, 10);
  const [f, setF] = useState({ name: `Sprint ${count + 1}`, goal: "", start_date: today, end_date: end });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Nouveau sprint"
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button onClick={() => act(() => api(`/projects/${project.id}/sprints`, { method: "POST", body: { ...f, goal: f.goal || null } }), { ok: "Sprint créé" }).then((r) => { if (r) { onSaved(); onClose(); } })}>Créer</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nom"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <div />
        <Field label="Début"><Input type="date" value={f.start_date} onChange={(e) => setF({ ...f, start_date: e.target.value })} /></Field>
        <Field label="Fin"><Input type="date" value={f.end_date} onChange={(e) => setF({ ...f, end_date: e.target.value })} /></Field>
        <div className="sm:col-span-2"><Field label="Objectif du sprint"><Textarea rows={2} value={f.goal} onChange={(e) => setF({ ...f, goal: e.target.value })} /></Field></div>
      </div>
    </Dialog>
  );
}

function CloseSprintDialog({ project, sprint, others, onClose, onSaved }: { project: ProjectDetail; sprint: Sprint; others: Sprint[]; onClose: () => void; onSaved: () => void }) {
  const [moveTo, setMoveTo] = useState("");
  const [review, setReview] = useState("");
  const [retro, setRetro] = useState({ went_well: "", to_improve: "", actions: "" });
  const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);
  const save = () => act(() => api(`/projects/${project.id}/sprints/${sprint.id}/close`, { method: "POST", body: {
    move_open_to: moveTo || null, review_notes: review || null,
    retrospective: { went_well: lines(retro.went_well), to_improve: lines(retro.to_improve), actions: lines(retro.actions) } } }), { ok: "Sprint clôturé" })
    .then((r) => { if (r) { onSaved(); onClose(); } });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="lg" title={`Clôturer ${sprint.name}`} description={`${sprint.done_points} points réalisés sur ${sprint.committed_points ?? sprint.points} engagés.`}
            footer={<><Button variant="outline" onClick={onClose}>Annuler</Button><Button onClick={save}>Clôturer le sprint</Button></>}>
      <div className="space-y-3">
        <Field label="Éléments non terminés"><Select value={moveTo} onChange={(e) => setMoveTo(e.target.value)}>
          <option value="">Remettre dans le backlog</option>{others.map((s) => <option key={s.id} value={s.id}>Reporter dans {s.name}</option>)}</Select></Field>
        <Field label="Revue de sprint"><Textarea rows={2} value={review} onChange={(e) => setReview(e.target.value)} placeholder="Démonstration, retours des parties prenantes…" /></Field>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Ce qui a bien marché"><Textarea rows={4} value={retro.went_well} onChange={(e) => setRetro({ ...retro, went_well: e.target.value })} placeholder="Une idée par ligne" /></Field>
          <Field label="À améliorer"><Textarea rows={4} value={retro.to_improve} onChange={(e) => setRetro({ ...retro, to_improve: e.target.value })} /></Field>
          <Field label="Actions"><Textarea rows={4} value={retro.actions} onChange={(e) => setRetro({ ...retro, actions: e.target.value })} /></Field>
        </div>
      </div>
    </Dialog>
  );
}

function Daily({ project, canEdit }: { project: ProjectDetail; canEdit: boolean }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["project", project.id, "daily"], queryFn: () => api<{ user_id: string; name: string; yesterday: string | null; today: string | null; blockers: string | null }[]>(`/projects/${project.id}/daily`) });
  const [f, setF] = useState({ yesterday: "", today: "", blockers: "" });
  return (
    <Card>
      <CardHeader title="Daily Scrum" description="Aujourd'hui" />
      <ul className="divide-y text-sm">{(q.data ?? []).map((n) => (
        <li key={n.user_id} className="space-y-0.5 px-4 py-2"><p className="font-medium">{n.name}</p>
          {n.yesterday && <p className="text-xs"><span className="text-muted-foreground">Hier : </span>{n.yesterday}</p>}
          {n.today && <p className="text-xs"><span className="text-muted-foreground">Aujourd'hui : </span>{n.today}</p>}
          {n.blockers && <p className="text-xs text-destructive">Blocage : {n.blockers}</p>}</li>))}</ul>
      {canEdit && (
        <div className="space-y-2 border-t p-4">
          <Input placeholder="Hier…" value={f.yesterday} onChange={(e) => setF({ ...f, yesterday: e.target.value })} />
          <Input placeholder="Aujourd'hui…" value={f.today} onChange={(e) => setF({ ...f, today: e.target.value })} />
          <Input placeholder="Blocages…" value={f.blockers} onChange={(e) => setF({ ...f, blockers: e.target.value })} />
          <Button size="sm" onClick={() => act(() => api(`/projects/${project.id}/daily`, { method: "POST", body: f }), { ok: "Daily enregistré", qc, keys: [["project", project.id, "daily"]] })}>Enregistrer mon daily</Button>
        </div>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- planning
function Planning({ project, tasks, sprints, isManager, onOpen }: { project: ProjectDetail; tasks: Task[]; sprints: Sprint[]; isManager: boolean; onOpen: (t: Task) => void }) {
  const qc = useQueryClient();
  const ms = useQuery({ queryKey: ["project", project.id, "milestones"], queryFn: () => api<Milestone[]>(`/projects/${project.id}/milestones`) });
  const [m, setM] = useState({ name: "", due_date: "" });
  // A bar needs a start: explicit start date, else the sprint start, else the due date minus the estimate (≈ 6 h/day).
  const startOf = (t: Task) => t.start_date ?? sprints.find((x) => x.id === t.sprint_id)?.start_date
    ?? new Date(new Date(t.due_date!).getTime() - Math.max(1, Math.ceil((t.estimate_hours ?? 6) / 6)) * 86400000).toISOString().slice(0, 10);
  const dated = tasks.filter((t) => t.due_date && t.kind !== "epic").map((t) => ({ ...t, start_date: startOf(t) }));
  const range = useMemo(() => {
    const ds = [...dated.flatMap((t) => [t.start_date, t.due_date]), ...(ms.data ?? []).map((x) => x.due_date), project.start_date, project.end_date]
      .filter(Boolean).map((d) => new Date(d!).getTime());
    if (!ds.length) return null;
    return { min: Math.min(...ds), max: Math.max(...ds) + 86400000 };
  }, [dated, ms.data, project]);
  const pos = (d: string) => (range ? ((new Date(d).getTime() - range.min) / (range.max - range.min)) * 100 : 0);
  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_320px]">
      <Card className="overflow-x-auto p-4">
        <p className="mb-3 text-sm font-medium">Diagramme de Gantt</p>
        {!range ? <p className="text-sm text-muted-foreground">Ajoutez des dates aux éléments pour construire le planning.</p> : (
          <div className="min-w-[640px] space-y-1.5">
            <div className="relative h-5 border-b text-[10px] text-muted-foreground">
              {[0, 25, 50, 75, 100].map((pc) => <span key={pc} className={cn("absolute whitespace-nowrap", pc === 0 ? "" : pc === 100 ? "-translate-x-full" : "-translate-x-1/2")} style={{ left: `${pc}%` }}>{formatDate(new Date(range.min + (range.max - range.min) * pc / 100).toISOString())}</span>)}
            </div>
            {(ms.data ?? []).map((x) => (
              <div key={x.id} className="relative h-6"><Flag className={cn("absolute top-1 size-3.5 -translate-x-1/2", x.reached_at ? "text-success" : x.late ? "text-destructive" : "text-primary")} style={{ left: `${pos(x.due_date)}%` }} />
                {pos(x.due_date) > 62
                  ? <span className="absolute top-0.5 whitespace-nowrap text-xs" style={{ right: `calc(${100 - pos(x.due_date)}% + 10px)` }}>{x.name}</span>
                  : <span className="absolute top-0.5 whitespace-nowrap text-xs" style={{ left: `calc(${pos(x.due_date)}% + 10px)` }}>{x.name}</span>}</div>
            ))}
            {dated.sort((a, b) => (a.start_date ?? a.due_date!).localeCompare(b.start_date ?? b.due_date!)).map((t) => {
              const s = pos(t.start_date ?? t.due_date!), e = Math.max(pos(t.due_date!), s + 1);
              return (
                <button key={t.id} onClick={() => onOpen(t)} className="relative block h-6 w-full text-left" title={`${t.key} ${t.title}`}>
                  <span className={cn("absolute top-1 h-4 rounded", t.status === "done" ? "bg-success/60" : t.overdue ? "bg-destructive/60" : "bg-primary/60")} style={{ left: `${s}%`, width: `${e - s}%` }} />
                  {e > 62
                    ? <span className="absolute top-0.5 truncate text-right text-xs" style={{ right: `calc(${100 - s}% + 6px)`, maxWidth: "45%" }}>{t.key} {t.title}</span>
                    : <span className="absolute top-0.5 truncate text-xs" style={{ left: `calc(${e}% + 6px)`, maxWidth: "45%" }}>{t.key} {t.title}</span>}
                </button>);
            })}
          </div>
        )}
      </Card>
      <Card>
        <CardHeader title="Jalons" />
        <ul className="divide-y text-sm">{(ms.data ?? []).map((x) => (
          <li key={x.id} className="flex items-center gap-2 px-4 py-2">
            {x.reached_at ? <CheckCircle2 className="size-4 text-success" /> : <Flag className={cn("size-4", x.late ? "text-destructive" : "text-muted-foreground")} />}
            <span className="min-w-0 flex-1 truncate">{x.name}</span><span className={cn("text-xs", x.late && "text-destructive")}>{formatDate(x.due_date)}</span>
            {isManager && !x.reached_at && <Button size="sm" variant="ghost" onClick={() => act(() => api(`/projects/${project.id}/milestones/${x.id}`, { method: "PUT", body: { name: x.name, due_date: x.due_date, description: x.description, reached: true } }), { qc, keys: [["project", project.id]] })}>Atteint</Button>}
          </li>))}</ul>
        {isManager && (
          <div className="space-y-2 border-t p-3">
            <Input placeholder="Nouveau jalon" value={m.name} onChange={(e) => setM({ ...m, name: e.target.value })} />
            <div className="flex gap-2"><Input type="date" aria-label="Date du jalon" value={m.due_date} onChange={(e) => setM({ ...m, due_date: e.target.value })} />
            <Button size="icon" aria-label="Ajouter le jalon" disabled={!m.name || !m.due_date} onClick={() => act(() => api(`/projects/${project.id}/milestones`, { method: "POST", body: m }), { qc, keys: [["project", project.id]] }).then(() => setM({ name: "", due_date: "" }))}><Plus /></Button></div>
          </div>
        )}
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------- risks
function Risks({ project, canEdit }: { project: ProjectDetail; canEdit: boolean }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["project", project.id, "risks"], queryFn: () => api<Risk[]>(`/projects/${project.id}/risks`) });
  const [edit, setEdit] = useState<Partial<Risk> | null>(null);
  const risks = q.data ?? [];
  const cell = (p: number, i: number) => risks.filter((r) => r.probability === p && r.impact === i && r.status !== "closed");
  return (
    <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
      <Card className="p-4">
        <p className="mb-2 text-sm font-medium">Matrice probabilité × impact</p>
        <div className="grid grid-cols-[auto_repeat(5,1fr)] gap-1 text-[10px]">
          {[5, 4, 3, 2, 1].map((p) => (
            <Fragment key={p}>
              <span className="flex items-center pr-1 text-muted-foreground">{p}</span>
              {[1, 2, 3, 4, 5].map((i) => {
                const n = cell(p, i).length, score = p * i;
                return <div key={`${p}-${i}`} className={cn("flex aspect-square items-center justify-center rounded text-xs font-semibold", score >= 15 ? "bg-destructive/25" : score >= 8 ? "bg-warning/25" : "bg-success/15")}>{n || ""}</div>;
              })}
            </Fragment>
          ))}
          <span />{[1, 2, 3, 4, 5].map((i) => <span key={i} className="text-center text-muted-foreground">{i}</span>)}
        </div>
        <p className="mt-2 text-[11px] text-muted-foreground">Vertical : probabilité · horizontal : impact.</p>
      </Card>
      <Card>
        <CardHeader title="Registre des risques" actions={canEdit && <Button size="sm" onClick={() => setEdit({ probability: 3, impact: 3, status: "open" })}><Plus /> Risque</Button>} />
        {risks.length === 0 ? <p className="px-4 py-6 text-sm text-muted-foreground">Aucun risque identifié.</p> : (
          <ul className="divide-y">{risks.map((r) => (
            <li key={r.id} className="flex items-start gap-3 px-4 py-2.5 text-sm">
              <span className={cn("mt-0.5 w-8 shrink-0 rounded px-1 text-center text-xs font-semibold", r.score >= 15 ? "bg-destructive/20 text-destructive" : r.score >= 8 ? "bg-warning/20" : "bg-success/15")}>{r.score}</span>
              <button className="min-w-0 flex-1 text-left" onClick={() => canEdit && setEdit(r)}>
                <p className="font-medium">{r.title}</p>{r.mitigation && <p className="text-xs text-muted-foreground">Parade : {r.mitigation}</p>}
              </button>
              <Badge tone="outline">{({ open: "Ouvert", mitigating: "En traitement", closed: "Clos", occurred: "Survenu" } as Record<string, string>)[r.status]}</Badge>
            </li>))}</ul>
        )}
      </Card>
      {edit && (
        <Dialog open onOpenChange={(o) => !o && setEdit(null)} title={edit.id ? "Modifier le risque" : "Nouveau risque"}
                footer={<>{edit.id && <Button variant="ghost" className="mr-auto" onClick={() => act(() => api(`/projects/${project.id}/risks/${edit.id}`, { method: "DELETE" }), { qc, keys: [["project", project.id]] }).then(() => setEdit(null))}><Trash2 /> Supprimer</Button>}
                  <Button variant="outline" onClick={() => setEdit(null)}>Annuler</Button>
                  <Button disabled={!edit.title} onClick={() => act(() => api(`/projects/${project.id}/risks${edit.id ? `/${edit.id}` : ""}`, { method: edit.id ? "PUT" : "POST", body: {
                    title: edit.title, description: edit.description || null, probability: edit.probability, impact: edit.impact, status: edit.status,
                    mitigation: edit.mitigation || null, owner_id: edit.owner_id || null, due_date: edit.due_date || null } }), { qc, keys: [["project", project.id]] }).then((r) => r && setEdit(null))}>Enregistrer</Button></>}>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2"><Field label="Risque"><Input value={edit.title ?? ""} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></Field></div>
            <Field label="Probabilité (1-5)"><Input type="number" min={1} max={5} value={edit.probability} onChange={(e) => setEdit({ ...edit, probability: Number(e.target.value) })} /></Field>
            <Field label="Impact (1-5)"><Input type="number" min={1} max={5} value={edit.impact} onChange={(e) => setEdit({ ...edit, impact: Number(e.target.value) })} /></Field>
            <Field label="Statut"><Select value={edit.status} onChange={(e) => setEdit({ ...edit, status: e.target.value })}>
              <option value="open">Ouvert</option><option value="mitigating">En traitement</option><option value="occurred">Survenu</option><option value="closed">Clos</option></Select></Field>
            <Field label="Responsable"><Select value={edit.owner_id ?? ""} onChange={(e) => setEdit({ ...edit, owner_id: e.target.value || null })}>
              <option value="">—</option>{project.members.map((m) => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}</Select></Field>
            <div className="sm:col-span-2"><Field label="Parade / plan de mitigation"><Textarea rows={3} value={edit.mitigation ?? ""} onChange={(e) => setEdit({ ...edit, mitigation: e.target.value })} /></Field></div>
          </div>
        </Dialog>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- team
function Team({ project, isManager, canEdit }: { project: ProjectDetail; isManager: boolean; canEdit: boolean }) {
  const qc = useQueryClient();
  const dir = useQuery({ queryKey: ["projects", "directory"], queryFn: () => api<{ id: string; full_name: string; email: string }[]>("/projects/directory"), enabled: isManager });
  const assignments = useQuery({ queryKey: ["project", project.id, "assignments"], queryFn: () => api<{ id: string; user_id: string; name: string; start_date: string; end_date: string; allocation_percent: number; role: string | null }[]>(`/projects/${project.id}/assignments`) });
  const [add, setAdd] = useState("");
  const [a, setA] = useState({ user_id: "", start_date: "", end_date: "", allocation_percent: 50 });
  const [removing, setRemoving] = useState<string | null>(null);
  const keys = [["project", project.id]];
  const setMember = (userId: string, body: Record<string, unknown>) => act(() => api(`/projects/${project.id}/members/${userId}`, { method: "PUT", body }), { qc, keys });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader title={`Membres (${project.members.length})`} description="Rôle dans le projet, capacité hebdomadaire et compétences" />
        <ul className="divide-y">{project.members.map((m) => (
          <li key={m.user_id} className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-sm">
            <Users className="size-4 text-muted-foreground" />
            <span className="min-w-0 flex-1 truncate font-medium">{m.name}</span>
            {isManager ? (
              <>
                <Select aria-label={`Rôle de ${m.name}`} className="h-8 w-32 text-xs" value={m.role} onChange={(e) => setMember(m.user_id, { role: e.target.value })}>
                  <option value="manager">Responsable</option><option value="member">Membre</option><option value="viewer">Lecteur</option></Select>
                <Input aria-label={`Capacité de ${m.name}`} type="number" className="h-8 w-20 text-xs" defaultValue={m.weekly_capacity_hours}
                       onBlur={(e) => Number(e.target.value) !== m.weekly_capacity_hours && setMember(m.user_id, { role: m.role, weekly_capacity_hours: Number(e.target.value) })} />
                <span className="text-xs text-muted-foreground">h/sem.</span>
                <Button size="icon" variant="ghost" aria-label={`Retirer ${m.name}`} onClick={() => setRemoving(m.user_id)}><Trash2 /></Button>
              </>
            ) : <Badge tone="outline">{({ manager: "Responsable", member: "Membre", viewer: "Lecteur" })[m.role]}</Badge>}
            {m.skills.length > 0 && <p className="w-full pl-6 text-xs text-muted-foreground">{m.skills.join(" · ")}</p>}
          </li>))}</ul>
        {isManager && (
          <div className="flex gap-2 border-t p-3">
            <Select aria-label="Ajouter un membre" value={add} onChange={(e) => setAdd(e.target.value)}>
              <option value="">Ajouter un membre…</option>
              {(dir.data ?? []).filter((u) => !project.members.some((m) => m.user_id === u.id)).map((u) => <option key={u.id} value={u.id}>{u.full_name} — {u.email}</option>)}
            </Select>
            <Button disabled={!add} onClick={() => setMember(add, { role: "member" }).then(() => setAdd(""))}><Plus /> Ajouter</Button>
          </div>
        )}
      </Card>
      <Card>
        <CardHeader title="Affectations" description="Planification de la disponibilité des ressources (sert au calcul de charge multi-projets)" />
        <ul className="divide-y text-sm">{(assignments.data ?? []).map((x) => (
          <li key={x.id} className="flex items-center gap-2 px-4 py-2">
            <span className="min-w-0 flex-1 truncate">{x.name}</span><span className="text-xs text-muted-foreground">{formatDate(x.start_date)} → {formatDate(x.end_date)}</span>
            <Badge tone="blue">{x.allocation_percent} %</Badge>
            {isManager && <Button size="icon" variant="ghost" aria-label="Supprimer l'affectation" onClick={() => act(() => api(`/projects/${project.id}/assignments/${x.id}`, { method: "DELETE" }), { qc, keys })}><Trash2 /></Button>}
          </li>))}{!assignments.data?.length && <li className="px-4 py-4 text-muted-foreground">Aucune affectation planifiée.</li>}</ul>
        {isManager && (
          <div className="grid gap-2 border-t p-3 sm:grid-cols-[1fr_auto_auto_80px_auto]">
            <Select aria-label="Personne" value={a.user_id} onChange={(e) => setA({ ...a, user_id: e.target.value })}><option value="">Personne…</option>{project.members.map((m) => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}</Select>
            <Input type="date" aria-label="Début" value={a.start_date} onChange={(e) => setA({ ...a, start_date: e.target.value })} />
            <Input type="date" aria-label="Fin" value={a.end_date} onChange={(e) => setA({ ...a, end_date: e.target.value })} />
            <Input type="number" aria-label="Pourcentage" min={1} max={100} value={a.allocation_percent} onChange={(e) => setA({ ...a, allocation_percent: Number(e.target.value) })} />
            <Button size="icon" aria-label="Ajouter l'affectation" disabled={!a.user_id || !a.start_date || !a.end_date} onClick={() => act(() => api(`/projects/${project.id}/assignments`, { method: "POST", body: a }), { qc, keys }).then((r) => r && setA({ user_id: "", start_date: "", end_date: "", allocation_percent: 50 }))}><Plus /></Button>
          </div>
        )}
        {!canEdit && null}
      </Card>
      <ConfirmDialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)} title="Retirer ce membre ?" description="Ses éléments ouverts seront désassignés." confirmLabel="Retirer" destructive
                     onConfirm={() => act(() => api(`/projects/${project.id}/members/${removing}`, { method: "DELETE" }), { qc, keys }).then(() => setRemoving(null))} />
    </div>
  );
}

// ---------------------------------------------------------------- task dialog
function TaskDialog({ project, task, tasks, sprints, canEdit, onClose, onSaved }: { project: ProjectDetail; task: Partial<Task>; tasks: Task[]; sprints: Sprint[]; canEdit: boolean; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState<Partial<Task>>(task);
  const [dep, setDep] = useState("");
  const [busy, setBusy] = useState(false);
  const isNew = !task.id;
  const set = <K extends keyof Task>(k: K, v: Task[K] | null) => setF((x) => ({ ...x, [k]: v }));
  const body = () => ({
    kind: f.kind, title: f.title, description: f.description || null, acceptance_criteria: f.acceptance_criteria || null, status: f.status,
    priority: f.priority, assignee_id: f.assignee_id || null, parent_id: f.parent_id || null, sprint_id: f.sprint_id || null,
    story_points: f.story_points ?? null, estimate_hours: f.estimate_hours ?? null, spent_hours: f.spent_hours ?? 0,
    start_date: f.start_date || null, due_date: f.due_date || null,
  });
  const save = async () => {
    setBusy(true);
    try {
      await api(`/projects/${project.id}/tasks${isNew ? "" : `/${task.id}`}`, { method: isNew ? "POST" : "PUT", body: body() });
      toast.success(isNew ? "Élément créé" : "Élément mis à jour");
      onSaved(); onClose();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const remove = () => act(() => api(`/projects/${project.id}/tasks/${task.id}`, { method: "DELETE" }), { ok: "Élément supprimé" }).then((r) => { if (r) { onSaved(); onClose(); } });
  const addDep = () => act(() => api(`/projects/${project.id}/tasks/${task.id}/dependencies`, { method: "POST", body: { depends_on_id: dep } }), { ok: "Dépendance ajoutée" }).then((r) => { if (r) { setDep(""); onSaved(); } });
  const deps = (task.depends_on ?? []).map((d) => tasks.find((t) => t.id === d)).filter(Boolean) as Task[];
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} size="lg" title={isNew ? "Nouvel élément" : `${task.key} · ${TASK_KIND[task.kind as TaskKind]}`}
            footer={<>{!isNew && canEdit && <Button variant="ghost" className="mr-auto" onClick={remove}><Trash2 /> Supprimer</Button>}
              <Button variant="outline" onClick={onClose}>Fermer</Button>{canEdit && <Button disabled={busy || !f.title} onClick={save}>Enregistrer</Button>}</>}>
      <fieldset disabled={!canEdit} className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2"><Field label="Titre"><Input value={f.title ?? ""} onChange={(e) => set("title", e.target.value)} placeholder={f.kind === "story" ? "En tant que…, je veux…, afin de…" : ""} /></Field></div>
        <Field label="Type"><Select value={f.kind} onChange={(e) => set("kind", e.target.value as TaskKind)}>{Object.entries(TASK_KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Statut"><Select value={f.status} onChange={(e) => set("status", e.target.value as TaskStatus)}>{Object.entries(TASK_STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Assigné à"><Select value={f.assignee_id ?? ""} onChange={(e) => set("assignee_id", e.target.value || null)}><option value="">—</option>{project.members.filter((m) => m.role !== "viewer").map((m) => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}</Select></Field>
        <Field label="Priorité"><Select value={f.priority} onChange={(e) => set("priority", Number(e.target.value))}>{[1, 2, 3, 4].map((n) => <option key={n} value={n}>{PRIORITY[n]}</option>)}</Select></Field>
        {f.kind !== "epic" && <Field label="Epic"><Select value={f.parent_id ?? ""} onChange={(e) => set("parent_id", e.target.value || null)}><option value="">—</option>{tasks.filter((t) => t.kind === "epic").map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</Select></Field>}
        {f.kind !== "epic" && project.methodology !== "kanban" && <Field label="Sprint"><Select value={f.sprint_id ?? ""} onChange={(e) => set("sprint_id", e.target.value || null)}><option value="">Backlog</option>{sprints.filter((s) => s.status !== "closed").map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></Field>}
        <Field label="Points"><Input type="number" min={0} value={f.story_points ?? ""} onChange={(e) => set("story_points", e.target.value === "" ? null : Number(e.target.value))} /></Field>
        <Field label="Estimation (h)"><Input type="number" min={0} value={f.estimate_hours ?? ""} onChange={(e) => set("estimate_hours", e.target.value === "" ? null : Number(e.target.value))} /></Field>
        <Field label="Temps passé (h)"><Input type="number" min={0} value={f.spent_hours ?? 0} onChange={(e) => set("spent_hours", Number(e.target.value) || 0)} /></Field>
        <Field label="Début"><Input type="date" value={f.start_date ?? ""} onChange={(e) => set("start_date", e.target.value || null)} /></Field>
        <Field label="Échéance"><Input type="date" value={f.due_date ?? ""} onChange={(e) => set("due_date", e.target.value || null)} /></Field>
        <div className="sm:col-span-2"><Field label="Description"><Textarea rows={3} value={f.description ?? ""} onChange={(e) => set("description", e.target.value)} /></Field></div>
        {f.kind === "story" && <div className="sm:col-span-2"><Field label="Critères d'acceptation"><Textarea rows={3} value={f.acceptance_criteria ?? ""} onChange={(e) => set("acceptance_criteria", e.target.value)} placeholder="Étant donné… quand… alors…" /></Field></div>}
      </fieldset>
      {!isNew && (
        <div className="mt-4 space-y-2 border-t pt-3">
          <p className="text-sm font-medium">Dépend de</p>
          {deps.length ? <ul className="space-y-1 text-sm">{deps.map((d) => <li key={d.id} className="flex items-center gap-2"><GitBranch className="size-3.5" /><span className="font-mono text-xs">{d.key}</span> {d.title}<Badge tone="outline" className="ml-auto">{TASK_STATUS[d.status]}</Badge>
            {canEdit && <Button size="icon" variant="ghost" aria-label="Retirer la dépendance" onClick={() => act(() => api(`/projects/${project.id}/tasks/${task.id}/dependencies/${d.id}`, { method: "DELETE" })).then(() => onSaved())}><Trash2 /></Button>}</li>)}</ul>
            : <p className="text-xs text-muted-foreground">Aucune dépendance.</p>}
          {canEdit && (
            <div className="flex gap-2">
              <Select aria-label="Ajouter une dépendance" value={dep} onChange={(e) => setDep(e.target.value)}><option value="">Ajouter une dépendance…</option>
                {tasks.filter((t) => t.id !== task.id && t.kind !== "epic" && !(task.depends_on ?? []).includes(t.id)).map((t) => <option key={t.id} value={t.id}>{t.key} · {t.title}</option>)}</Select>
              <Button variant="outline" disabled={!dep} onClick={addDep}>Ajouter</Button>
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}
