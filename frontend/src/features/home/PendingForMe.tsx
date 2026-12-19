import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, CheckSquare, GitBranch, MessageCircleQuestion } from "lucide-react";
import { api } from "@/api/client";
import { useFeatures } from "@/hooks/features";
import { useCan } from "@/stores/session";
import { cn, timeAgo } from "@/utils/format";
import { Badge, Card } from "@/components/ui/primitives";
import type { InfoRequestT } from "@/pages/RequestsPage";
import type { DocumentSummary, Page, WorkflowTaskT } from "@/types/api";
import { ReportChart, type ReportDefinitionT, type ReportResult } from "@/features/reports/ReportChart";
import { t } from "@/i18n";

type WfDoc = { instance_id: string; workflow: string; state: string | null; document: { id: string; title: string; document_type: string | null };
               available_transitions: { key: string; label: string }[]; pending_task_id: string | null; started_by_me: boolean; updated_at: string };

/** Home: everything that waits for the signed-in user — approvals, workflow actions, information requests, blocked documents. */
export function PendingForMe() {
  const can = useCan();
  const has = useFeatures();
  const wf = can("workflow:read") && has("workflows");
  const tasks = useQuery({ queryKey: ["workflow-tasks", "pending"], enabled: wf, queryFn: () => api<WorkflowTaskT[]>("/workflows/tasks", { query: { status: "pending" } }) });
  const wfDocs = useQuery({ queryKey: ["my-wf-docs"], enabled: wf, queryFn: () => api<WfDoc[]>("/workflows/my-documents") });
  const reqs = useQuery({ queryKey: ["requests", "inbox", false], queryFn: () => api<InfoRequestT[]>("/requests", { query: { box: "inbox", status: "open" } }) });
  const blocked = useQuery({ queryKey: ["docs-attention-mine"], queryFn: () => api<Page<DocumentSummary>>("/documents", { query: { attention: true, mine: true, page_size: 20 } }) });

  const actions = (wfDocs.data ?? []).filter((d) => d.available_transitions.length > 0 && !d.pending_task_id);
  const followed = (wfDocs.data ?? []).filter((d) => d.started_by_me && !d.available_transitions.length && !d.pending_task_id);
  const sections = [
    { id: "tasks", label: t("À approuver"), icon: CheckSquare, count: tasks.data?.length ?? 0, show: wf },
    { id: "actions", label: t("Intervention attendue"), icon: GitBranch, count: actions.length, show: wf },
    { id: "requests", label: t("Avis / informations demandés"), icon: MessageCircleQuestion, count: reqs.data?.length ?? 0, show: true },
    { id: "blocked", label: t("Mes documents refusés ou en attente"), icon: AlertTriangle, count: blocked.data?.total ?? 0, show: true },
    { id: "followed", label: t("Mes circuits en cours"), icon: GitBranch, count: followed.length, show: wf },
  ].filter((s) => s.show);
  const [tab, setTab] = useState<string | null>(null);
  const active = sections.find((s) => s.id === tab) ?? sections.find((s) => s.count > 0) ?? sections[0];
  const total = sections.slice(0, 4).reduce((a, s) => a + s.count, 0);

  const Row = ({ to, title, sub, badge }: { to: string; title: string; sub: string; badge?: React.ReactNode }) => (
    <li><Link to={to} className="flex items-center gap-3 px-5 py-2.5 text-sm hover:bg-muted/50">
      <div className="min-w-0 flex-1"><div className="truncate font-medium">{title}</div><div className="truncate text-xs text-muted-foreground">{sub}</div></div>
      {badge}<ArrowRight className="size-3.5 text-muted-foreground" /></Link></li>
  );
  const empty = <li className="px-5 py-8 text-center text-sm text-muted-foreground">{t("Rien en attente ici.")}</li>;

  return (
    <Card className="mt-6">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b px-5 py-3">
        <div><h2 className="font-semibold">{t("En attente de moi")}</h2><p className="text-xs text-muted-foreground">{total ? t("{n} élément(s) demandent votre attention", { n: total }) : t("Vous êtes à jour.")}</p></div>
      </div>
      <div className="flex flex-wrap gap-1 border-b px-3 pt-2">
        {sections.map((s) => (
          <button key={s.id} onClick={() => setTab(s.id)} className={cn("-mb-px flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm", active?.id === s.id ? "border-primary font-medium" : "border-transparent text-muted-foreground hover:text-foreground")}>
            <s.icon className="size-3.5" /> {s.label} {s.count > 0 && <Badge tone={s.id === "blocked" ? "amber" : "blue"}>{s.count}</Badge>}
          </button>))}
      </div>
      <ul className="max-h-80 divide-y overflow-y-auto">
        {active?.id === "tasks" && ((tasks.data ?? []).length ? tasks.data!.map((task) => (
          <Row key={task.id} to={task.document ? `/documents/${task.document.id}?tab=workflows` : "/tasks"} title={task.document?.title ?? task.workflow}
               sub={`${task.workflow} · ${t("étape")} « ${task.step_name} » · ${timeAgo(task.created_at)}`} badge={task.overdue ? <Badge tone="red">{t("En retard")}</Badge> : undefined} />)) : empty)}
        {active?.id === "actions" && (actions.length ? actions.map((d) => (
          <Row key={d.instance_id} to={`/documents/${d.document.id}?tab=workflows`} title={d.document.title}
               sub={`${d.workflow} · ${d.state ?? ""} · ${d.available_transitions.map((t) => t.label).join(", ")}`} />)) : empty)}
        {active?.id === "requests" && ((reqs.data ?? []).length ? reqs.data!.map((r) => (
          <Row key={r.id} to={`/documents/${r.document_id}?tab=requests`} title={r.document_title ?? t("Document")}
               sub={`${r.from_name} · ${r.message}`} badge={r.due_at && new Date(r.due_at) < new Date() ? <Badge tone="red">{t("Échue")}</Badge> : undefined} />)) : empty)}
        {active?.id === "blocked" && ((blocked.data?.items ?? []).length ? blocked.data!.items.map((d) => (
          <Row key={d.id} to={`/documents/${d.id}`} title={d.title} sub={d.status_reason ?? ""}
               badge={<Badge tone={d.status_reason_kind === "rejected" ? "red" : "amber"}>{d.status_reason_kind === "rejected" ? "Refusé" : t("En attente")}</Badge>} />)) : empty)}
        {active?.id === "followed" && (followed.length ? followed.map((d) => (
          <Row key={d.instance_id} to={`/documents/${d.document.id}?tab=workflows`} title={d.document.title} sub={`${d.workflow} · ${d.state ?? ""} · ${timeAgo(d.updated_at)}`} />)) : empty)}
      </ul>
    </Card>
  );
}

