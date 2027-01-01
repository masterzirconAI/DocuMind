/**
 * Poste de traitement — a three-pane processing client in the spirit of OnBase / M-Files:
 * left: saved views, personal baskets and workflow queues (one per state, with counters);
 * centre: the document list of the selected queue, with filters and the workflow state of each row;
 * right: the selected document's card — properties, workflow (with transitions), access rights, history.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { confirm } from "@/components/ui/confirm";
import {
  AlertTriangle, ChevronDown, Clock, Send, UserCheck, Wand2, ChevronLeft, ChevronRight, ClipboardCheck, Eye, FileText, Filter, GitBranch, History,
  Inbox, KeyRound, Layers, ListChecks, Lock, LockKeyhole, PanelRightClose, RefreshCw, Search, Share2, ShieldCheck,
  Star, Tag, User, Users, X, Upload, File, FileImage, FileSpreadsheet, FileType2, Keyboard, MousePointerClick, Sparkles, ArrowUpDown,
} from "lucide-react";
import { api, fetchBlob } from "@/api/client";
import { UploadDialog } from "@/features/UploadDialog";
import { hasFiles } from "@/features/documents/dnd";
import { DocumentActionsMenu } from "@/features/documents/DocumentActionsMenu";
import { t } from "@/i18n";
import { useCan } from "@/stores/session";
import { useDocument, useDocumentTypes, useViews } from "@/hooks/queries";
import type { DocumentFilters, DocumentSummary, Page } from "@/types/api";
import { cn, formatBytes, formatDate, formatDateTime, timeAgo } from "@/utils/format";
import { Badge, Button, Input, Select, Skeleton, Spinner, Switch, Tabs } from "@/components/ui/primitives";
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
const RIGHT_LABEL: Record<string, string> = {
  read: "Lire", update: "Modifier", download: "Télécharger", share: "Partager", delete: "Supprimer",
  approve: "Approuver", validate: "Valider",
};

function sourceKey(s: Source) {
  if (s.kind === "basket") return `b:${s.key}`;
  if (s.kind === "view") return `v:${s.id}`;
  return `q:${s.workflow}:${s.state ?? ""}:${s.mine ? 1 : 0}`;
}

const QUICK_STATUS: { value: string; label: string; dot: string }[] = [
  { value: "", label: "Tous", dot: "bg-slate-400" },
  { value: "pending_validation", label: "À valider", dot: "bg-amber-500" },
  { value: "processing", label: "En traitement", dot: "bg-sky-500" },
  { value: "published", label: "Publiés", dot: "bg-emerald-500" },
  { value: "rejected", label: "Rejetés", dot: "bg-rose-500" },
  { value: "failed", label: "En échec", dot: "bg-red-600" },
];

const BASKET_META: Record<BasketKey, { label: string; hint: string; icon: typeof Inbox; tone: string; empty: string }> = {
  all: { label: "Tous les documents", hint: "Tout ce que vous pouvez consulter", icon: Layers, tone: "bg-slate-500/10 text-slate-600", empty: "Aucun document pour l'instant. Déposez vos premiers fichiers pour commencer." },
  assigned: { label: "Assignés à moi", hint: "Documents qu'un collègue vous a confiés", icon: UserCheck, tone: "bg-violet-500/10 text-violet-600", empty: "Personne ne vous a assigné de document. Vous êtes à jour." },
  pending_processing: { label: "En attente de traitement", hint: "Arrivés, pas encore classés ni analysés", icon: Clock, tone: "bg-amber-500/10 text-amber-600", empty: "Aucun document n'attend de traitement." },
  my_tasks: { label: "Mes tâches", hint: "Étapes de workflow qui attendent votre action", icon: ListChecks, tone: "bg-blue-500/10 text-blue-600", empty: "Aucune tâche en attente : vous êtes à jour." },
  to_validate: { label: "À valider", hint: "Propositions de l'IA à vérifier", icon: ClipboardCheck, tone: "bg-amber-500/10 text-amber-600", empty: "Rien à valider pour le moment." },
  attention: { label: "À traiter", hint: "Rejetés ou mis en attente, avec leur motif", icon: AlertTriangle, tone: "bg-rose-500/10 text-rose-600", empty: "Aucun document rejeté ou en attente." },
  mine: { label: "Mes documents", hint: "Ceux que vous avez déposés", icon: User, tone: "bg-emerald-500/10 text-emerald-600", empty: "Vous n'avez encore déposé aucun document." },
  checked_out: { label: "Extraits par moi", hint: "Verrouillés pendant que vous les modifiez", icon: LockKeyhole, tone: "bg-orange-500/10 text-orange-600", empty: "Aucun document extrait : rien n'est verrouillé à votre nom." },
};

function fileIcon(mime: string): { Icon: typeof File; tone: string } {
  if (mime === "application/pdf") return { Icon: FileType2, tone: "bg-rose-500/10 text-rose-600" };
  if (mime.startsWith("image/")) return { Icon: FileImage, tone: "bg-violet-500/10 text-violet-600" };
  if (mime.includes("sheet") || mime.includes("excel") || mime === "text/csv") return { Icon: FileSpreadsheet, tone: "bg-emerald-500/10 text-emerald-600" };
  if (mime.includes("word") || mime.startsWith("text/")) return { Icon: FileText, tone: "bg-sky-500/10 text-sky-600" };
  return { Icon: File, tone: "bg-slate-500/10 text-slate-600" };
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
  const [sort, setSort] = useState<"updated_at" | "created_at" | "title">("updated_at");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [dropped, setDropped] = useState<File[] | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const navigate = useNavigate();
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => { setPage(1); }, [source, q, typeId, status, sort]);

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
    queryKey: ["workspace", "list", sourceKey(source), q, typeId, status, page, sort],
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
        sort: q ? "relevance" : f.sort || sort, order: f.order || (sort === "title" ? "asc" : "desc"), ...paging,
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

  const move = (delta: number) => {
    if (!ids.length) return;
    const i = Math.max(0, ids.indexOf(selected ?? ""));
    const next = ids[Math.min(ids.length - 1, Math.max(0, i + delta))];
    setSelected(next); setShowCard(true);
    listRef.current?.querySelector(`[data-id="${next}"]`)?.scrollIntoView({ block: "nearest" });
  };
  const onKey = (e: React.KeyboardEvent) => {
    if ((e.target as HTMLElement).closest("input, select, textarea")) return;
    if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); move(1); }
    else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); move(-1); }
    else if (e.key === "Enter" && selected) { e.preventDefault(); navigate(`/documents/${selected}`); }
  };
  const canUpload = can("document:create");
  const meta = source.kind === "basket" ? BASKET_META[source.key] : null;

  return (
    <div className="relative flex min-h-0 w-full flex-1" data-testid="workspace"
         onDragOver={(e) => { if (canUpload && hasFiles(e) && !uploadOpen) { e.preventDefault(); setDragOver(true); } }}
         onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragOver(false); }}
         onDrop={(e) => {
           if (!canUpload || !hasFiles(e) || uploadOpen) return;
           e.preventDefault(); setDragOver(false); setDropped(Array.from(e.dataTransfer.files)); setUploadOpen(true);
         }}>
      <Navigator source={source} onSelect={setSource} queues={queues.data} loading={queues.isLoading}
                 views={views.data?.views ?? []} canWorkflow={can("workflow:read")} onRefresh={() => queues.refetch()}
 />

      {/* centre — list */}
      <section className="flex min-w-0 flex-1 flex-col border-r border-border/70 bg-background outline-none" tabIndex={0} onKeyDown={onKey}
               aria-label={t("Liste des documents")}>
        <div className="border-b border-border/70 bg-card px-5 pb-3 pt-4">
          <div className="flex items-start gap-3">
            {meta ? (
              <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", meta.tone)}><meta.icon className="size-5" /></span>
            ) : (
              <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                {source.kind === "view" ? <Filter className="size-5" /> : <GitBranch className="size-5" />}
              </span>
            )}
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2">
                <SourceTitle source={source} />
                <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-semibold tabular-nums text-primary" data-testid="ws-total">{total}</span>
              </div>
              <p className="truncate text-xs text-muted-foreground">
                {meta ? t(meta.hint) : source.kind === "view" ? t("Vue enregistrée") : t("File de workflow")}
              </p>
            </div>
            <div className="flex items-center gap-1">
              <Button size="sm" variant="ghost" onClick={() => list.refetch()} aria-label={t("Actualiser")}>
                <RefreshCw className={cn("size-4", list.isFetching && "animate-spin")} />
              </Button>
              {!showCard && (
                <Button size="sm" variant="ghost" onClick={() => setShowCard(true)} aria-label={t("Afficher la fiche")}>
                  <PanelRightClose className="size-4 rotate-180" />
                </Button>
              )}
              {canUpload && (
                <Button size="sm" onClick={() => setUploadOpen(true)} data-testid="ws-upload" className="lg:hidden xl:inline-flex">
                  <Upload className="size-4" /> {t("Déposer")}
                </Button>
              )}
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <div className="min-w-[220px] flex-1">
              <Input icon={Search} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Rechercher par titre, fichier, contenu…")} />
            </div>
            <Select value={typeId} onChange={(e) => setTypeId(e.target.value)} className="w-40" aria-label={t("Type documentaire")}>
              <option value="">{t("Tous les types")}</option>
              {(types.data ?? []).map((ty) => <option key={ty.id} value={ty.id}>{ty.name}</option>)}
            </Select>
            <label className="relative inline-flex items-center">
              <ArrowUpDown className="pointer-events-none absolute left-2.5 size-3.5 text-muted-foreground" />
              <Select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} className="w-48 pl-8" aria-label={t("Trier par")}>
                <option value="updated_at">{t("Modifiés récemment")}</option>
                <option value="created_at">{t("Déposés récemment")}</option>
                <option value="title">{t("Nom (A → Z)")}</option>
              </Select>
            </label>
          </div>
          <div className="scrollbar-thin -mx-1 mt-2.5 flex gap-1 overflow-x-auto px-1 pb-0.5" role="tablist" aria-label={t("Statut")}>
            {QUICK_STATUS.map((x) => (
              <button key={x.value} role="tab" aria-selected={status === x.value} onClick={() => setStatus(x.value)} data-testid={`ws-status-${x.value || "all"}`}
                      className={cn("inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition",
                                    status === x.value ? "border-primary/40 bg-primary/10 text-primary" : "border-transparent text-muted-foreground hover:bg-muted hover:text-foreground")}>
                <span className={cn("size-1.5 rounded-full", x.dot)} /> {t(x.label)}
              </button>
            ))}
            {activeFilters > 0 && (
              <button onClick={() => { setQ(""); setTypeId(""); setStatus(""); }}
                      className="ml-auto inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground">
                <X className="size-3.5" /> {t("Effacer les filtres")} ({activeFilters})
              </button>
            )}
          </div>
        </div>

        {checked.size > 0 && (
          <div className="flex items-center gap-2 border-b border-primary/20 bg-primary/[0.06] px-5 py-2 text-xs">
            <span className="font-semibold text-primary">{checked.size} {t("sélectionné(s)")}</span>
            <LaunchVictor compact context={{ module: t("Poste de traitement"), label: `${checked.size} ${t("document(s) sélectionné(s)")}`, entity_type: "document", entity_ids: [...checked] }} />
            <button className="ml-auto text-primary hover:underline" onClick={() => setChecked(new Set())}>{t("Désélectionner")}</button>
          </div>
        )}
        {pendingMode && auto.data?.enabled && (
          <div className="flex flex-wrap items-center gap-3 border-b border-border/70 bg-primary/[0.04] px-5 py-2.5" data-testid="auto-bar">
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

        <div ref={listRef} className="scrollbar-thin min-h-0 flex-1 overflow-auto bg-muted/20">
          {list.isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-14 rounded-xl" />)}</div>
          ) : rows.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center px-6 py-16 text-center" data-testid="ws-empty">
              <div className="relative">
                <span className="absolute inset-0 -m-3 rounded-[28px] bg-primary/5" aria-hidden="true" />
                <span className={cn("relative flex size-16 items-center justify-center rounded-2xl border bg-card shadow-sm", meta?.tone)}>
                  {meta ? <meta.icon className="size-7" /> : <Inbox className="size-7 text-primary" />}
                </span>
              </div>
              <h2 className="mt-6 text-base font-semibold">{activeFilters ? t("Aucun résultat avec ces filtres") : t("Cette file est vide")}</h2>
              <p className="mt-1 max-w-sm text-sm text-muted-foreground">
                {activeFilters ? t("Essayez un autre statut ou effacez les filtres.") : meta ? t(meta.empty) : t("Aucun document à cette étape du workflow.")}
              </p>
              <div className="mt-5 flex flex-wrap justify-center gap-2">
                {activeFilters > 0 && <Button variant="outline" onClick={() => { setQ(""); setTypeId(""); setStatus(""); }}><X className="size-4" /> {t("Effacer les filtres")}</Button>}
                {canUpload && <Button onClick={() => setUploadOpen(true)}><Upload className="size-4" /> {t("Déposer des documents")}</Button>}
                {!(source.kind === "basket" && source.key === "all") && (
                  <Button variant="outline" onClick={() => setSource({ kind: "basket", key: "all" })}><Layers className="size-4" /> {t("Voir tous les documents")}</Button>
                )}
              </div>
              {canUpload && <p className="mt-6 text-xs text-muted-foreground">{t("Astuce : glissez-déposez des fichiers n'importe où dans cette fenêtre.")}</p>}
            </div>
          ) : (
            <div className="p-3" role="listbox" aria-label={t("Documents")}>
              <div className="mb-1.5 flex items-center gap-3 px-3 text-[11px] font-medium text-muted-foreground">
                <input type="checkbox" aria-label={t("Tout sélectionner")} className="size-4 accent-[hsl(var(--primary))]"
                       checked={rows.length > 0 && checked.size === rows.length}
                       onChange={(e) => setChecked(e.target.checked ? new Set(rows.map((r) => r.id)) : new Set())} />
                <span className="flex-1">{t("Document")}</span>
                <span className="hidden w-24 text-right xl:block">{t("Modifié")}</span>
              </div>
              <ul className="space-y-1.5">
                {rows.map((d) => {
                  const st = states.data?.[d.id];
                  const active = d.id === selected;
                  const { Icon, tone } = fileIcon(d.mime_type);
                  return (
                    <li key={d.id} data-id={d.id} role="option" aria-selected={active}
                        onClick={() => { setSelected(d.id); setShowCard(true); }}
                        onDoubleClick={() => navigate(`/documents/${d.id}`)}
                        className={cn("group flex cursor-pointer items-center gap-3 rounded-xl border bg-card px-3 py-2.5 transition",
                                      active ? "border-primary/50 shadow-[0_0_0_3px_hsl(var(--primary)/0.12)]" : "border-transparent shadow-[0_1px_2px_rgba(15,23,42,0.06)] hover:border-border hover:shadow-sm")}
                        data-testid="ws-row">
                      <span onClick={(e) => e.stopPropagation()} className="flex items-center">
                        <input type="checkbox" aria-label={t("Sélectionner")} className="size-4 accent-[hsl(var(--primary))]"
                               checked={checked.has(d.id)}
                               onChange={(e) => { const n = new Set(checked); if (e.target.checked) n.add(d.id); else n.delete(d.id); setChecked(n); }} />
                      </span>
                      <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-lg", tone)}><Icon className="size-5" /></span>
                      <div className="min-w-0 flex-1 overflow-hidden">
                        <div className="flex items-center gap-1.5">
                          <span className={cn("truncate text-sm", active ? "font-semibold" : "font-medium")}>{d.title}</span>
                          {d.checked_out_by && <Lock className="size-3 shrink-0 text-amber-600" aria-label={t("Extrait")} />}
                          {d.legal_hold && <ShieldCheck className="size-3 shrink-0 text-red-600" aria-label={t("Gel juridique")} />}
                        </div>
                        <div className="mt-0.5 flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
                          <span className="shrink-0">{d.document_type ? <TypeChip name={d.document_type.name} color={d.document_type.color} /> : <span className="italic">{t("Non classé")}</span>}</span>
                          <span className="text-muted-foreground/40">•</span>
                          <span className="min-w-0 truncate">{d.original_file_name}</span>
                          <span className="hidden shrink-0 text-muted-foreground/70 2xl:inline">· {formatBytes(d.file_size)}</span>
                        </div>
                        <div className="mt-1.5">
                          {pendingMode ? (
                            <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300">
                              <Clock className="size-3" /> {t("En attente de traitement")}
                            </span>
                          ) : st ? <StatePill st={st} compact /> : <DocumentStatusBadge status={d.status} />}
                        </div>
                      </div>
                      <span className="hidden w-24 shrink-0 text-right text-xs text-muted-foreground xl:block">{timeAgo(d.updated_at)}</span>
                      <Link to={`/documents/${d.id}`} onClick={(e) => e.stopPropagation()} aria-label={t("Ouvrir")}
                            className="hidden rounded-lg p-1.5 text-muted-foreground opacity-0 transition hover:bg-muted hover:text-foreground group-hover:opacity-100 sm:block">
                        <Eye className="size-4" />
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </div>

        {pages > 1 && (
          <div className="flex items-center justify-between border-t border-border/70 bg-card px-5 py-2 text-xs text-muted-foreground">
            <span>{(page - 1) * PAGE_SIZE + 1}–{Math.min(page * PAGE_SIZE, total)} {t("sur")} {total}</span>
            <div className="flex gap-1">
              <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label={t("Page précédente")}><ChevronLeft className="size-4" /></Button>
              <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label={t("Page suivante")}><ChevronRight className="size-4" /></Button>
            </div>
          </div>
        )}
      </section>

      {showCard && (
        <aside className="hidden w-[360px] shrink-0 flex-col bg-card md:flex 2xl:w-[440px]">
          {selected ? <DocumentCard id={selected} wf={states.data?.[selected]} onClose={() => setShowCard(false)}
                                     held={pendingMode} onProcess={() => processDocs({ ids: [selected] })} busy={busy} />
            : <IdleCard canUpload={canUpload} onUpload={() => setUploadOpen(true)} baskets={queues.data?.baskets} />}
        </aside>
      )}

      <UploadDialog open={uploadOpen} onOpenChange={(o) => { setUploadOpen(o); if (!o) { setDropped(null); refreshAll(); } }}
                    defaultFolder={null} initialFiles={dropped} />
      {dragOver && (
        <div className="pointer-events-none absolute inset-3 z-40 flex items-center justify-center rounded-3xl border-2 border-dashed border-primary bg-primary/10 backdrop-blur-[2px]">
          <div className="rounded-2xl bg-card px-10 py-8 text-center shadow-2xl">
            <Upload className="mx-auto mb-3 size-9 text-primary" />
            <div className="text-base font-semibold">{t("Déposez vos fichiers ici")}</div>
            <div className="mt-1 text-sm text-muted-foreground">{t("Ils seront lus (OCR), classés et leurs métadonnées extraites automatiquement.")}</div>
          </div>
        </div>
      )}
    </div>
  );
}

/** Right pane when nothing is selected: what is waiting, and how to work fast. */
function IdleCard({ canUpload, onUpload, baskets }: { canUpload: boolean; onUpload: () => void; baskets?: Queues["baskets"] }) {
  const items = [
    { label: t("Mes tâches"), value: baskets?.my_tasks, icon: ListChecks },
    { label: t("Assignés à moi"), value: baskets?.assigned, icon: UserCheck },
    { label: t("À valider"), value: baskets?.to_validate ?? undefined, icon: ClipboardCheck },
    { label: t("À traiter"), value: baskets?.attention, icon: AlertTriangle },
  ];
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto p-6" data-testid="ws-idle">
      <div>
        <span className="flex size-11 items-center justify-center rounded-2xl bg-primary/10 text-primary"><MousePointerClick className="size-5" /></span>
        <h2 className="mt-4 text-base font-semibold">{t("Sélectionnez un document")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("Sa fiche s'affiche ici : propriétés, workflow, droits et historique, sans quitter la liste.")}</p>
      </div>
      <div className="grid grid-cols-2 gap-2">
        {items.map(({ label, value, icon: I }) => (
          <div key={label} className="rounded-xl border bg-muted/30 p-3">
            <I className="size-4 text-muted-foreground" />
            <div className="mt-2 text-xl font-semibold tabular-nums">{value ?? "—"}</div>
            <div className="text-xs text-muted-foreground">{label}</div>
          </div>
        ))}
      </div>
      {canUpload && (
        <button onClick={onUpload}
                className="flex flex-col items-center gap-2 rounded-2xl border-2 border-dashed border-primary/30 bg-primary/[0.03] px-4 py-6 text-center transition hover:border-primary/60 hover:bg-primary/[0.06]">
          <Upload className="size-6 text-primary" />
          <span className="text-sm font-medium">{t("Glissez des fichiers ou cliquez pour déposer")}</span>
          <span className="text-xs text-muted-foreground">{t("PDF, images, Word, Excel… analyse automatique")}</span>
        </button>
      )}
      <div className="rounded-xl border p-4">
        <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-muted-foreground"><Keyboard className="size-3.5" /> {t("Raccourcis")}</div>
        <ul className="space-y-1.5 text-xs">
          {[["↑ ↓", t("Document précédent / suivant")], ["Entrée", t("Ouvrir le document")], ["Double-clic", t("Ouvrir dans la visionneuse")], ["Ctrl K", t("Rechercher partout")]].map(([k, v]) => (
            <li key={k} className="flex items-center justify-between gap-3"><span className="text-muted-foreground">{v}</span>
              <kbd className="rounded-md border bg-muted px-1.5 py-0.5 font-sans text-[11px] font-medium">{k}</kbd></li>
          ))}
        </ul>
      </div>
      <p className="flex items-start gap-2 text-xs text-muted-foreground"><Sparkles className="mt-0.5 size-3.5 shrink-0 text-primary" />
        {t("Astuce : sélectionnez plusieurs documents avec les cases à cocher pour les confier à Victor en une fois.")}</p>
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
    <nav className="scrollbar-thin hidden w-60 shrink-0 flex-col gap-5 overflow-y-auto border-r border-border/70 bg-card p-3 lg:flex 2xl:w-72"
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
                         activeKey === `q:${g.workflow_key}::0` ? "bg-primary/10 font-semibold text-primary" : "hover:bg-muted")}>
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
                                    activeKey === k ? "bg-primary/10 font-semibold text-primary" : "text-foreground/80 hover:bg-muted")}>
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
      <div className="mb-1.5 flex items-center justify-between px-3 text-[11px] font-semibold text-muted-foreground">{title}{action}</div>
      <div className="space-y-px">{children}</div>
    </div>
  );
}

