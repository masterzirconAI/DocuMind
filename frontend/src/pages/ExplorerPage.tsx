/**
 * Explorateur documentaire — three ways to look at the same documents, chosen by each person (remembered):
 *  - « Liste détaillée » (default): collections, a table with the useful information of each document (type, key
 *    metadata, date, status, workflow). Selecting a row opens its « dossier »: preview, information and every
 *    attached document (parent, attachments, relations, same binder).
 *  - « Explorateur »: folder tree, document cards, the same dossier panel.
 *  - « Tableau de bord »: figures of the folder, sub-folders and recent documents, with a quick preview.
 */
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowRight, CheckCircle2, ChevronRight, Clock, Download, Eye, File, FileImage, FileSpreadsheet, FileText, FileType2, Folder as FolderIcon,
  FolderPlus, GitBranch, HardDrive, Home, LayoutDashboard, LayoutGrid, Link2, Paperclip, Plus, Rows3, Search, Share2, Sparkles, Trash2,
  Upload, X, FolderInput, Layers, History, Info,
} from "lucide-react";
import { api, downloadFile, fetchBlob } from "@/api/client";
import { t } from "@/i18n";
import { useCan } from "@/stores/session";
import { useDocument, useDocuments, useFolders, useInvalidateDocs } from "@/hooks/queries";
import type { DocumentStatus, DocumentSummary, Folder } from "@/types/api";
import { cn, formatBytes, formatDate, timeAgo } from "@/utils/format";
import { Button, Input, Select, Skeleton, Spinner } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { DocumentStatusBadge } from "@/components/StatusBadge";
import { FolderTree } from "@/features/FolderTree";
import { UploadDialog } from "@/features/UploadDialog";
import { ShareDialog, type ShareTarget } from "@/features/sharing/ShareDialog";
import { HistoryPanel } from "@/features/viewer/CollabPanels";
import { WorkflowPanel } from "@/features/viewer/WorkflowPanel";
import { LaunchVictor } from "@/features/victor/LaunchVictor";
import { moveDocuments, startDocDrag } from "@/features/documents/dnd";
import { DocumentActionsMenu } from "@/features/documents/DocumentActionsMenu";

type Layout = "list" | "explorer" | "dashboard";
type KeyMeta = Record<string, { label: string; value: string }[]>;
type WfState = { workflow: string; label: string; color: string | null };
type Stats = { total: number; size: number; by_status: Record<string, number>; published_pct: number };
type Dossier = {
  parent: DocumentSummary | null; children: DocumentSummary[]; count: number;
  relations: { relation_type: string; direction: string; document: DocumentSummary }[];
  binder: { name: string; documents: DocumentSummary[] } | null;
};

const LAYOUTS: { value: Layout; label: string; icon: typeof Rows3 }[] = [
  { value: "list", label: "Liste détaillée", icon: Rows3 },
  { value: "explorer", label: "Explorateur", icon: LayoutGrid },
  { value: "dashboard", label: "Tableau de bord", icon: LayoutDashboard },
];
const TABS: { value: string; label: string }[] = [
  { value: "", label: "Tous" }, { value: "pending_validation", label: "À valider" }, { value: "processing", label: "En traitement" },
  { value: "published", label: "Validés" }, { value: "rejected", label: "Rejetés" },
];
const RELATION: Record<string, string> = {
  related: "Lié", parent_of: "Contient", replaces: "Remplace", translated_to: "Traduction", duplicate_of: "Doublon",
  attachment: "Pièce jointe", answers: "Répond à",
};
const KEY = "filewit-explorer-layout";
const lang = () => ((document.documentElement.lang || "fr").startsWith("en") ? "en-GB" : "fr-FR");

export function fileIcon(mime: string): { Icon: typeof File; tone: string } {
  if (mime === "application/pdf") return { Icon: FileType2, tone: "bg-rose-500/10 text-rose-600" };
  if (mime.startsWith("image/")) return { Icon: FileImage, tone: "bg-violet-500/10 text-violet-600" };
  if (mime.includes("sheet") || mime.includes("excel") || mime === "text/csv") return { Icon: FileSpreadsheet, tone: "bg-emerald-500/10 text-emerald-600" };
  if (mime.includes("word") || mime.startsWith("text/")) return { Icon: FileText, tone: "bg-sky-500/10 text-sky-600" };
  return { Icon: File, tone: "bg-slate-500/10 text-slate-600" };
}

function FileTile({ mime, size = "md" }: { mime: string; size?: "sm" | "md" | "lg" }) {
  const { Icon, tone } = fileIcon(mime);
  const s = { sm: "size-8 rounded-lg [&>svg]:size-4", md: "size-10 rounded-xl [&>svg]:size-5", lg: "size-14 rounded-2xl [&>svg]:size-7" }[size];
  return <span className={cn("flex shrink-0 items-center justify-center", tone, s)}><Icon /></span>;
}

