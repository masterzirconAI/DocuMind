/**
 * Poste de traitement — a three-pane processing client in the spirit of OnBase / M-Files:
 * left: saved views, personal baskets and workflow queues (one per state, with counters);
 * centre: the document list of the selected queue, with filters and the workflow state of each row;
 * right: the selected document's card — properties, workflow (with transitions), access rights, history.
 */
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { confirm } from "@/components/ui/confirm";
import {
  AlertTriangle, ChevronDown, Clock, Send, UserCheck, Wand2, ChevronLeft, ChevronRight, ClipboardCheck, Eye, FileText, Filter, GitBranch, History,
  Inbox, KeyRound, Layers, ListChecks, Lock, LockKeyhole, PanelRightClose, RefreshCw, Search, Share2, ShieldCheck,
  Star, Tag, User, Users, X,
} from "lucide-react";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { useCan } from "@/stores/session";
import { useDocument, useDocumentTypes, useViews } from "@/hooks/queries";
import type { DocumentFilters, DocumentStatus, DocumentSummary, Page } from "@/types/api";
import { cn, formatDate, formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, EmptyState, Input, Select, Skeleton, Spinner, Switch, Tabs } from "@/components/ui/primitives";
import { DocumentStatusBadge } from "@/components/StatusBadge";
import { LaunchVictor } from "@/features/victor/LaunchVictor";
import { AssignDialog } from "@/features/assign/AssignDialog";
import { AssignmentCards } from "@/features/assign/AssignmentCards";
import { MetadataPanel } from "@/features/viewer/MetadataPanel";
import { WorkflowPanel } from "@/features/viewer/WorkflowPanel";
import { HistoryPanel } from "@/features/viewer/CollabPanels";

type BasketKey = "all" | "assigned" | "pending_processing" | "my_tasks" | "to_validate" | "attention" | "mine" | "checked_out";
type Source =
  | { kind: "basket"; key: BasketKey }
  | { kind: "view"; id: string; name: string; filters: DocumentFilters }
  | { kind: "queue"; workflow: string; workflowName: string; state?: string; stateLabel?: string; mine?: boolean };

interface QueueState { state: string; label: string; color: string | null; count: number; mine: number }
interface QueueGroup { workflow_key: string; workflow: string; kind: string; count: number; states: QueueState[] }
interface Queues {
  baskets: { assigned: number; pending_processing: number | null; my_tasks: number; to_validate: number | null; attention: number; mine: number; checked_out: number };
  workflows: QueueGroup[];
}
interface AutoStatus { enabled: boolean; hold_incoming: boolean; allow_user_toggle: boolean; my_auto: boolean; pending: number; pending_mine: number }
interface WfState { workflow: string; status: string; state: string; label: string; color: string | null; assignees: string[]; mine: boolean; due_at: string | null; overdue: boolean }
interface Access {
  document_type: string | null; service_restricted: boolean; owner: string | null; checked_out_by: string | null;
  legal_hold: boolean; on_hold: boolean;
  roles: { name: string; code: string; members: number; scope: "all" | "type"; rights: string[] }[];
  groups: { name: string; members: number }[];
  external_shares: { recipient: string | null; expires_at: string | null; allow_download: boolean; password: boolean }[];
  me: Record<"read" | "update" | "download" | "share" | "delete" | "approve" | "validate", boolean>;
}

const PAGE_SIZE = 50;
const STATUSES: DocumentStatus[] = ["uploaded", "processing", "pending_validation", "published", "rejected", "archived", "failed"];
const STATUS_LABEL: Record<DocumentStatus, string> = {
  uploaded: "Déposé", processing: "En traitement", pending_validation: "À valider", published: "Publié",
  rejected: "Rejeté", archived: "Archivé", failed: "Échec",
};
const RIGHT_LABEL: Record<string, string> = {
  read: "Lire", update: "Modifier", download: "Télécharger", share: "Partager", delete: "Supprimer",
  approve: "Approuver", validate: "Valider",
};

function sourceKey(s: Source) {
  if (s.kind === "basket") return `b:${s.key}`;
  if (s.kind === "view") return `v:${s.id}`;
  return `q:${s.workflow}:${s.state ?? ""}:${s.mine ? 1 : 0}`;
}