function NavRow({ active, icon: Icon, label, count, alert, onClick }: {
  active: boolean; icon: typeof Inbox; label: string; count?: number; alert?: boolean; onClick: () => void;
}) {
  return (
    <button onClick={onClick} data-testid="ws-basket"
            className={cn("flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-[13px] transition-colors",
                          active ? "bg-primary/10 font-semibold text-primary" : "text-foreground/80 hover:bg-muted")}>
      <Icon className={cn("size-4 shrink-0", active ? "text-primary" : "text-muted-foreground")} />
      <span className="truncate">{label}</span>
      {count !== undefined && (
        <span className={cn("ml-auto min-w-[1.5rem] rounded-full px-1.5 py-0.5 text-center text-[11px] font-semibold tabular-nums",
                            alert && count ? "bg-red-500 text-white" : active ? "bg-primary/15 text-primary" : "bg-muted text-muted-foreground")}>{count}</span>
      )}
    </button>
  );
}

function SourceTitle({ source }: { source: Source }) {
  if (source.kind === "basket") return <h1 className="truncate text-lg font-semibold tracking-tight">{t(BASKET_META[source.key].label)}</h1>;
  if (source.kind === "view") return <h1 className="truncate text-lg font-semibold tracking-tight">{source.name}</h1>;
  return (
    <h1 className="flex min-w-0 items-center gap-1.5 text-lg font-semibold tracking-tight">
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

function StatePill({ st, compact }: { st?: WfState; compact?: boolean }) {
  if (!st) return <span className="text-xs text-muted-foreground">—</span>;
  const color = st.color || "#3b82f6";
  return (
    <div className={cn("flex min-w-0 gap-0.5", compact ? "flex-row flex-wrap items-center gap-x-2" : "flex-col")}>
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
          <DocumentActionsMenu id={d.id} label={false} />
        </div>
      </div>
      <CardPreview id={d.id} mime={d.mime_type} pages={d.page_count} />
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

/** First-page preview of the selected document (PDF and images), linking to the viewer. */
function CardPreview({ id, mime, pages }: { id: string; mime: string; pages: number | null }) {
  const [url, setUrl] = useState<string | null>(null);
  const previewable = (mime === "application/pdf" && !!pages) || mime.startsWith("image/");
  useEffect(() => {
    setUrl(null);
    if (!previewable) return;
    let live = true, made: string | null = null;
    fetchBlob(`/documents/${id}/pages/1/thumbnail`, { width: 480 })
      .then((b) => { if (live) { made = URL.createObjectURL(b); setUrl(made); } }).catch(() => undefined);
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [id, previewable]);
  if (!previewable) return null;
  return (
    <Link to={`/documents/${id}`} className="group relative mx-5 mt-3 block h-44 overflow-hidden rounded-xl border bg-muted/40" aria-label={t("Ouvrir dans la visionneuse")}>
      {url ? <img src={url} alt="" className="h-full w-full object-cover object-top transition group-hover:scale-[1.02]" />
           : <Skeleton className="h-full w-full" />}
      <span className="absolute inset-x-0 bottom-0 flex items-center justify-between bg-gradient-to-t from-black/60 to-transparent px-3 pb-2 pt-6 text-xs font-medium text-white">
        <span>{pages ? `${pages} ${t("page(s)")}` : t("Aperçu")}</span>
        <span className="inline-flex items-center gap-1 opacity-0 transition group-hover:opacity-100"><Eye className="size-3.5" /> {t("Ouvrir")}</span>
      </span>
    </Link>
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