export default function ExplorerPage() {
  const can = useCan();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const invalidate = useInvalidateDocs();
  const [params, setParams] = useSearchParams();
  const folderId = params.get("folder") || undefined;
  const [layout, setLayoutState] = useState<Layout>(() => { try { return (localStorage.getItem(KEY) as Layout) || "list"; } catch { return "list"; } });
  const setLayout = (l: Layout) => { setLayoutState(l); try { localStorage.setItem(KEY, l); } catch { /* private mode */ } };
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("updated_at");
  const [selected, setSelected] = useState<string | null>(null);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [uploadOpen, setUploadOpen] = useState(false);
  const [dropped, setDropped] = useState<{ files: File[]; folder: string | null } | null>(null);
  const [newFolder, setNewFolder] = useState(false);
  const [share, setShare] = useState<ShareTarget | null>(null);
  const [moving, setMoving] = useState<string[] | null>(null);
  const goFolder = (id: string | null) => { const n = new URLSearchParams(params); if (id) n.set("folder", id); else n.delete("folder"); setParams(n, { replace: true }); setChecked(new Set()); };

  const folders = useFolders();
  const all = folders.data ?? [];
  const docs = useDocuments({ folder_id: folderId, recursive: folderId ? true : undefined, status: status || undefined, q: q || undefined,
                              sort: q ? "relevance" : sort, order: sort === "title" ? "asc" : "desc", page_size: 50 } as never);
  const items = useMemo(() => docs.data?.items ?? [], [docs.data]);
  const ids = items.map((d) => d.id);
  const stats = useQuery({ queryKey: ["explorer", "stats", folderId ?? ""], queryFn: () => api<Stats>("/explorer/stats", { query: { folder_id: folderId } }) });
  const meta = useQuery({ queryKey: ["explorer", "meta", ids], enabled: ids.length > 0 && layout === "list", placeholderData: (p) => p,
                          queryFn: () => api<KeyMeta>("/explorer/key-metadata", { method: "POST", body: { ids } }) });
  const states = useQuery({ queryKey: ["explorer", "wf", ids], enabled: ids.length > 0 && can("workflow:read"), placeholderData: (p) => p,
                            queryFn: () => api<Record<string, WfState>>("/workspace/states", { method: "POST", body: { ids } }) });
  useEffect(() => { if (selected && !ids.includes(selected) && layout !== "dashboard") setSelected(null); }, [ids.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

  const current = all.find((f) => f.id === folderId);
  const path = useMemo(() => {
    const out: Folder[] = []; let f = current;
    while (f) { out.unshift(f); f = all.find((x) => x.id === f!.parent_id); }
    return out;
  }, [current, all]);
  const roots = all.filter((f) => !f.parent_id);
  const subfolders = all.filter((f) => (f.parent_id ?? null) === (folderId ?? null));
  const toggle = (id: string) => setChecked((c) => { const n = new Set(c); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const chosen = items.filter((d) => checked.has(d.id));

  const trash = async (list: DocumentSummary[]) => {
    const r = await Promise.allSettled(list.map((d) => api(`/documents/${d.id}`, { method: "DELETE" })));
    const ok = r.filter((x) => x.status === "fulfilled").length;
    if (ok) toast.success(`${ok} ${t("document(s) placé(s) dans la corbeille")}`);
    setChecked(new Set()); setSelected(null); invalidate(); qc.invalidateQueries({ queryKey: ["explorer"] });
  };

  const header = (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-[26px] font-semibold tracking-tight">{t("Explorateur documentaire")}</h1>
        <p className="mt-0.5 text-sm text-muted-foreground">{t("Parcourez, classez et retrouvez vos documents. Sélectionnez une ligne pour ouvrir son dossier.")}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {can("document:create") && <Button variant="outline" onClick={() => setUploadOpen(true)}><Upload className="size-4" /> {t("Importer")}</Button>}
        {can("folder:create") && <Button variant="outline" onClick={() => setNewFolder(true)}><FolderPlus className="size-4" /> {t("Nouveau dossier")}</Button>}
        {can("document:create") && <Button onClick={() => navigate("/write")}><Plus className="size-4" /> {t("Nouveau document")}</Button>}
      </div>
    </div>
  );

  const layoutSwitch = (
    <div role="tablist" aria-label={t("Affichage")} className="inline-flex rounded-xl border bg-card p-1 shadow-sm" data-testid="explorer-layouts">
      {LAYOUTS.map(({ value, label, icon: I }) => (
        <button key={value} role="tab" aria-selected={layout === value} onClick={() => setLayout(value)} data-testid={`layout-${value}`}
                className={cn("inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition",
                              layout === value ? "gradient-brand text-white shadow-sm" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>
          <I className="size-4" /> {t(label)}{value === "list" && <span className={cn("ml-1 rounded px-1 text-[10px]", layout === value ? "bg-white/20" : "bg-muted")}>{t("défaut")}</span>}
        </button>
      ))}
    </div>
  );

  const crumbs = (
    <nav className="flex min-w-0 flex-wrap items-center gap-1 text-sm" aria-label={t("Fil d'Ariane")}>
      <button onClick={() => goFolder(null)} className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1 text-muted-foreground hover:bg-muted hover:text-foreground"><Home className="size-4" /> {t("Tous les documents")}</button>
      {path.map((f, i) => (
        <span key={f.id} className="inline-flex items-center gap-1">
          <ChevronRight className="size-3.5 text-muted-foreground" />
          <button onClick={() => goFolder(f.id)} className={cn("rounded-md px-1.5 py-1", i === path.length - 1 ? "font-semibold" : "text-muted-foreground hover:bg-muted hover:text-foreground")}>{f.name}</button>
        </span>
      ))}
    </nav>
  );

  const toolbar = (
    <div className="flex flex-wrap items-center gap-2">
      <div className="min-w-[220px] flex-1"><Input icon={Search} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Rechercher dans ce dossier (titre, contenu, métadonnées)…")} /></div>
      <Select value={sort} onChange={(e) => setSort(e.target.value)} className="w-48" aria-label={t("Trier par")}>
        <option value="updated_at">{t("Modifiés récemment")}</option>
        <option value="created_at">{t("Déposés récemment")}</option>
        <option value="title">{t("Nom (A → Z)")}</option>
      </Select>
    </div>
  );

  const tabs = (
    <div className="flex gap-1 overflow-x-auto" role="tablist">
      {TABS.map((x) => {
        const n = x.value ? stats.data?.by_status[x.value] : stats.data?.total;
        return (
          <button key={x.value} role="tab" aria-selected={status === x.value} onClick={() => setStatus(x.value)}
                  className={cn("inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition",
                                status === x.value ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted")}>
            {t(x.label)}{n != null && <span className={cn("tabular-nums", status === x.value ? "opacity-80" : "opacity-60")}>{n}</span>}
          </button>
        );
      })}
    </div>
  );

  const panel = selected && (
    <aside className="w-full shrink-0 xl:w-[400px]">
      <div className="sticky top-4"><DossierPanel id={selected} onSelect={setSelected} onClose={() => setSelected(null)} /></div>
    </aside>
  );

  return (
    <div className="space-y-5" data-testid="explorer">
      {layout !== "dashboard" && header}
      <div className="flex flex-wrap items-center justify-between gap-3">
        {layoutSwitch}
        {layout !== "dashboard" && crumbs}
      </div>

      {/* ---------------------------------------------------------------- DEFAULT: detailed list */}
      {layout === "list" && (
        <>
          <KpiStrip stats={stats.data} />
          <div className="flex flex-col gap-5 xl:flex-row xl:items-start">
            <aside className="w-full shrink-0 rounded-2xl border bg-card p-3 xl:w-60" data-testid="collections">
              <div className="mb-2 px-2 text-xs font-semibold text-muted-foreground">{t("Collections")}</div>
              <button onClick={() => goFolder(null)} className={cn("flex w-full items-center gap-2.5 rounded-lg px-2 py-2 text-sm", !folderId ? "bg-primary/10 font-semibold text-primary" : "hover:bg-muted")}>
                <Layers className="size-4" /> <span className="flex-1 text-left">{t("Tous les documents")}</span>
              </button>
              {roots.map((f, i) => (
                <button key={f.id} onClick={() => goFolder(f.id)}
                        className={cn("flex w-full items-center gap-2.5 rounded-lg px-2 py-2 text-sm", path[0]?.id === f.id ? "bg-primary/10 font-semibold text-primary" : "hover:bg-muted")}>
                  <span className={cn("flex size-6 items-center justify-center rounded-md text-white", ["bg-sky-500", "bg-amber-500", "bg-violet-500", "bg-emerald-500", "bg-rose-500", "bg-indigo-500"][i % 6])}><FolderIcon className="size-3.5" /></span>
                  <span className="flex-1 truncate text-left">{f.name}</span>
                  <span className="text-xs tabular-nums text-muted-foreground">{f.document_count}</span>
                </button>
              ))}
            </aside>
            <section className="min-w-0 flex-1 overflow-hidden rounded-2xl border bg-card">
              <div className="space-y-3 border-b p-4">
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-semibold">{current?.name ?? t("Tous les documents")}</h2>
                  <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">{docs.data?.total ?? "…"}</span>
                </div>
                {toolbar}
                {tabs}
              </div>
              <DocTable items={items} loading={docs.isLoading} meta={meta.data} states={states.data} selected={selected} checked={checked}
                        onSelect={setSelected} onToggle={toggle} onToggleAll={(on) => setChecked(on ? new Set(ids) : new Set())} onOpen={(id) => navigate(`/documents/${id}`)} />
            </section>
            {panel}
          </div>
        </>
      )}

      {/* ---------------------------------------------------------------- OPTION 1: explorer */}
      {layout === "explorer" && (
        <div className="flex flex-col gap-5 xl:flex-row xl:items-start">
          <aside className="w-full shrink-0 rounded-2xl border bg-card p-3 xl:w-64">
            <FolderTree selected={folderId ?? null} onSelect={goFolder}
                        onDropFiles={can("document:create") ? (files, folder) => { setDropped({ files, folder }); setUploadOpen(true); } : undefined} />
          </aside>
          <section className="min-w-0 flex-1 space-y-4 rounded-2xl border bg-card p-5">
            <div className="flex items-center gap-4">
              <span className="flex size-14 items-center justify-center rounded-2xl bg-amber-400/15 text-amber-500"><FolderIcon className="size-8 fill-amber-400/60" /></span>
              <div className="min-w-0 flex-1">
                <h2 className="truncate text-xl font-semibold">{current?.name ?? t("Tous les documents")}</h2>
                <p className="text-sm text-muted-foreground">{stats.data?.total ?? "…"} {t("documents")} · {formatBytes(stats.data?.size ?? 0)}</p>
              </div>
            </div>
            {toolbar}
            {tabs}
            {subfolders.length > 0 && (
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 2xl:grid-cols-4">
                {subfolders.map((f) => (
                  <button key={f.id} onClick={() => goFolder(f.id)} className="flex items-center gap-2.5 rounded-xl border bg-background px-3 py-2.5 text-left text-sm transition hover:border-primary/40 hover:shadow-sm">
                    <FolderIcon className="size-5 shrink-0 fill-amber-400/70 text-amber-500" />
                    <span className="min-w-0 flex-1 truncate font-medium">{f.name}</span>
                    <span className="text-xs tabular-nums text-muted-foreground">{f.document_count}</span>
                  </button>
                ))}
              </div>
            )}
            <CardGrid items={items} loading={docs.isLoading} selected={selected} checked={checked} onSelect={setSelected} onToggle={toggle} onOpen={(id) => navigate(`/documents/${id}`)} />
          </section>
          {panel}
        </div>
      )}

      {/* ---------------------------------------------------------------- OPTION 2: dashboard */}
      {layout === "dashboard" && (
        <>
          <section className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-indigo-950 via-blue-900 to-violet-800 px-7 py-7 text-white shadow-xl">
            <div className="pointer-events-none absolute -right-16 -top-24 size-72 rounded-full bg-violet-500/30 blur-3xl" aria-hidden="true" />
            <div className="pointer-events-none absolute bottom-0 right-40 size-48 rounded-full bg-sky-400/20 blur-3xl" aria-hidden="true" />
            <div className="relative flex flex-wrap items-start justify-between gap-4">
              <div>
                <h1 className="text-[28px] font-semibold tracking-tight">{current?.name ?? t("Centre documentaire")}</h1>
                <p className="mt-1 text-sm text-white/75">{t("Vos documents, leurs chiffres et ce qui a bougé récemment.")}</p>
                <div className="mt-3 text-white/80 [&_button]:text-white/80 [&_button:hover]:bg-white/10 [&_button:hover]:text-white">{crumbs}</div>
              </div>
              <div className="flex flex-wrap gap-2">
                {can("document:create") && <Button variant="outline" className="border-white/30 bg-white/10 text-white hover:bg-white/20" onClick={() => setUploadOpen(true)}><Upload className="size-4" /> {t("Importer")}</Button>}
                {can("folder:create") && <Button variant="outline" className="border-white/30 bg-white/10 text-white hover:bg-white/20" onClick={() => setNewFolder(true)}><FolderPlus className="size-4" /> {t("Nouveau dossier")}</Button>}
              </div>
            </div>
            <div className="relative mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {kpis(stats.data).map(({ label, value, icon: I }) => (
                <div key={label} className="flex items-center gap-3 rounded-2xl border border-white/15 bg-white/10 px-4 py-3 backdrop-blur">
                  <span className="flex size-10 items-center justify-center rounded-xl bg-white/15"><I className="size-5" /></span>
                  <span><span className="block text-xl font-semibold tabular-nums">{value}</span><span className="block text-xs text-white/70">{label}</span></span>
                </div>
              ))}
            </div>
          </section>
          <div className="flex flex-col gap-5 xl:flex-row xl:items-start">
            <div className="min-w-0 flex-1 space-y-5">
              <section className="rounded-2xl border bg-card p-5">
                <h2 className="mb-3 text-base font-semibold">{t("Dossiers")} <span className="text-muted-foreground">({subfolders.length})</span></h2>
                {subfolders.length ? (
                  <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-4">
                    {subfolders.map((f, i) => (
                      <button key={f.id} onClick={() => goFolder(f.id)} className="rounded-2xl border bg-background p-4 text-left transition hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-md">
                        <FolderIcon className={cn("size-10", ["fill-violet-400 text-violet-500", "fill-sky-400 text-sky-500", "fill-amber-400 text-amber-500", "fill-emerald-400 text-emerald-500"][i % 4])} />
                        <div className="mt-3 truncate font-semibold">{f.name}</div>
                        <div className="text-xs text-muted-foreground">{f.document_count} {t("documents")}</div>
                      </button>
                    ))}
                  </div>
                ) : <p className="text-sm text-muted-foreground">{t("Aucun sous-dossier ici.")}</p>}
              </section>
              <section className="rounded-2xl border bg-card p-5">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-base font-semibold">{t("Documents récents")}</h2>
                  <button onClick={() => setLayout("list")} className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline">{t("Voir tout")} <ArrowRight className="size-3.5" /></button>
                </div>
                <CardGrid items={items.slice(0, 8)} loading={docs.isLoading} selected={selected} checked={checked} onSelect={setSelected} onToggle={toggle} onOpen={(id) => navigate(`/documents/${id}`)} />
              </section>
            </div>
            <aside className="w-full shrink-0 xl:w-[380px]">
              <div className="sticky top-4">
                {selected ? <DossierPanel id={selected} onSelect={setSelected} onClose={() => setSelected(null)} />
                  : <div className="rounded-2xl border bg-card p-6 text-center text-sm text-muted-foreground"><Eye className="mx-auto mb-2 size-6" />{t("Aperçu rapide : choisissez un document.")}</div>}
              </div>
            </aside>
          </div>
        </>
      )}

      {/* ---------------------------------------------------------------- selection actions */}
      {chosen.length > 0 && (
        <div className="fixed inset-x-0 bottom-6 z-30 flex justify-center px-4" data-testid="selection-bar">
          <div className="flex flex-wrap items-center gap-1.5 rounded-2xl border bg-card/95 p-2 shadow-2xl backdrop-blur">
            <span className="px-2 text-sm font-semibold">{chosen.length} {t("sélectionné(s)")}</span>
            {chosen.length === 1 && <Button size="sm" variant="outline" onClick={() => navigate(`/documents/${chosen[0].id}`)}><Eye className="size-4" /> {t("Ouvrir")}</Button>}
            {can("document:download") && <Button size="sm" variant="outline" onClick={() => chosen.forEach((d) => downloadFile(`/documents/${d.id}/download`, d.original_file_name).catch((e) => toast.error((e as Error).message)))}><Download className="size-4" /> {t("Télécharger")}</Button>}
            {can("document:share") && <Button size="sm" variant="outline" onClick={() => setShare({ kind: "documents", documents: chosen.map((d) => ({ id: d.id, title: d.title })) })}><Share2 className="size-4" /> {t("Partager")}</Button>}
            {can("document:update") && <Button size="sm" variant="outline" onClick={() => setMoving(chosen.map((d) => d.id))}><FolderInput className="size-4" /> {t("Déplacer")}</Button>}
            {can("document:delete") && <Button size="sm" variant="outline" className="border-destructive/40 text-destructive hover:bg-destructive/10" onClick={() => trash(chosen)}><Trash2 className="size-4" /> {t("Supprimer")}</Button>}
            <button onClick={() => setChecked(new Set())} className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted" aria-label={t("Désélectionner")}><X className="size-4" /></button>
          </div>
        </div>
      )}

      <UploadDialog open={uploadOpen} onOpenChange={(o) => { setUploadOpen(o); if (!o) { setDropped(null); qc.invalidateQueries({ queryKey: ["explorer"] }); } }}
                    defaultFolder={dropped ? dropped.folder : folderId ?? null} initialFiles={dropped?.files ?? null} />
      <ShareDialog target={share} onClose={() => { setShare(null); setChecked(new Set()); }} />
      {newFolder && <NewFolderDialog parent={folderId ?? null} parentName={current?.name} onClose={() => setNewFolder(false)} onCreated={(id) => { setNewFolder(false); goFolder(id); }} />}
      {moving && <MoveDialog ids={moving} folders={all} onClose={() => setMoving(null)} onMoved={() => { setMoving(null); setChecked(new Set()); qc.invalidateQueries({ queryKey: ["explorer"] }); }} />}
    </div>
  );
}

function kpis(s?: Stats) {
  return [
    { label: t("Documents"), value: s ? s.total.toLocaleString(lang()) : "…", icon: FileText },
    { label: t("Volume"), value: s ? formatBytes(s.size) : "…", icon: HardDrive },
    { label: t("Validés"), value: s ? `${s.published_pct} %` : "…", icon: CheckCircle2 },
    { label: t("En traitement"), value: s ? ((s.by_status.processing ?? 0) + (s.by_status.uploaded ?? 0) + (s.by_status.pending_validation ?? 0)).toLocaleString(lang()) : "…", icon: Clock },
  ];
}

function KpiStrip({ stats }: { stats?: Stats }) {
  const tones = ["bg-blue-500/10 text-blue-600", "bg-violet-500/10 text-violet-600", "bg-emerald-500/10 text-emerald-600", "bg-amber-500/10 text-amber-600"];
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" data-testid="kpis">
      {kpis(stats).map(({ label, value, icon: I }, i) => (
        <div key={label} className="flex items-center gap-3 rounded-2xl border bg-card px-4 py-3.5">
          <span className={cn("flex size-11 items-center justify-center rounded-xl", tones[i])}><I className="size-5" /></span>
          <span><span className="block text-xl font-semibold tabular-nums">{value}</span><span className="block text-xs text-muted-foreground">{label}</span></span>
        </div>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ list (default) */
function DocTable({ items, loading, meta, states, selected, checked, onSelect, onToggle, onToggleAll, onOpen }: {
  items: DocumentSummary[]; loading: boolean; meta?: KeyMeta; states?: Record<string, WfState>; selected: string | null; checked: Set<string>;
  onSelect: (id: string) => void; onToggle: (id: string) => void; onToggleAll: (on: boolean) => void; onOpen: (id: string) => void;
}) {
  if (loading) return <div className="space-y-2 p-4">{Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-12" />)}</div>;
  if (!items.length) return <EmptyBox />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[760px] text-sm" data-testid="explorer-table">
        <thead className="bg-muted/40 text-left text-xs font-medium text-muted-foreground">
          <tr>
            <th className="w-10 py-2.5 pl-4"><input type="checkbox" aria-label={t("Tout sélectionner")} checked={items.length > 0 && items.every((d) => checked.has(d.id))} onChange={(e) => onToggleAll(e.target.checked)} /></th>
            <th className="px-3 py-2.5">{t("Nom du document")}</th>
            <th className="px-3 py-2.5">{t("Informations")}</th>
            <th className="w-28 px-3 py-2.5">{t("Date")}</th>
            <th className="w-32 px-3 py-2.5">{t("Statut")}</th>
            <th className="w-40 px-3 py-2.5">{t("Workflow")}</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {items.map((d) => {
            const active = d.id === selected;
            const m = meta?.[d.id] ?? [];
            const wf = states?.[d.id];
            return (
              <tr key={d.id} onClick={() => onSelect(d.id)} onDoubleClick={() => onOpen(d.id)} draggable onDragStart={(e) => startDocDrag(e, d.id, d.title, checked)}
                  className={cn("cursor-pointer transition-colors", active ? "bg-primary/[0.07] shadow-[inset_3px_0_0] shadow-primary" : "hover:bg-muted/40")} data-testid="explorer-row">
                <td className="py-3 pl-4" onClick={(e) => e.stopPropagation()}><input type="checkbox" aria-label={t("Sélectionner")} checked={checked.has(d.id)} onChange={() => onToggle(d.id)} /></td>
                <td className="max-w-0 px-3 py-3">
                  <div className="flex items-center gap-3">
                    <FileTile mime={d.mime_type} size="sm" />
                    <div className="min-w-0">
                      <div className={cn("truncate", active ? "font-semibold" : "font-medium")}>{d.title}</div>
                      <div className="flex items-center gap-1.5 truncate text-xs text-muted-foreground">
                        {d.document_type ? <><span className="size-2 shrink-0 rounded-sm" style={{ background: d.document_type.color || "hsl(var(--muted-foreground))" }} />{d.document_type.name}</> : <i>{t("Non classé")}</i>}
                        <span className="opacity-40">•</span>{formatBytes(d.file_size)}
                      </div>
                    </div>
                  </div>
                </td>
                <td className="max-w-0 px-3 py-3">
                  {m.length ? (
                    <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs">
                      {m.slice(0, 2).map((x) => <span key={x.label} className="truncate"><span className="text-muted-foreground">{x.label} : </span><span className="font-medium">{x.value}</span></span>)}
                    </div>
                  ) : <span className="text-xs text-muted-foreground">—</span>}
                </td>
                <td className="px-3 py-3 text-xs text-muted-foreground">{formatDate(d.created_at)}</td>
                <td className="px-3 py-3"><DocumentStatusBadge status={d.status as DocumentStatus} /></td>
                <td className="px-3 py-3">
                  {wf ? <span className="inline-flex max-w-full items-center gap-1.5 truncate rounded-full border px-2 py-0.5 text-xs font-medium" style={{ borderColor: `${wf.color || "#6366f1"}55`, color: wf.color || "#6366f1", background: `${wf.color || "#6366f1"}12` }}>
                    <GitBranch className="size-3 shrink-0" /><span className="truncate">{wf.label}</span></span> : <span className="text-xs text-muted-foreground">—</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/* ------------------------------------------------------------------ cards */
function CardGrid({ items, loading, selected, checked, onSelect, onToggle, onOpen }: {
  items: DocumentSummary[]; loading: boolean; selected: string | null; checked: Set<string>;
  onSelect: (id: string) => void; onToggle: (id: string) => void; onOpen: (id: string) => void;
}) {
  if (loading) return <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-4">{Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-44 rounded-2xl" />)}</div>;
  if (!items.length) return <EmptyBox />;
  return (
    <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-4" data-testid="explorer-cards">
      {items.map((d) => (
        <div key={d.id} onClick={() => onSelect(d.id)} onDoubleClick={() => onOpen(d.id)} draggable onDragStart={(e) => startDocDrag(e, d.id, d.title, checked)}
             className={cn("group relative flex cursor-pointer flex-col items-center rounded-2xl border bg-background px-3 pb-3 pt-4 text-center transition hover:-translate-y-0.5 hover:shadow-md",
                           d.id === selected ? "border-primary/60 bg-primary/[0.04] shadow-[0_0_0_3px_hsl(var(--primary)/0.12)]" : "hover:border-primary/30")} data-testid="explorer-card">
          <span className="absolute left-3 top-3" onClick={(e) => e.stopPropagation()}>
            <input type="checkbox" aria-label={t("Sélectionner")} checked={checked.has(d.id)} onChange={() => onToggle(d.id)}
                   className={cn("transition", checked.has(d.id) ? "opacity-100" : "opacity-0 group-hover:opacity-100")} />
          </span>
          <FileTile mime={d.mime_type} size="lg" />
          <div className="mt-3 w-full truncate text-sm font-semibold" title={d.title}>{d.title}</div>
          <div className="mt-0.5 text-xs text-muted-foreground">{formatDate(d.created_at)} · {formatBytes(d.file_size)}</div>
          <div className="mt-2.5"><DocumentStatusBadge status={d.status as DocumentStatus} /></div>
        </div>
      ))}
    </div>
  );
}

function EmptyBox() {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <span className="flex size-14 items-center justify-center rounded-2xl border bg-muted/40"><FolderIcon className="size-6 text-muted-foreground" /></span>
      <p className="mt-3 text-sm font-medium">{t("Aucun document ici")}</p>
      <p className="text-xs text-muted-foreground">{t("Changez de dossier ou de filtre, ou glissez des fichiers sur un dossier pour les y déposer.")}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ the document's dossier */
function Thumb({ id, mime, pages }: { id: string; mime: string; pages: number | null }) {
  const [url, setUrl] = useState<string | null>(null);
  const ok = (mime === "application/pdf" && !!pages) || mime.startsWith("image/");
  useEffect(() => {
    setUrl(null);
    if (!ok) return;
    let live = true, made: string | null = null;
    fetchBlob(`/documents/${id}/pages/1/thumbnail`, { width: 480 }).then((b) => { if (live) { made = URL.createObjectURL(b); setUrl(made); } }).catch(() => undefined);
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [id, ok]);
  if (!ok) return <div className="flex h-40 items-center justify-center rounded-xl border bg-muted/30"><FileTile mime={mime} size="lg" /></div>;
  return (
    <Link to={`/documents/${id}`} className="group relative block h-48 overflow-hidden rounded-xl border bg-muted/30">
      {url ? <img src={url} alt="" className="h-full w-full object-cover object-top" /> : <Skeleton className="h-full w-full" />}
      <span className="absolute inset-x-0 bottom-0 flex justify-between bg-gradient-to-t from-black/60 to-transparent px-3 pb-2 pt-6 text-xs font-medium text-white">
        <span>{pages ? `${pages} ${t("page(s)")}` : t("Aperçu")}</span><span className="opacity-0 transition group-hover:opacity-100">{t("Ouvrir")}</span>
      </span>
    </Link>
  );
}

function DossierPanel({ id, onSelect, onClose }: { id: string; onSelect: (id: string) => void; onClose: () => void }) {
  const can = useCan();
  const doc = useDocument(id);
  const dossier = useQuery({ queryKey: ["explorer", "dossier", id], queryFn: () => api<Dossier>(`/explorer/documents/${id}/dossier`) });
  const [tab, setTab] = useState<"dossier" | "info" | "workflow" | "activity">("dossier");
  const d = doc.data;
  if (!d) return <div className="space-y-3 rounded-2xl border bg-card p-5"><Skeleton className="h-6 w-2/3" /><Skeleton className="h-40" /><Skeleton className="h-24" /></div>;
  const fields = d.metadata.filter((m) => m.value !== null && m.value !== "" && !m.sensitive).slice(0, 6);
  const groups: { title: string; icon: typeof Paperclip; docs: { d: DocumentSummary; tag?: string }[] }[] = [];
  if (dossier.data?.parent) groups.push({ title: t("Document principal"), icon: FileText, docs: [{ d: dossier.data.parent }] });
  if (dossier.data?.children.length) groups.push({ title: t("Pièces attachées"), icon: Paperclip, docs: dossier.data.children.map((c) => ({ d: c })) });
  if (dossier.data?.relations.length) groups.push({ title: t("Documents liés"), icon: Link2, docs: dossier.data.relations.map((r) => ({ d: r.document, tag: RELATION[r.relation_type] ?? r.relation_type })) });
  if (dossier.data?.binder?.documents.length) groups.push({ title: `${t("Même classeur")} · ${dossier.data.binder.name}`, icon: Layers, docs: dossier.data.binder.documents.map((x) => ({ d: x })) });
  return (
    <div className="overflow-hidden rounded-2xl border bg-card" data-testid="dossier-panel">
      <div className="flex items-start gap-3 border-b px-4 py-3">
        <FileTile mime={d.mime_type} />
        <div className="min-w-0 flex-1">
          <h2 className="line-clamp-2 text-sm font-semibold leading-snug">{d.title}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-1.5"><DocumentStatusBadge status={d.status} />{d.document_type && <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary">{d.document_type.name}</span>}</div>
        </div>
        <button onClick={onClose} className="rounded-md p-1 text-muted-foreground hover:bg-muted" aria-label={t("Fermer")}><X className="size-4" /></button>
      </div>
      <div className="space-y-4 p-4">
        <Thumb id={d.id} mime={d.mime_type} pages={d.page_count} />
        <div className="flex gap-2">
          <Button size="sm" asChild className="flex-1"><Link to={`/documents/${d.id}`}><Eye className="size-4" /> {t("Ouvrir")}</Link></Button>
          {can("document:download") && <Button size="sm" variant="outline" aria-label={t("Télécharger")} onClick={() => downloadFile(`/documents/${d.id}/download`, d.original_file_name).catch((e) => toast.error((e as Error).message))}><Download className="size-4" /></Button>}
          <LaunchVictor compact label={t("Victor")} context={{ module: t("Explorateur"), label: d.title, entity_type: "document", entity_id: d.id }} />
          <DocumentActionsMenu id={d.id} label={false} />
        </div>
        <div className="grid grid-cols-4 gap-1 rounded-xl bg-muted/50 p-1 text-xs font-medium" role="tablist">
          {([["dossier", t("Dossier"), Paperclip], ["info", t("Infos"), Info], ["workflow", t("Workflow"), GitBranch], ["activity", t("Activité"), History]] as const).map(([v, l, I]) => (
            <button key={v} role="tab" aria-selected={tab === v} onClick={() => setTab(v)} data-testid={`dossier-tab-${v}`}
                    className={cn("inline-flex items-center justify-center gap-1 rounded-lg py-1.5", tab === v ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
              <I className="size-3.5" /> {l}{v === "dossier" && !!dossier.data?.count && <span className="rounded-full bg-primary px-1.5 text-[10px] text-primary-foreground">{dossier.data.count}</span>}
            </button>
          ))}
        </div>
        {tab === "dossier" && (
          dossier.isLoading ? <Spinner /> : groups.length ? (
            <div className="space-y-4" data-testid="dossier-docs">
              {groups.map((g) => (
                <div key={g.title}>
                  <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-muted-foreground"><g.icon className="size-3.5" /> {g.title}</div>
                  <ul className="space-y-1.5">
                    {g.docs.map(({ d: x, tag }) => (
                      <li key={x.id}>
                        <button onClick={() => onSelect(x.id)} className="flex w-full items-center gap-2.5 rounded-xl border bg-background px-2.5 py-2 text-left transition hover:border-primary/40">
                          <FileTile mime={x.mime_type} size="sm" />
                          <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{x.title}</span>
                            <span className="block truncate text-[11px] text-muted-foreground">{x.document_type?.name ?? t("Non classé")} · {timeAgo(x.created_at)}</span></span>
                          {tag && <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium">{tag}</span>}
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed p-4 text-center text-xs text-muted-foreground">
              <Sparkles className="mx-auto mb-1.5 size-4 text-primary" />
              {t("Aucun document attaché pour l'instant. Les pièces jointes, documents liés et documents du même classeur apparaîtront ici.")}
            </div>
          )
        )}
        {tab === "info" && (
          <dl className="divide-y rounded-xl border text-sm">
            {[[t("Type"), d.document_type?.name ?? t("Non classé")], ...fields.map((m) => [m.display_name, m.display_value ?? String(m.value)]),
              [t("Fichier"), d.original_file_name], [t("Taille"), formatBytes(d.file_size)], [t("Version"), `v${d.current_version}`],
              [t("Déposé le"), formatDate(d.created_at)], [t("Propriétaire"), d.owner_name ?? "—"]].map(([k, v]) => (
              <div key={k} className="flex items-baseline justify-between gap-3 px-3 py-2"><dt className="text-muted-foreground">{k}</dt><dd className="truncate text-right font-medium" title={v}>{v}</dd></div>
            ))}
          </dl>
        )}
        {tab === "workflow" && <WorkflowPanel doc={d} />}
        {tab === "activity" && <HistoryPanel docId={d.id} />}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ dialogs */
function NewFolderDialog({ parent, parentName, onClose, onCreated }: { parent: string | null; parentName?: string; onClose: () => void; onCreated: (id: string) => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const invalidate = useInvalidateDocs();
  const save = async () => {
    setBusy(true);
    try { const f = await api<{ id: string }>("/folders", { method: "POST", body: { name: name.trim(), parent_id: parent } }); invalidate(); toast.success(t("Dossier créé")); onCreated(f.id); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("Nouveau dossier")} description={parentName ? `${t("Dans")} « ${parentName} »` : t("À la racine")}
            footer={<><Button variant="outline" onClick={onClose}>{t("Annuler")}</Button><Button onClick={save} loading={busy} disabled={!name.trim()}>{t("Créer")}</Button></>}>
      <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && name.trim() && save()} placeholder={t("Nom du dossier")} />
    </Dialog>
  );
}

function MoveDialog({ ids, folders, onClose, onMoved }: { ids: string[]; folders: Folder[]; onClose: () => void; onMoved: () => void }) {
  const [target, setTarget] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const invalidate = useInvalidateDocs();
  const label = (f: Folder): string => { const p = folders.find((x) => x.id === f.parent_id); return p ? `${label(p)} / ${f.name}` : f.name; };
  const move = async () => {
    setBusy(true);
    try { const n = await moveDocuments(ids, target || null); toast.success(`${n} ${t("document(s) déplacé(s)")}`); invalidate(); onMoved(); }
    catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("Déplacer")} description={`${ids.length} ${t("document(s)")}`}
            footer={<><Button variant="outline" onClick={onClose}>{t("Annuler")}</Button><Button onClick={move} loading={busy}>{t("Déplacer")}</Button></>}>
      <Select value={target} onChange={(e) => setTarget(e.target.value)} aria-label={t("Dossier de destination")}>
        <option value="">{t("Racine (aucun dossier)")}</option>
        {[...folders].sort((a, b) => label(a).localeCompare(label(b))).map((f) => <option key={f.id} value={f.id}>{label(f)}</option>)}
      </Select>
    </Dialog>
  );
}
