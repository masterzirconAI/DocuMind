import { LaunchVictor, useCanVictor } from "@/features/victor/LaunchVictor";
import { AssignDialog, type AssignTarget } from "@/features/assign/AssignDialog";
import { ActiveServiceNotice } from "@/features/ServiceSwitcher";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Download, Eye, FileStack, Search, Share2, SlidersHorizontal, Trash2, Upload, X, Mail, Columns2, Send, Languages, PenLine, MessagesSquare, Wand2, History } from "lucide-react";
import { DisplaySwitch, DocumentGallery, useDisplayMode } from "@/features/documents/DocumentGallery";
import { StartDiscussionDialog, type DiscussionTarget } from "@/features/discussions/StartDiscussionDialog";
import { FilterAssistDialog } from "@/features/views/FilterAssistDialog";
import { MailDialog } from "@/features/documents/DocumentActionDialogs";
import { toast } from "sonner";
import { api, downloadFile } from "@/api/client";
import { useDocuments, useDocumentTypes, useFolders, useInvalidateDocs, useObjects, useViews } from "@/hooks/queries";
import { useCan } from "@/stores/session";
import type { DocumentFilters, DocumentView } from "@/types/api";
import { Badge, Button, Card, EmptyState, Input, Select } from "@/components/ui/primitives";
import { DropdownItem, DropdownSeparator } from "@/components/ui/overlay";
import { DocumentTable, Pagination } from "@/features/DocumentTable";
import { FolderTree } from "@/features/FolderTree";
import { UploadDialog } from "@/features/UploadDialog";
import { ShareDialog, type ShareTarget } from "@/features/sharing/ShareDialog";
import { ViewsBar } from "@/features/views/ViewsBar";
import { CheckoutFilters } from "@/features/documents/Checkout";
import { VersionHistoryDialog } from "@/features/viewer/Panels";
import { AdvancedFilters } from "@/features/views/AdvancedFilters";
import { countFilters, filtersFromParams, hasActiveFilters, paramsFromFilters } from "@/features/views/filters";
import { locale, t } from "@/i18n";

const STATUS_LABELS: Record<string, string> = {
  published: t("Publié"), pending_validation: t("À valider"), processing: t("En traitement"), failed: t("Échec"), rejected: t("Rejeté"),
  on_hold: t("En attente"), attention: t("Refusés ou en attente"),
};