export default function WorkspacePage() {
  const can = useCan();
  const [source, setSource] = useState<Source>(() => ({ kind: "basket", key: can("workflow:read") ? "my_tasks" : "all" }));
  const [q, setQ] = useState("");
  const [typeId, setTypeId] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);
  const [showCard, setShowCard] = useState(true);
  useEffect(() => { setPage(1); }, [source, q, typeId, status]);

  const qc = useQueryClient();
  const auto = useQuery({ queryKey: ["auto-processing", "status"], queryFn: () => api<AutoStatus>("/auto-processing/status"), refetchInterval: 30_000 });
  const [busy, setBusy] = useState(false);
  const refreshAll = () => { qc.invalidateQueries({ queryKey: ["workspace"] }); qc.invalidateQueries({ queryKey: ["auto-processing"] }); };
  const processDocs = async (body: { ids?: string[]; all_pending?: boolean }) => {
    setBusy(true);
    try {
      const r = await api<{ released: number }>("/auto-processing/process", { method: "POST", body });
      toast.success(r.released ? `${r.released} ${t("document(s) envoyé(s) en traitement automatique")}` : t("Aucun document à traiter"));
      setChecked(new Set());
      refreshAll();
      setTimeout(refreshAll, 4000);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const toggleMyAuto = async (enabled: boolean) => {
    const pendingMine = auto.data?.pending_mine ?? 0;
    const processPending = enabled && pendingMine > 0
      && await confirm(`${t("Traiter aussi vos")} ${pendingMine} ${t("document(s) déjà en attente ?")}`);
    try {
      const r = await api<{ released: number }>("/auto-processing/me", { method: "PUT", body: { enabled, process_pending: processPending } });
      toast.success(enabled ? t("Autotraitement activé : vos nouveaux documents seront traités dès leur arrivée") : t("Autotraitement désactivé"));
      if (r.released) setTimeout(refreshAll, 4000);
      refreshAll();
    } catch (e) { toast.error((e as Error).message); }
  };
  const queues = useQuery({ queryKey: ["workspace", "queues"], queryFn: () => api<Queues>("/workspace/queues"), refetchInterval: 30_000 });
  const views = useViews();
  const types = useDocumentTypes();

  const list = useQuery({
    queryKey: ["workspace", "list", sourceKey(source), q, typeId, status, page],
    placeholderData: (prev) => prev,
    refetchInterval: source.kind === "basket" && source.key === "pending_processing" ? 15_000 : 60_000,
    queryFn: async () => {
      const paging = { page, page_size: PAGE_SIZE };
      if (source.kind === "queue")
        return api<Page<DocumentSummary>>("/workspace/queues/documents", {
          query: { workflow: source.workflow, state: source.state, mine: source.mine || undefined, ...paging },
        });
      if (source.kind === "basket" && ["my_tasks", "checked_out", "pending_processing", "assigned"].includes(source.key))
        return api<Page<DocumentSummary>>(`/workspace/baskets/${source.key}/documents`, { query: paging });
      const f: DocumentFilters = source.kind === "view" ? source.filters : {};
      const meta = Object.entries(f.meta ?? {}).map(([k, v]) => `${k}:${v}`);
      const query: Record<string, unknown> = {
        q: q || f.q || undefined,
        document_type_id: typeId || f.document_type_id || undefined,
        status: status || f.status || (source.kind === "basket" && source.key === "to_validate" ? "pending_validation" : undefined),
        folder_id: f.folder_id || undefined, recursive: f.folder_id ? true : undefined, tag: f.tag || undefined,
        object_id: f.object_id || undefined, created_from: f.created_from || undefined, created_to: f.created_to || undefined,
        binder: f.binder || undefined, meta: meta.length ? meta : undefined,
        mine: f.mine || (source.kind === "basket" && source.key === "mine") || undefined,
        attention: f.attention || (source.kind === "basket" && source.key === "attention") || undefined,
        sort: q ? "relevance" : f.sort || "updated_at", order: f.order || "desc", ...paging,
      };
      return api<Page<DocumentSummary>>("/documents", { query });
    },
  });

  // queues and baskets come pre-filtered server-side; refine them locally with the search / type / status filters
  const serverFiltered = !(source.kind === "queue" || (source.kind === "basket" && ["my_tasks", "checked_out", "pending_processing", "assigned"].includes(source.key)));
  const pendingMode = source.kind === "basket" && source.key === "pending_processing";
  const [checked, setChecked] = useState<Set<string>>(new Set());
  useEffect(() => { setChecked(new Set()); }, [source]);
  const rows = useMemo(() => {
    const items = list.data?.items ?? [];
    if (serverFiltered) return items;
    const needle = q.trim().toLowerCase();
    return items.filter((d) =>
      (!needle || d.title.toLowerCase().includes(needle) || d.original_file_name.toLowerCase().includes(needle))
      && (!typeId || d.document_type?.id === typeId) && (!status || d.status === status));
  }, [list.data, serverFiltered, q, typeId, status]);

  const ids = rows.map((d) => d.id);
  const states = useQuery({
    queryKey: ["workspace", "states", ids],
    queryFn: () => api<Record<string, WfState>>("/workspace/states", { method: "POST", body: { ids } }),
    enabled: ids.length > 0,
    placeholderData: (prev) => prev,
  });

  useEffect(() => {
    if (!selected || !ids.includes(selected)) setSelected(ids[0] ?? null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids.join(",")]);

  const total = list.data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const activeFilters = [q, typeId, status].filter(Boolean).length;

  return (
    <div className="flex min-h-0 w-full flex-1" data-testid="workspace">
      <Navigator source={source} onSelect={setSource} queues={queues.data} loading={queues.isLoading}
                 views={views.data?.views ?? []} canWorkflow={can("workflow:read")} onRefresh={() => queues.refetch()} />

      {/* centre — list */}
      <section className="flex min-w-0 flex-1 flex-col border-r border-border/70 bg-background">
        <div className="border-b border-border/70 bg-card/60 px-4 py-3">
          <div className="flex items-center gap-2">
            <SourceTitle source={source} />
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium tabular-nums text-muted-foreground">{total}</span>
            <div className="ml-auto flex items-center gap-1">
              <Button size="sm" variant="ghost" onClick={() => list.refetch()} aria-label={t("Actualiser")}>
                <RefreshCw className={cn("size-4", list.isFetching && "animate-spin")} />
              </Button>
              {!showCard && (
                <Button size="sm" variant="ghost" onClick={() => setShowCard(true)} aria-label={t("Afficher la fiche")}>
                  <PanelRightClose className="size-4 rotate-180" />
                </Button>
              )}
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <div className="min-w-[200px] flex-1">
              <Input icon={Search} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Rechercher dans cette file…")} />
            </div>
            <Select value={typeId} onChange={(e) => setTypeId(e.target.value)} className="w-44" aria-label={t("Type documentaire")}>
              <option value="">{t("Tous les types")}</option>
              {(types.data ?? []).map((ty) => <option key={ty.id} value={ty.id}>{ty.name}</option>)}
            </Select>
            <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-40" aria-label={t("Statut")}>
              <option value="">{t("Tous les statuts")}</option>
              {STATUSES.map((s) => <option key={s} value={s}>{t(STATUS_LABEL[s])}</option>)}
            </Select>
            {activeFilters > 0 && (
              <Button size="sm" variant="ghost" onClick={() => { setQ(""); setTypeId(""); setStatus(""); }}>
                <X className="size-3.5" /> {t("Effacer")} ({activeFilters})
              </Button>
            )}
          </div>
        </div>

        {checked.size > 0 && (
          <div className="flex items-center gap-2 border-b border-border/70 bg-accent/40 px-4 py-2 text-xs">
            <span className="font-medium">{checked.size} {t("sélectionné(s)")}</span>
            <LaunchVictor compact context={{ module: t("Poste de traitement"), label: `${checked.size} ${t("document(s) sélectionné(s)")}`, entity_type: "document", entity_ids: [...checked] }} />
          </div>
        )}
        {pendingMode && auto.data?.enabled && (
          <div className="flex flex-wrap items-center gap-3 border-b border-border/70 bg-primary/[0.04] px-4 py-2.5" data-testid="auto-bar">
            <Wand2 className="size-4 shrink-0 text-primary" />
            <p className="hidden min-w-0 flex-1 truncate text-xs text-muted-foreground 2xl:block" title={t("Traitement automatique : classement dans le bon type, OCR et extraction des métadonnées.")}>
              {t("Traitement automatique : classement dans le bon type, OCR et extraction des métadonnées.")}
            </p>
            <span className="flex-1 2xl:hidden" />
            {auto.data.allow_user_toggle && (
              <span className="inline-flex items-center gap-2 text-xs font-medium">
                <Switch checked={auto.data.my_auto} onChange={toggleMyAuto} label={t("Mon autotraitement")} />
                <span>{t("Mon autotraitement")}</span>
              </span>
            )}
            <Button size="sm" variant="outline" disabled={!checked.size || busy} onClick={() => processDocs({ ids: [...checked] })} data-testid="auto-process-selected">
              <Wand2 className="size-3.5" /> {t("Traiter la sélection")}{checked.size ? ` (${checked.size})` : ""}
            </Button>
            <Button size="sm" disabled={!total || busy} loading={busy} onClick={() => processDocs({ all_pending: true })} data-testid="auto-process-all">
              {t("Tout traiter")}
            </Button>
          </div>
        )}

        <div className="scrollbar-thin min-h-0 flex-1 overflow-auto">
          {list.isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-11" />)}</div>
          ) : rows.length === 0 ? (
            <EmptyState icon={Inbox} title={t("Cette file est vide")}
                        description={t("Aucun document ne correspond. Choisissez une autre file à gauche ou retirez des filtres.")} />
          ) : (
            <table className="w-full table-fixed text-sm">
              <thead className="sticky top-0 z-[1] bg-muted/80 text-left text-xs font-medium text-muted-foreground backdrop-blur">
                <tr>
                  {(
                    <th className="w-10 pl-4">
                      <input type="checkbox" aria-label={t("Tout sélectionner")} className="size-4 accent-[hsl(var(--primary))]"
                             checked={rows.length > 0 && checked.size === rows.length}
                             onChange={(e) => setChecked(e.target.checked ? new Set(rows.map((r) => r.id)) : new Set())} />
                    </th>
                  )}
                  <th className="px-4 py-2">{t("Document")}</th>
                  <th className="w-48 px-3 py-2">{t("État du workflow")}</th>
                  <th className="hidden w-28 px-3 py-2 min-[1800px]:table-cell">{t("Statut")}</th>
                  <th className="hidden w-28 px-3 py-2 xl:table-cell">{t("Modifié")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((d) => {
                  const st = states.data?.[d.id];
                  const active = d.id === selected;
                  return (
                    <tr key={d.id} onClick={() => { setSelected(d.id); setShowCard(true); }}
                        onDoubleClick={() => window.open(`/documents/${d.id}`, "_self")}
                        className={cn("cursor-pointer border-b border-border/50 transition-colors",
                                      active ? "bg-primary/[0.07] shadow-[inset_3px_0_0] shadow-primary" : "hover:bg-muted/50")}
                        data-testid="ws-row">
                      {(
                        <td className="w-10 pl-4" onClick={(e) => e.stopPropagation()}>
                          <input type="checkbox" aria-label={t("Sélectionner")} className="size-4 accent-[hsl(var(--primary))]"
                                 checked={checked.has(d.id)}
                                 onChange={(e) => { const n = new Set(checked); if (e.target.checked) n.add(d.id); else n.delete(d.id); setChecked(n); }} />
                        </td>
                      )}
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-2.5">
                          <FileText className="size-4 shrink-0 text-muted-foreground" />
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span className="truncate font-medium">{d.title}</span>
                              {d.checked_out_by && <Lock className="size-3 shrink-0 text-amber-600" aria-label={t("Extrait")} />}
                              {d.legal_hold && <ShieldCheck className="size-3 shrink-0 text-red-600" aria-label={t("Gel juridique")} />}
                            </div>
                            <div className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
                              {d.document_type ? <TypeChip name={d.document_type.name} color={d.document_type.color} /> : <span>{t("Non classé")}</span>}
                              <span className="hidden truncate min-[1800px]:inline">· {d.original_file_name}</span>
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="px-3 py-2.5">
                        {pendingMode ? (
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-700 dark:text-amber-300">
                            <Clock className="size-3" /> {t("En attente de traitement")}
                          </span>
                        ) : <StatePill st={st} />}
                      </td>
                      <td className="hidden px-3 py-2.5 min-[1800px]:table-cell"><DocumentStatusBadge status={d.status} /></td>
                      <td className="hidden truncate px-3 py-2.5 text-xs text-muted-foreground xl:table-cell">{timeAgo(d.updated_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>

        {pages > 1 && (
          <div className="flex items-center justify-between border-t border-border/70 bg-card/60 px-4 py-2 text-xs text-muted-foreground">
            <span>{t("Page")} {page} / {pages}</span>
            <div className="flex gap-1">
              <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label={t("Page précédente")}><ChevronLeft className="size-4" /></Button>
              <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label={t("Page suivante")}><ChevronRight className="size-4" /></Button>
            </div>
          </div>
        )}
      </section>

      {showCard && (
        <aside className="hidden w-[400px] shrink-0 flex-col bg-card md:flex xl:w-[440px]">
          {selected ? <DocumentCard id={selected} wf={states.data?.[selected]} onClose={() => setShowCard(false)}
                                     held={pendingMode} onProcess={() => processDocs({ ids: [selected] })} busy={busy} />
            : <EmptyState icon={Eye} title={t("Aucun document sélectionné")} description={t("Cliquez sur une ligne pour voir sa fiche.")} />}
        </aside>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ left pane */

function Navigator({ source, onSelect, queues, loading, views, canWorkflow, onRefresh }: {
  source: Source; onSelect: (s: Source) => void; queues?: Queues; loading: boolean;
  views: { id: string; name: string; scope: string; filters: DocumentFilters }[]; canWorkflow: boolean; onRefresh: () => void;
}) {
  const key = sourceKey(source);
  const b = queues?.baskets;
  const baskets: { key: BasketKey; label: string; icon: typeof Inbox; count?: number | null; show: boolean; alert?: boolean }[] = [
    { key: "assigned", label: t("Assignés à moi"), icon: UserCheck, count: b?.assigned, show: true, alert: true },
    { key: "pending_processing", label: t("En attente de traitement"), icon: Clock, count: b?.pending_processing, show: b?.pending_processing != null, alert: true },
    { key: "my_tasks", label: t("Mes tâches"), icon: ListChecks, count: b?.my_tasks, show: canWorkflow },
    { key: "to_validate", label: t("À valider"), icon: ClipboardCheck, count: b?.to_validate, show: b?.to_validate !== null },
    { key: "attention", label: t("À traiter (rejets, en attente)"), icon: AlertTriangle, count: b?.attention, show: true, alert: true },
    { key: "mine", label: t("Mes documents"), icon: User, count: b?.mine, show: true },
    { key: "checked_out", label: t("Extraits par moi"), icon: LockKeyhole, count: b?.checked_out, show: true },
    { key: "all", label: t("Tous les documents"), icon: Layers, show: true },
  ];
  return (
    <nav className="scrollbar-thin hidden w-64 shrink-0 flex-col gap-5 overflow-y-auto border-r border-border/70 bg-muted/30 p-3 lg:flex xl:w-72"
         aria-label={t("Files de traitement")}>
      <NavSection title={t("Corbeilles")}>
        {baskets.filter((x) => x.show).map((x) => (
          <NavRow key={x.key} active={key === `b:${x.key}`} icon={x.icon} label={x.label} count={x.count ?? undefined}
                  alert={x.alert && !!x.count} onClick={() => onSelect({ kind: "basket", key: x.key })} />
        ))}
      </NavSection>

      {canWorkflow && (
        <NavSection title={t("Files de workflow")} action={
          <button onClick={onRefresh} className="rounded p-0.5 text-muted-foreground hover:text-foreground" aria-label={t("Actualiser les files")}>
            <RefreshCw className="size-3" />
          </button>}>
          {loading ? <Spinner className="mx-3 my-2" /> : !queues?.workflows.length ? (
            <p className="px-3 py-1 text-xs text-muted-foreground">{t("Aucun document en cours de workflow.")}</p>
          ) : queues.workflows.map((g) => <QueueTree key={g.workflow_key} g={g} activeKey={key} onSelect={onSelect} />)}
        </NavSection>
      )}

      <NavSection title={t("Vues enregistrées")}>
        {views.length === 0 ? (
          <p className="px-3 py-1 text-xs text-muted-foreground">{t("Enregistrez une recherche depuis Documents pour la retrouver ici.")}</p>
        ) : views.map((v) => (
          <NavRow key={v.id} active={key === `v:${v.id}`} icon={v.scope === "tenant" ? Users : Star} label={v.name}
                  onClick={() => onSelect({ kind: "view", id: v.id, name: v.name, filters: v.filters })} />
        ))}
      </NavSection>
    </nav>
  );
}

function QueueTree({ g, activeKey, onSelect }: { g: QueueGroup; activeKey: string; onSelect: (s: Source) => void }) {
  const [open, setOpen] = useState(true);
  return (
    <div data-queue={g.workflow}>
      <div className={cn("group flex items-center rounded-lg pr-2 text-[13px]",
                         activeKey === `q:${g.workflow_key}::0` ? "bg-card font-semibold shadow-sm" : "hover:bg-card/70")}>
        <button onClick={() => setOpen(!open)} className="p-1.5 text-muted-foreground" aria-label={open ? t("Replier") : t("Déplier")}>
          <ChevronDown className={cn("size-3.5 transition-transform", !open && "-rotate-90")} />
        </button>
        <button className="flex min-w-0 flex-1 items-center gap-2 py-1.5 text-left"
                onClick={() => onSelect({ kind: "queue", workflow: g.workflow_key, workflowName: g.workflow })}>
          <GitBranch className="size-3.5 shrink-0 text-primary" />
          <span className="truncate font-medium">{g.workflow}</span>
          <span className="ml-auto text-xs tabular-nums text-muted-foreground">{g.count}</span>
        </button>
      </div>
      {open && (
        <div className="ml-[18px] space-y-px border-l border-border pl-2">
          {g.states.map((s) => {
            const k = `q:${g.workflow_key}:${s.state}:0`;
            return (
              <button key={s.state} data-testid="ws-queue"
                      onClick={() => onSelect({ kind: "queue", workflow: g.workflow_key, workflowName: g.workflow, state: s.state, stateLabel: s.label })}
                      className={cn("flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px]",
                                    activeKey === k ? "bg-card font-semibold shadow-sm" : "text-foreground/80 hover:bg-card/70")}>
                <span className="size-2 shrink-0 rounded-full" style={{ background: s.color || "hsl(var(--primary))" }} />
                <span className="truncate">{s.label}</span>
                {s.mine > 0 && <span className="rounded bg-primary/10 px-1 text-[10px] font-semibold text-primary" title={t("Assignés à moi")}>{s.mine}</span>}
                <span className="ml-auto text-xs tabular-nums text-muted-foreground">{s.count}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

function NavSection({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-1 flex items-center justify-between px-3 text-xs font-medium text-muted-foreground">{title}{action}</div>
      <div className="space-y-px">{children}</div>
    </div>
  );
}

function NavRow({ active, icon: Icon, label, count, alert, onClick }: {
  active: boolean; icon: typeof Inbox; label: string; count?: number; alert?: boolean; onClick: () => void;
}) {
  return (
    <button onClick={onClick} data-testid="ws-basket"
            className={cn("flex w-full items-center gap-2.5 rounded-lg px-3 py-1.5 text-left text-[13px]",
                          active ? "bg-card font-semibold text-foreground shadow-sm" : "text-foreground/80 hover:bg-card/70")}>
      <Icon className={cn("size-4 shrink-0", active ? "text-primary" : "text-muted-foreground")} />
      <span className="truncate">{label}</span>
      {count !== undefined && (
        <span className={cn("ml-auto rounded-full px-1.5 text-xs tabular-nums",
                            alert ? "bg-red-500/10 font-semibold text-red-600" : "text-muted-foreground")}>{count}</span>
      )}
    </button>
  );
}

function SourceTitle({ source }: { source: Source }) {
  const LABEL: Record<BasketKey, string> = {
    all: "Tous les documents", assigned: "Assignés à moi", pending_processing: "En attente de traitement", my_tasks: "Mes tâches", to_validate: "À valider",
    attention: "À traiter", mine: "Mes documents", checked_out: "Extraits par moi",
  };
  if (source.kind === "basket") return <h1 className="text-base font-semibold">{t(LABEL[source.key])}</h1>;
  if (source.kind === "view") return <h1 className="flex items-center gap-1.5 text-base font-semibold"><Filter className="size-4 text-muted-foreground" />{source.name}</h1>;
  return (
    <h1 className="flex min-w-0 items-center gap-1.5 text-base font-semibold">
      <GitBranch className="size-4 shrink-0 text-primary" />
      <span className="truncate">{source.workflowName}</span>
      {source.stateLabel && <><ChevronRight className="size-4 shrink-0 text-muted-foreground" /><span className="truncate">{source.stateLabel}</span></>}
    </h1>
  );
}

/* ------------------------------------------------------------------ cells */

function TypeChip({ name, color }: { name: string; color: string | null }) {
  return (
    <span className="inline-flex min-w-0 max-w-full items-center gap-1.5 truncate text-xs">
      <span className="size-2 shrink-0 rounded-sm" style={{ background: color || "hsl(var(--muted-foreground))" }} />
      <span className="truncate">{name}</span>
    </span>
  );
}

function StatePill({ st }: { st?: WfState }) {
  if (!st) return <span className="text-xs text-muted-foreground">—</span>;
  const color = st.color || "#3b82f6";
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <span className="inline-flex w-fit max-w-[200px] items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium"
            style={{ borderColor: `${color}55`, background: `${color}14`, color }}>
        <span className="size-1.5 shrink-0 rounded-full" style={{ background: color }} />
        <span className="truncate">{st.label}</span>
      </span>
      <span className={cn("truncate text-[11px]", st.overdue ? "font-medium text-red-600" : "text-muted-foreground")}>
        {st.mine ? t("À moi") : st.assignees.slice(0, 2).join(", ")}
        {st.due_at && ` · ${st.overdue ? t("en retard") : t("échéance")} ${formatDate(st.due_at)}`}
      </span>
    </div>
  );
}

/* ------------------------------------------------------------------ right pane */

type CardTab = "props" | "workflow" | "access" | "history";

function DocumentCard({ id, wf, onClose, held, onProcess, busy }: {
  id: string; wf?: WfState; onClose: () => void; held?: boolean; onProcess?: () => void; busy?: boolean;
}) {
  const [tab, setTab] = useState<CardTab>("props");
  const [assign, setAssign] = useState(false);
  const doc = useDocument(id);
  const types = useDocumentTypes();
  const d = doc.data;
  const type = types.data?.find((x) => x.id === d?.document_type?.id);
  if (!d) return <div className="space-y-3 p-5"><Skeleton className="h-6 w-2/3" /><Skeleton className="h-24" /><Skeleton className="h-40" /></div>;
  return (
    <div className="flex min-h-0 flex-1 flex-col" data-testid="ws-card">
      <div className="border-b border-border/70 px-5 pb-3 pt-4">
        <div className="flex items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <FileText className="size-5" />
          </div>
          <div className="min-w-0 flex-1">
            <h2 className="line-clamp-2 text-sm font-semibold leading-snug">{d.title}</h2>
            <div className="mt-1 flex flex-wrap items-center gap-1.5">
              {d.document_type ? <TypeChip name={d.document_type.name} color={d.document_type.color} />
                : <Badge tone="neutral">{t("Non classé")}</Badge>}
              <DocumentStatusBadge status={d.status} />
            </div>
          </div>
          <button onClick={onClose} className="rounded-md p-1 text-muted-foreground hover:bg-muted" aria-label={t("Masquer la fiche")}>
            <PanelRightClose className="size-4" />
          </button>
        </div>
        {wf && (
          <div className="mt-3 flex items-center gap-2 rounded-lg border border-border/70 bg-muted/40 px-3 py-2 text-xs">
            <GitBranch className="size-3.5 text-primary" />
            <span className="truncate text-muted-foreground">{wf.workflow}</span>
            <ChevronRight className="size-3 text-muted-foreground" />
            <span className="font-semibold" style={{ color: wf.color || undefined }}>{wf.label}</span>
            {wf.overdue && <Badge tone="red" className="ml-auto">{t("En retard")}</Badge>}
          </div>
        )}
        {held && (
          <div className="mt-3 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-900 dark:text-amber-100">
            <div className="flex items-center gap-1.5 font-semibold"><Clock className="size-3.5" /> {t("En attente de traitement")}</div>
            <p className="mt-1">{t("Choisissez le type et complétez les propriétés vous-même, ou laissez le traitement automatique classer le document, l'océriser et extraire ses métadonnées.")}</p>
            <Button size="sm" className="mt-2 w-full" onClick={onProcess} loading={busy} data-testid="auto-process-one">
              <Wand2 className="size-3.5" /> {t("Traiter automatiquement")}
            </Button>
          </div>
        )}
        <div className="mt-3 flex gap-2">
          <Button size="sm" asChild className="flex-1"><Link to={`/documents/${d.id}`}><Eye className="size-3.5" /> {t("Ouvrir")}</Link></Button>
          <Button size="sm" variant="outline" onClick={() => setAssign(true)} aria-label={t("Assigner")} data-testid="ws-assign"><Send className="size-3.5" /></Button>
          <LaunchVictor compact label={t("Victor")} context={{ module: t("Poste de traitement"), label: d.title, entity_type: "document", entity_id: d.id }} />
        </div>
      </div>
      <AssignDialog target={assign ? { type: "document", ref: d.id, label: d.title } : null} onClose={() => setAssign(false)} />
      <div className="px-4 pt-3 empty:hidden"><AssignmentCards documentId={d.id} /></div>
      <Tabs value={tab} onChange={setTab} className="px-3 pt-2" items={[
        { value: "props", label: t("Propriétés"), icon: Tag },
        { value: "workflow", label: t("Workflow"), icon: GitBranch },
        { value: "access", label: t("Droits"), icon: KeyRound },
        { value: "history", label: t("Historique"), icon: History },
      ]} />
      <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto p-4 pb-24">
        {tab === "props" && (
          <div className="space-y-4">
            <dl className="grid grid-cols-2 gap-x-3 gap-y-2 rounded-lg border border-border/70 p-3 text-xs">
              <Meta label={t("Fichier")} value={d.original_file_name} />
              <Meta label={t("Version")} value={`v${d.current_version}`} />
              <Meta label={t("Créé le")} value={formatDateTime(d.created_at)} />
              <Meta label={t("Modifié")} value={formatDateTime(d.updated_at)} />
              {d.tags.length > 0 && <div className="col-span-2 flex flex-wrap gap-1">{d.tags.map((x) => <Badge key={x} tone="neutral">{x}</Badge>)}</div>}
            </dl>
            <MetadataPanel doc={d} type={type} />
          </div>
        )}
        {tab === "workflow" && <WorkflowPanel doc={d} />}
        {tab === "access" && <AccessPanel id={d.id} />}
        {tab === "history" && <HistoryPanel docId={d.id} />}
      </div>
    </div>
  );
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="truncate font-medium" title={value}>{value}</dd>
    </div>
  );
}

function AccessPanel({ id }: { id: string }) {
  const { data, isLoading } = useQuery({ queryKey: ["workspace", "access", id], queryFn: () => api<Access>(`/workspace/documents/${id}/access`) });
  if (isLoading || !data) return <Spinner />;
  return (
    <div className="space-y-5 text-sm" data-testid="ws-access">
      <section>
        <h3 className="mb-2 text-xs font-medium text-muted-foreground">{t("Mes droits sur ce document")}</h3>
        <div className="flex flex-wrap gap-1.5">
          {Object.entries(data.me).map(([k, ok]) => (
            <span key={k} className={cn("rounded-md border px-2 py-1 text-xs font-medium",
                                        ok ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                                           : "border-border bg-muted/50 text-muted-foreground line-through")}>
              {t(RIGHT_LABEL[k] ?? k)}
            </span>
          ))}
        </div>
      </section>

      {(data.legal_hold || data.on_hold || data.checked_out_by || data.service_restricted) && (
        <section className="space-y-1.5">
          {data.legal_hold && <Notice tone="red" icon={ShieldCheck} text={t("Gel juridique : suppression et modification bloquées.")} />}
          {data.on_hold && <Notice tone="amber" icon={AlertTriangle} text={t("Document en attente.")} />}
          {data.checked_out_by && <Notice tone="amber" icon={Lock} text={`${t("Extrait par")} ${data.checked_out_by}`} />}
          {data.service_restricted && <Notice tone="blue" icon={Users} text={t("Visible uniquement par le service propriétaire.")} />}
        </section>
      )}

      <section>
        <h3 className="mb-2 text-xs font-medium text-muted-foreground">{t("Propriétaire")}</h3>
        <div className="flex items-center gap-2 text-sm"><User className="size-4 text-muted-foreground" />{data.owner ?? "—"}</div>
      </section>

      <section>
        <h3 className="mb-2 text-xs font-medium text-muted-foreground">
          {t("Rôles ayant accès")} {data.document_type && <span className="font-normal">· {data.document_type}</span>}
        </h3>
        <div className="divide-y divide-border/60 rounded-lg border border-border/70">
          {data.roles.map((r) => (
            <div key={r.code} className="px-3 py-2">
              <div className="flex items-center gap-2">
                <KeyRound className="size-3.5 text-muted-foreground" />
                <span className="font-medium">{r.name}</span>
                <span className="text-xs text-muted-foreground">{r.members} {t("membre(s)")}</span>
                <Badge tone={r.scope === "all" ? "neutral" : "blue"} className="ml-auto">{r.scope === "all" ? t("Tous types") : t("Ce type")}</Badge>
              </div>
              <div className="mt-1 flex flex-wrap gap-1 pl-5">
                {r.rights.map((x) => <span key={x} className="text-[11px] text-muted-foreground">{t(RIGHT_LABEL[x] ?? x)}</span>)
                  .reduce<React.ReactNode[]>((acc, el, i) => (i ? [...acc, <span key={`s${i}`} className="text-[11px] text-muted-foreground/50">·</span>, el] : [el]), [])}
              </div>
            </div>
          ))}
          {!data.roles.length && <p className="px-3 py-2 text-xs text-muted-foreground">{t("Aucun rôle")}</p>}
        </div>
      </section>

      {data.groups.length > 0 && (
        <section>
          <h3 className="mb-2 text-xs font-medium text-muted-foreground">{t("Groupes de sécurité")}</h3>
          <div className="flex flex-wrap gap-1.5">
            {data.groups.map((g) => <Badge key={g.name} tone="neutral"><Users className="size-3" /> {g.name} · {g.members}</Badge>)}
          </div>
        </section>
      )}

      <section>
        <h3 className="mb-2 text-xs font-medium text-muted-foreground">{t("Partages externes actifs")}</h3>
        {data.external_shares.length ? data.external_shares.map((s, i) => (
          <div key={i} className="flex items-center gap-2 py-0.5 text-xs">
            <Share2 className="size-3.5 text-muted-foreground" />{s.recipient || t("Lien de partage")}
            {s.password && <Lock className="size-3 text-muted-foreground" aria-label={t("Protégé par mot de passe")} />}
            {s.expires_at && <span className="ml-auto text-muted-foreground">{t("expire le")} {formatDate(s.expires_at)}</span>}
          </div>
        )) : <p className="text-xs text-muted-foreground">{t("Aucun partage externe.")}</p>}
      </section>
    </div>
  );
}

function Notice({ tone, icon: Icon, text }: { tone: "red" | "amber" | "blue"; icon: typeof Lock; text: string }) {
  const c = { red: "border-red-500/30 bg-red-500/10 text-red-700 dark:text-red-300",
              amber: "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-200",
              blue: "border-blue-500/30 bg-blue-500/10 text-blue-700 dark:text-blue-300" }[tone];
  return <div className={cn("flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-xs", c)}><Icon className="size-3.5 shrink-0" />{text}</div>;
}