type PinnedReport = { id: string; name: string; pinned: boolean; definition: ReportDefinitionT; updated_at: string };

/** Reports the user pinned on the home dashboard. */
export function PinnedReports() {
  const can = useCan();
  const has = useFeatures();
  const { data = [] } = useQuery({ queryKey: ["reports"], enabled: can("report:read") && has("reporting"), queryFn: () => api<PinnedReport[]>("/reports") });
  const pinned = data.filter((r) => r.pinned).slice(0, 4);
  if (!pinned.length) return null;
  return <div className="mt-6 grid gap-6 lg:grid-cols-2">{pinned.map((r) => <PinnedReportCard key={r.id} r={r} />)}</div>;
}

function PinnedReportCard({ r }: { r: PinnedReport }) {
  const { data } = useQuery({ queryKey: ["report-run", r.id, r.updated_at], queryFn: () => api<ReportResult>(`/reports/${r.id}/run`) });
  return (
    <Card>
      <div className="flex items-center justify-between border-b px-5 py-3"><h3 className="text-sm font-semibold">{r.name}</h3>
        <Link to={`/reports?id=${r.id}`} className="text-xs text-primary hover:underline">{t("Ouvrir")}</Link></div>
      <div className="p-4">{data && <ReportChart def={r.definition} result={data} height={220} />}</div>
    </Card>
  );
}