export default function DocumentsPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const canVictor = useCanVictor();
  const can = useCan();
  const invalidate = useInvalidateDocs();
  const { data: types = [] } = useDocumentTypes();
  const { data: folders = [] } = useFolders();
  const [versionsOf, setVersionsOf] = useState<string | null>(null);
  const views = useViews();

  const filters = useMemo(() => filtersFromParams(params), [params]);
  const viewId = params.get("view");
  const page = Number(params.get("page") ?? 1);
  const [search, setSearch] = useState(filters.q ?? "");
  const [uploadOpen, setUploadOpen] = useState(params.get("upload") === "1");
  // The sidebar "Déposer des documents" button links here with ?upload=1, also when this page is already open.
  useEffect(() => {
    if (params.get("upload") !== "1") return;
    setUploadOpen(true);
    const next = new URLSearchParams(params); next.delete("upload"); setParams(next, { replace: true });
  }, [params, setParams]);
  const [dropped, setDropped] = useState<File[] | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [dropFolder, setDropFolder] = useState<string | null | undefined>(undefined);  // folder chosen by dropping on it
  const canDrop = can("document:create");
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [assignTarget, setAssignTarget] = useState<AssignTarget | null>(null);
  const [shareTarget, setShareTarget] = useState<ShareTarget | null>(null);
  const [mailIds, setMailIds] = useState<string[] | null>(null);
  const [discussTarget, setDiscussTarget] = useState<DiscussionTarget | null>(null);
  const [filterAssist, setFilterAssist] = useState(false);
  const [display, setDisplay] = useDisplayMode();
  const defaultApplied = useRef(false);

  useEffect(() => { setSearch(filters.q ?? ""); }, [filters.q]);

  // Open the user's (or the organisation's) default view when arriving without explicit filters.
  useEffect(() => {
    if (defaultApplied.current || !views.data) return;
    defaultApplied.current = true;
    if (hasActiveFilters(params) || viewId || params.get("upload")) return;
    const def = views.data.views.find((v) => v.id === views.data.default_view_id);
    if (def) setParams(paramsFromFilters(def.filters, def.id), { replace: true });
  }, [views.data, params, viewId, setParams]);

  const setFilters = (patch: Partial<DocumentFilters>, keepPage = false) => {
    const next = paramsFromFilters({ ...filters, ...patch }, viewId);
    if (keepPage && params.get("page")) next.set("page", params.get("page")!);
    setParams(next, { replace: true });
  };
  const applyView = (v: DocumentView | null) =>
    setParams(v ? paramsFromFilters(v.filters, v.id) : new URLSearchParams(), { replace: true });

  const { data, isLoading, isFetching } = useDocuments({
    q: filters.q || undefined,
    folder_id: filters.folder_id ?? undefined,
    recursive: !!filters.folder_id,
    document_type_id: filters.document_type_id || undefined,
    status: filters.status || undefined,
    tag: filters.tag || undefined,
    mine: filters.mine || undefined,
    object_id: filters.object_id || undefined,
    attention: filters.attention || undefined,
    on_hold: filters.on_hold || undefined,
    checked_out: filters.checked_out || undefined,
    binder: filters.binder || undefined,
    created_from: filters.created_from || undefined,
    created_to: filters.created_to ? `${filters.created_to}T23:59:59` : undefined,
    meta: Object.entries(filters.meta ?? {}).map(([k, v]) => `${k}:${v}`),
    sort: filters.sort,
    order: filters.order,
    page,
    page_size: 25,
  });

  const linkedObject = useObjects({ q: undefined, page_size: 200 }, !!filters.object_id);
  const objectLabel = linkedObject.data?.items.find((o) => o.id === filters.object_id);
  const currentFolder = folders.find((f) => f.id === filters.folder_id);
  const activeView = views.data?.views.find((v) => v.id === viewId);
  const fieldLabel = (tech: string) => types.flatMap((t) => t.fields).find((f) => f.technical_name === tech)?.display_name ?? tech;

  const chips: { label: string; clear: Partial<DocumentFilters> }[] = [];
  if (filters.tag) chips.push({ label: `#${filters.tag}`, clear: { tag: null } });
  if (filters.mine) chips.push({ label: t("Mes documents"), clear: { mine: false } });
  if (filters.attention) chips.push({ label: t("Refusés ou en attente"), clear: { attention: false } });
  if (filters.on_hold) chips.push({ label: t("En attente"), clear: { on_hold: false } });
  if (filters.checked_out) chips.push({ label: { any: t("Extraits (check-out)"), overdue: t("Extraits au-delà du délai d'alerte"), mine: t("Extraits par moi") }[filters.checked_out], clear: { checked_out: null } });
  if (filters.binder) chips.push({ label: `Classeur : ${filters.binder}`, clear: { binder: null } });
  if (filters.object_id) chips.push({ label: `Objet : ${objectLabel ? `${objectLabel.code} — ${objectLabel.name}` : t("sélectionné")}`, clear: { object_id: null } });
  if (filters.created_from) chips.push({ label: `Depuis le ${filters.created_from}`, clear: { created_from: null } });
  if (filters.created_to) chips.push({ label: `Jusqu'au ${filters.created_to}`, clear: { created_to: null } });
  Object.entries(filters.meta ?? {}).forEach(([k, v]) => {
    const rest = { ...filters.meta };
    delete rest[k];
    chips.push({ label: `${fieldLabel(k)} ∋ ${v}`, clear: { meta: rest } });
  });

  const trash = async (id: string) => {
    try {
      await api(`/documents/${id}`, { method: "DELETE" });
      toast.success("Document placé dans la corbeille");
      invalidate();
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  const hasFiles = (e: React.DragEvent) => Array.from(e.dataTransfer.types).includes("Files");
  return (
    <div className="flex gap-6"
         onDragOver={(e) => { if (canDrop && hasFiles(e) && !uploadOpen) { e.preventDefault(); setDragOver(true); } }}
         onDragLeave={(e) => { if (e.currentTarget === e.target || !e.relatedTarget) setDragOver(false); }}
         onDrop={(e) => {
           if (!canDrop || !hasFiles(e) || uploadOpen) return;
           e.preventDefault(); setDragOver(false);
           setDropped(Array.from(e.dataTransfer.files)); setUploadOpen(true);
         }}>
      <aside className="hidden w-60 shrink-0 lg:block">
        <div className="sticky top-0">
          <FolderTree selected={filters.folder_id ?? null} onSelect={(id) => setFilters({ folder_id: id })}
                      onDropFiles={canDrop ? (files, folderId) => { setDropFolder(folderId); setDropped(files); setUploadOpen(true); } : undefined} />
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <div className="mb-3 empty:hidden"><ActiveServiceNotice /></div>
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold tracking-tight">
              {activeView?.name ?? currentFolder?.name ?? (filters.q ? "Résultats de recherche" : t("Tous les documents"))}
            </h1>
            <p className="mt-1 text-sm text-muted-foreground">
              {data ? t("{n} document(s)", { n: data.total.toLocaleString(locale) }) : t("Chargement…")}
              {currentFolder && ` · dossier « ${currentFolder.name} », sous-dossiers inclus`}
              {activeView && (activeView.scope === "tenant" ? " · vue partagée" : " · vue personnelle")}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <LaunchVictor context={{ module: t("Documents"), label: activeView?.name ?? currentFolder?.name ?? undefined }} />
            {can("document:share") && (filters.folder_id || filters.document_type_id || filters.tag) && (
              <Button variant="outline" onClick={() => setShareTarget({
                kind: "filter",
                filter: { folder_id: filters.folder_id, document_type_id: filters.document_type_id, tag: filters.tag },
                label: [currentFolder && `dossier « ${currentFolder.name} »`, filters.document_type_id && `type « ${types.find((t) => t.id === filters.document_type_id)?.name ?? ""} »`, filters.tag && `#${filters.tag}`].filter(Boolean).join(" · "),
              })}>
                <Share2 /> {t("Partager ce filtre")}
              </Button>
            )}
            {can("document:create") && canVictor && (
              <Button variant="outline" onClick={() => navigate(`/write${filters.document_type_id ? `?type=${filters.document_type_id}` : ""}`)}>
                <PenLine /> {t("Rédiger")}
              </Button>
            )}
            {can("document:create") && (
              <Button onClick={() => setUploadOpen(true)}>
                <Upload /> {t("Déposer")}
              </Button>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-start gap-2">
          <div className="min-w-0 flex-1"><ViewsBar activeViewId={viewId} current={filters} onApply={applyView} /></div>
          {canVictor && <Button size="sm" variant="outline" onClick={() => setFilterAssist(true)}><Wand2 /> {t("Créer un filtre avec l'IA")}</Button>}
        </div>
        <CheckoutFilters value={filters.checked_out ?? null} onChange={(v) => setFilters({ checked_out: v })} />

        <Card>
          <div className="flex flex-wrap items-center gap-2 border-b p-3">
            <form className="relative min-w-[220px] flex-1" onSubmit={(e) => { e.preventDefault(); setFilters({ q: search.trim() || null, sort: search.trim() ? "relevance" : "created_at" }); }}>
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input value={search} onChange={(e) => setSearch(e.target.value)} className="pl-9 pr-8"
                     placeholder={t("Rechercher dans le contenu OCR, le titre, le nom de fichier ou le GUID…")} aria-label={t("Rechercher")} />
              {filters.q && (
                <button type="button" className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground" aria-label={t("Effacer")}
                        onClick={() => setFilters({ q: null, sort: "created_at" })}>
                  <X className="size-4" />
                </button>
              )}
            </form>
            <Select className="w-auto min-w-[160px]" value={filters.document_type_id ?? ""} onChange={(e) => setFilters({ document_type_id: e.target.value || null })} aria-label={t("Type")}>
              <option value="">{t("Tous les types")}</option>
              {types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </Select>
            <Select className="w-auto min-w-[150px]" aria-label={t("Statut")}
                    value={filters.on_hold ? "on_hold" : filters.attention && !filters.status ? "attention" : filters.status ?? ""}
                    onChange={(e) => { const v = e.target.value;
                      if (v === "on_hold") setFilters({ status: null, on_hold: true, attention: false });
                      else if (v === "attention") setFilters({ status: null, on_hold: false, attention: true });
                      else setFilters({ status: (v || null) as DocumentFilters["status"], on_hold: false, attention: false }); }}>
              <option value="">{t("Tous les statuts")}</option>
              {Object.entries(STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
            <Button variant="outline" onClick={() => setAdvancedOpen(true)}>
              <SlidersHorizontal /> {t("Filtres")}
              {countFilters(filters) > 0 && <Badge tone="blue">{countFilters(filters)}</Badge>}
            </Button>
            {isFetching && !isLoading && <span className="text-xs text-muted-foreground">{t("Actualisation…")}</span>}
            <span className="ml-auto" />
            <DisplaySwitch value={display} onChange={setDisplay} />
          </div>
          {chips.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 border-b bg-muted/30 px-3 py-2">
              {chips.map((c) => (
                <span key={c.label} className="inline-flex items-center gap-1 rounded-full border bg-card px-2.5 py-0.5 text-xs">
                  {c.label}
                  <button aria-label={`Retirer ${c.label}`} onClick={() => setFilters(c.clear)}><X className="size-3" /></button>
                </span>
              ))}
              <button className="text-xs text-primary hover:underline"
                      onClick={() => setFilters({ tag: null, mine: false, object_id: null, created_from: null, created_to: null, meta: {}, attention: false, binder: null })}>
                {t("Tout effacer")}
              </button>
            </div>
          )}

          {data && data.total === 0 ? (
            <EmptyState
              icon={FileStack}
              title={hasActiveFilters(params) ? "Aucun résultat" : t("Aucun document ici")}
              description={hasActiveFilters(params) ? "Essayez d'autres mots-clés ou retirez des filtres." : t("Déposez des fichiers : ils seront analysés et indexés automatiquement.")}
              action={!hasActiveFilters(params) && can("document:create") ? <Button onClick={() => setUploadOpen(true)}><Upload /> {t("Déposer")}</Button> : undefined}
            />
          ) : (
            <>
              {selected.size > 0 && (
                <div className="flex flex-wrap items-center gap-3 border-b bg-accent/40 px-4 py-2 text-sm">
                  <span className="font-medium">{selected.size} sélectionné(s)</span>
                  {can("document:share") && (
                    <Button size="sm" onClick={() => setShareTarget({
                      kind: "documents",
                      documents: (data?.items ?? []).filter((d) => selected.has(d.id)).map((d) => ({ id: d.id, title: d.title })),
                    })}>
                      <Share2 /> {t("Partager à l'extérieur")}
                    </Button>
                  )}
                  <Button size="sm" variant="outline" onClick={() => setMailIds([...selected])}><Mail /> {t("Envoyer par e-mail")}</Button>
                  {selected.size >= 2 && selected.size <= 4 && (
                    <Button size="sm" variant="outline" onClick={() => navigate(`/compare?ids=${[...selected].join(",")}`)}><Columns2 /> {t("Afficher côte à côte")}</Button>)}
                  <Button size="sm" variant="outline" onClick={async () => {
                    const lang = window.prompt(t("Traduire en (fr, en, ar, es, de, it, pt, nl, zh, tr) :"), "en");
                    if (!lang) return;
                    try { await api("/documents/translate", { method: "POST", body: { ids: [...selected], languages: lang.split(",").map((x) => x.trim()) } }); toast.success(t("Traduction lancée")); }
                    catch (e) { toast.error((e as Error).message); }
                  }}><Languages /> {t("Traduire")}</Button>
                  <Button size="sm" variant="outline" onClick={() => setAssignTarget({ type: "document", ref: [...selected].join(","), label: `${selected.size} ${t("document(s) sélectionné(s)")}` })}><Send /> {t("Assigner")}</Button>
                  <Button size="sm" variant="outline" onClick={() => setDiscussTarget({ type: "document", ref: [...selected].join(","), label: `${selected.size} ${t("document(s) sélectionné(s)")}` })}><MessagesSquare /> {t("Discuter")}</Button>
                  {selected.size === 1 && <Button size="sm" variant="outline" onClick={() => setVersionsOf([...selected][0])}><History /> {t("Versions")}</Button>}
                  {can("metadata:update") && canVictor && (
                    <Button size="sm" variant="outline" onClick={async () => {
                      try { const r = await api<{ queued: number }>("/documents/ai/classify", { method: "POST", body: { document_ids: [...selected] } });
                            toast.success(t("{n} document(s) envoyés à l'auto-classification IA", { n: r.queued })); setSelected(new Set()); }
                      catch (e) { toast.error((e as Error).message); } }}><Wand2 /> {t("Classer par l'IA")}</Button>
                  )}
                  <LaunchVictor compact context={{ module: t("Documents"), label: `${selected.size} ${t("document(s) sélectionné(s)")}`, entity_type: "document", entity_ids: [...selected] }} />
                  <button className="text-xs text-primary hover:underline" onClick={() => setSelected(new Set())}>{t("Désélectionner")}</button>
                </div>
              )}
              {display !== "details" ? (
                <DocumentGallery mode={display} items={data?.items} loading={isLoading} selected={selected}
                                 onToggle={(id) => setSelected((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; })} />
              ) : <DocumentTable
                selected={selected}
                onToggle={(id) => setSelected((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; })}
                onToggleAll={(ids, on) => setSelected((cur) => { const n = new Set(cur); ids.forEach((i) => (on ? n.add(i) : n.delete(i))); return n; })}
                items={data?.items}
                loading={isLoading}
                sort={filters.sort ?? "created_at"}
                order={filters.order ?? "desc"}
                onSort={(f) => setFilters({ sort: f, order: filters.sort === f && filters.order === "desc" ? "asc" : "desc" })}
                rowActions={(d) => (
                  <>
                    <DropdownItem onSelect={() => navigate(`/documents/${d.id}`)}><Eye /> {t("Ouvrir")}</DropdownItem>
                    <DropdownItem onSelect={() => setVersionsOf(d.id)}><History /> {t("Historique des versions")} <span className="ml-auto text-xs text-muted-foreground">v{d.current_version}</span></DropdownItem>
                    <DropdownItem onSelect={() => setDiscussTarget({ type: "document", ref: d.id, label: d.title })}><MessagesSquare /> {t("Lancer une discussion")}</DropdownItem>
                    {can("document:download") && (
                      <DropdownItem onSelect={() => downloadFile(`/documents/${d.id}/download`, d.file_name).catch((e) => toast.error(e.message))}>
                        <Download /> {t("Télécharger")}
                      </DropdownItem>
                    )}
                    {can("document:delete") && (
                      <>
                        <DropdownSeparator />
                        <DropdownItem destructive onSelect={() => trash(d.id)}><Trash2 /> {t("Mettre à la corbeille")}</DropdownItem>
                      </>
                    )}
                  </>
                )}
              />}
              {data && (
                <Pagination page={page} pageSize={data.page_size} total={data.total}
                            onPage={(p) => { const n = new URLSearchParams(params); n.set("page", String(p)); setParams(n, { replace: true }); }} />
              )}
            </>
          )}
        </Card>
      </div>

      {mailIds && <MailDialog ids={mailIds} onClose={() => setMailIds(null)} />}
      <ShareDialog target={shareTarget} onClose={() => { setShareTarget(null); setSelected(new Set()); }} />
      <AssignDialog target={assignTarget} onClose={() => setAssignTarget(null)} />
      <StartDiscussionDialog target={discussTarget} onClose={() => setDiscussTarget(null)} />
      <VersionHistoryDialog docId={versionsOf} onClose={() => setVersionsOf(null)} />
      <FilterAssistDialog open={filterAssist} onClose={() => setFilterAssist(false)}
                          onApply={(f) => setParams(paramsFromFilters(f as DocumentFilters), { replace: true })} />
      <UploadDialog open={uploadOpen} onOpenChange={(o) => { setUploadOpen(o); if (!o) { setDropped(null); setDropFolder(undefined); } }}
                    defaultFolder={dropFolder !== undefined ? dropFolder : filters.folder_id ?? null} initialFiles={dropped} />
      {dragOver && (
        <div className="pointer-events-none fixed inset-0 z-40 flex items-center justify-center bg-primary/10 backdrop-blur-[1px]">
          <div className="rounded-2xl border-2 border-dashed border-primary bg-card px-10 py-8 text-center shadow-xl">
            <Upload className="mx-auto mb-2 size-8 text-primary" />
            <div className="font-semibold">{t("Déposez vos fichiers")}</div>
            <div className="text-sm text-muted-foreground">Ils seront lus (OCR) et leurs métadonnées détectées automatiquement.</div>
          </div>
        </div>
      )}
      <AdvancedFilters open={advancedOpen} onOpenChange={setAdvancedOpen} value={filters} onApply={(f) => setFilters(f)} />
    </div>
  );
}
