import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft, Bot, Flame, Scale, ChevronDown, ChevronUp, GripHorizontal, Maximize2, PanelRight, PictureInPicture2, Download, Share2, Lock, Mail, MessageCircleQuestion, MessagesSquare, MoreHorizontal, PauseCircle, Pencil, PlayCircle, RotateCcw, Scissors, Trash2, Unlock, XCircle, FileSignature, Send, ScanText, FileStack, Sparkles } from "lucide-react";
import { MailDialog, ReasonDialog, RequestDialog } from "@/features/documents/DocumentActionDialogs";
import { CommentsPanel, HistoryPanel, RequestsPanel } from "@/features/viewer/CollabPanels";
import { toast } from "sonner";
import { api, downloadFile } from "@/api/client";
import { useDocument, useDocumentTypes, useFolders, useInvalidateDocs, useMembers } from "@/hooks/queries";
import { useCan, useSessionStore } from "@/stores/session";
import { cn } from "@/utils/format";
import { Badge, Button, Card, Field, Input, Select, Spinner } from "@/components/ui/primitives";
import { ConfirmDialog, Dialog, DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger } from "@/components/ui/overlay";
import { DocumentStatusBadge } from "@/components/StatusBadge";
import { Preview } from "@/features/viewer/Preview";
import { StickyNotesView } from "@/features/viewer/StickyNotes";
import { StartDiscussionDialog, type DiscussionTarget } from "@/features/discussions/StartDiscussionDialog";
import { MetadataPanel } from "@/features/viewer/MetadataPanel";
import { ObjectsPanel } from "@/features/viewer/ObjectsPanel";
import { AIBar } from "@/features/viewer/AIBar";
import { LaunchVictor } from "@/features/victor/LaunchVictor";
import { AssignDialog } from "@/features/assign/AssignDialog";
import { AssignmentCards } from "@/features/assign/AssignmentCards";
import { SpreadsheetPanel, isSpreadsheet } from "@/features/SpreadsheetPanel";
import { TranslationPanel } from "@/features/TranslationPanel";
import { WorkflowPanel } from "@/features/viewer/WorkflowPanel";
import { DocumentSignatures } from "@/features/signatures/Signatures";
import { DocumentCertification } from "@/features/signatures/Certification";
import { ServiceBadge } from "@/features/ServiceSwitcher";
import { ShareDialog, type ShareTarget } from "@/features/sharing/ShareDialog";
import { SplitBanner } from "@/features/splitting/SplitBanner";
import { CheckinDialog, CheckoutBanner } from "@/features/documents/Checkout";
import { OcrProgress, rerunOcr } from "@/features/documents/OcrProgress";
import { ConcatenateDialog, KeywordsBar } from "@/features/viewer/KeywordsAndMerge";
import { MagicTranslateDialog } from "@/features/viewer/MagicTranslate";
import { InfoPanel, ProcessingPanel, RelationsPanel, TextPanel, VersionsPanel } from "@/features/viewer/Panels";
import { t } from "@/i18n";

const TABS = [
  { id: "metadata", label: t("Métadonnées") },
  { id: "objects", label: t("Objets liés") },
  { id: "text", label: t("Texte") },
  { id: "workflows", label: t("Circuits") },
  { id: "signatures", label: t("Signature") },
  { id: "comments", label: t("Notes & discussions") },
  { id: "requests", label: t("Demandes") },
  { id: "translations", label: t("Traductions") },
  { id: "history", label: t("Historique") },
  { id: "processing", label: t("Traitement") },
  { id: "versions", label: t("Versions") },
  { id: "relations", label: t("Relations") },
  { id: "info", label: t("Infos") },
] as const;

export default function DocumentViewerPage() {
  const [assignOpen, setAssignOpen] = useState(false);
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const can = useCan();
  const me = useSessionStore((s) => s.session?.user.id);
  const [checkin, setCheckin] = useState(false);
  const [ocrWatch, setOcrWatch] = useState(false);
  const [mergeOpen, setMergeOpen] = useState(false);
  const [magicOpen, setMagicOpen] = useState(false);
  const invalidate = useInvalidateDocs();
  const { data: doc, isLoading, error } = useDocument(id);
  const { data: types = [] } = useDocumentTypes();
  const { data: folders = [] } = useFolders();
  const [searchParams] = useSearchParams();
  const initialTab = TABS.find((t) => t.id === searchParams.get("tab"))?.id ?? "metadata";
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>(initialTab);
  const [editOpen, setEditOpen] = useState(false);
  const [confirmTrash, setConfirmTrash] = useState(false);
  const [mailing, setMailing] = useState(false);
  const [confirmDestroy, setConfirmDestroy] = useState(false);
  const [holding, setHolding] = useState(false);
  const [holdReason, setHoldReason] = useState("");
  const { data: members = [] } = useMembers();
  const [requesting, setRequesting] = useState(false);
  const [reasonKind, setReasonKind] = useState<"reject" | "hold" | null>(null);
  const [layout, setLayoutState] = useState<"docked" | "floating">(() => (localStorage.getItem("dm.viewer.layout") as "docked" | "floating") || "docked");
  const setLayout = (m: "docked" | "floating") => { setLayoutState(m); try { localStorage.setItem("dm.viewer.layout", m); } catch { /* storage unavailable */ } };
  const [float, setFloat] = useState({ right: 24, top: 190 });
  const [minimized, setMinimized] = useState(false);
  const [popup, setPopup] = useState(false);
  const [surface, setSurface] = useState<"preview" | "notes">("preview");
  const [discuss, setDiscuss] = useState<DiscussionTarget | null>(null);
  const [form, setForm] = useState({ title: "", folder: "", type: "", tags: "", owner: "" });
  const [busy, setBusy] = useState(false);
  const [shareTarget, setShareTarget] = useState<ShareTarget | null>(null);

  if (isLoading) return <div className="flex justify-center py-20"><Spinner className="size-6" /></div>;
  if (error || !doc)
    return (
      <div className="py-20 text-center">
        <p className="text-sm text-muted-foreground">{(error as Error)?.message ?? t("Document introuvable")}</p>
        <Button asChild variant="link"><Link to="/documents">{t("Retour aux documents")}</Link></Button>
      </div>
    );

  const type = types.find((t) => t.id === doc.document_type?.id);
  const lockedByOther = !!doc.checked_out_by && doc.checked_out_by !== me;
  const checkinDialog = checkin && <CheckinDialog doc={doc} force={lockedByOther} onClose={() => setCheckin(false)} />;

  const run = async (fn: () => Promise<unknown>, success: string) => {
    setBusy(true);
    try {
      await fn();
      toast.success(success);
      invalidate();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const openEdit = () => {
    setForm({ title: doc.title, folder: doc.folder_id ?? "", type: doc.document_type?.id ?? "", tags: doc.tags.join(", "), owner: doc.owner_id ?? "" });
    setEditOpen(true);
  };

  const saveEdit = () =>
    run(async () => {
      await api(`/documents/${doc.id}`, {
        method: "PATCH",
        body: {
          title: form.title,
          folder_id: form.folder || null,
          move_to_root: !form.folder,
          document_type_id: form.type || null,
          clear_document_type: !form.type && !!doc.document_type,
          tags: form.tags.split(",").map((t) => t.trim()).filter(Boolean),
        },
      });
      if (form.owner && form.owner !== doc.owner_id) await api(`/documents/${doc.id}/owner`, { method: "PUT", body: { user_id: form.owner } });
      setEditOpen(false);
    }, t("Document mis à jour"));

  return (
    <div className="-my-2 flex min-h-[calc(100vh-7rem)] flex-col md:h-[calc(100vh-7rem)]">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Button variant="ghost" size="icon" onClick={() => navigate(-1)} aria-label={t("Retour")}><ArrowLeft /></Button>
        <div className="order-last sm:order-none sm:ml-auto">
          <div className="flex gap-2">
            <Button size="sm" variant="outline" onClick={() => setAssignOpen(true)} data-testid="viewer-assign"><Send className="size-3.5" /> {t("Assigner")}</Button>
            <LaunchVictor compact context={{ module: t("Document"), label: doc.title, entity_type: "document", entity_id: doc.id }} />
          </div>
          <AssignDialog target={assignOpen ? { type: "document", ref: doc.id, label: doc.title } : null} onClose={() => setAssignOpen(false)} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="truncate text-lg font-semibold tracking-tight">{doc.title}</h1>
            <DocumentStatusBadge status={doc.status} />
            <ServiceBadge serviceId={doc.service_id} />
            {doc.document_type && (
              <Badge tone="outline">
                <span className="size-2 rounded-full" style={{ background: doc.document_type.color ?? "#94a3b8" }} />
                {doc.document_type.name}
              </Badge>
            )}
            {doc.deleted_at && <Badge tone="red">{t("Dans la corbeille")}</Badge>}
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {doc.original_file_name} · v{doc.current_version}
            {doc.checked_out_by && <span className="text-warning"> · {t("extrait par")} {doc.checked_out_by_name}</span>}
          </p>
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
          {can("ai_assistant:read") && !doc.deleted_at && (
            <Button variant="outline" size="sm" onClick={() => navigate(`/lina?document=${doc.id}`)}>
              <Bot /> {t("Demander à Lina")}
            </Button>
          )}
          {can("document:share") && !doc.deleted_at && !["archived", "rejected"].includes(doc.status) && (
            <Button variant="outline" size="sm" onClick={() => setShareTarget({ kind: "documents", documents: [{ id: doc.id, title: doc.title }] })}>
              <Share2 /> {t("Partager")}
            </Button>
          )}
          {can("document:download") && (
            <Button variant="outline" size="sm" onClick={() => downloadFile(`/documents/${doc.id}/download`, doc.file_name).catch((e) => toast.error(e.message))}>
              <Download /> {t("Télécharger")}
            </Button>
          )}
          {doc.deleted_at ? (
            can("document:delete") && (
              <Button size="sm" loading={busy} onClick={() => run(() => api(`/documents/${doc.id}/restore`, { method: "POST" }), t("Document restauré"))}>
                <RotateCcw /> {t("Restaurer")}
              </Button>
            )
          ) : (
            can("document:update") && (
              <>
                <Button variant="outline" size="sm" onClick={openEdit} disabled={lockedByOther}><Pencil /> {t("Modifier")}</Button>
                <DropdownMenu>
                  <DropdownTrigger asChild>
                    <Button variant="outline" size="icon" className="size-8" aria-label={t("Plus d'actions")}><MoreHorizontal /></Button>
                  </DropdownTrigger>
                  <DropdownContent>
                    {!doc.checked_out_by && (
                      <DropdownItem onSelect={() => run(() => api(`/documents/${doc.id}/checkout`, { method: "POST" }), t("Document extrait (verrouillé)"))}>
                        <Lock /> Extraire (check-out)
                      </DropdownItem>
                    )}
                    {doc.checked_out_by && (
                      <DropdownItem
                        disabled={lockedByOther && !can("tenant_settings:administer")}
                        onSelect={() => setCheckin(true)}
                      >
                        <Unlock /> {lockedByOther ? t("Forcer la réintégration (check-in)") : t("Réintégrer (check-in)")}
                      </DropdownItem>
                    )}
                    <DropdownItem disabled={doc.ocr_status === "running" || ocrWatch || lockedByOther}
                      onSelect={() => rerunOcr(doc.id).then(() => setOcrWatch(true)).catch((e) => toast.error((e as Error).message))}>
                      <ScanText /> {t("Relancer l'océrisation (OCR)")}
                    </DropdownItem>
                    {can("document:create") && (
                      <DropdownItem onSelect={() => setMagicOpen(true)}>
                        <Sparkles className="text-violet-500" /> {t("Traduction magique…")}
                      </DropdownItem>
                    )}
                    <DropdownItem disabled={lockedByOther || doc.legal_hold} onSelect={() => setMergeOpen(true)}>
                      <FileStack /> {t("Concaténer avec d'autres documents…")}
                    </DropdownItem>
                    {can("document:create") && doc.mime_type === "application/pdf" && (doc.page_count ?? 0) > 1
                      && doc.status !== "archived" && (
                      <DropdownItem onSelect={() => navigate(`/documents/${doc.id}/split`)}>
                        <Scissors /> Découper (choisir les pages)
                      </DropdownItem>
                    )}
                    <DropdownItem onSelect={() => setMailing(true)}><Mail /> {t("Envoyer par e-mail")}</DropdownItem>
                    {can("document:update") && doc.mime_type === "application/pdf" && (
                      <DropdownItem onSelect={() => setTab("signatures")}><FileSignature /> {t("Demander une signature")}</DropdownItem>
                    )}
                    <DropdownItem onSelect={() => setRequesting(true)}><MessageCircleQuestion /> {t("Demander une information")}</DropdownItem>
                    <DropdownItem onSelect={() => setDiscuss({ type: "document", ref: doc.id, label: doc.title })}><MessagesSquare /> {t("Lancer une discussion")}</DropdownItem>
                    {can("document:update") && !doc.on_hold && doc.status !== "rejected" && (
                      <DropdownItem onSelect={() => setReasonKind("hold")}><PauseCircle /> {t("Mettre en attente")}</DropdownItem>
                    )}
                    {can("document:update") && (doc.on_hold || doc.status === "rejected") && (
                      <DropdownItem onSelect={() => run(() => api(`/documents/${doc.id}/release`, { method: "POST" }), doc.on_hold ? "Mise en attente levée" : t("Document rouvert"))}>
                        <PlayCircle /> {doc.on_hold ? "Lever la mise en attente" : t("Rouvrir")}
                      </DropdownItem>
                    )}
                    {can("document:validate") && doc.status === "pending_validation" && (
                      <DropdownItem onSelect={() => setReasonKind("reject")}>
                        <XCircle /> {t("Rejeter")}
                      </DropdownItem>
                    )}
                    {can("document:delete") && (
                      <>
                        <DropdownSeparator />
                        <DropdownItem destructive disabled={lockedByOther || !!doc.legal_hold} onSelect={() => setConfirmTrash(true)}>
                          <Trash2 /> {t("Mettre à la corbeille")}
                        </DropdownItem>
                        {can("tenant_settings:administer") && (
                          doc.legal_hold ? (
                            <DropdownItem onSelect={() => run(() => api(`/documents/${doc.id}/legal-hold`, { method: "DELETE" }), t("Blocage juridique levé"))}><Scale /> {t("Lever le blocage juridique")}</DropdownItem>
                          ) : (
                            <DropdownItem onSelect={() => setHolding(true)}><Scale /> {t("Blocage juridique…")}</DropdownItem>
                          ))}
                        {can("tenant_settings:administer") && !doc.legal_hold && (
                          <DropdownItem destructive disabled={lockedByOther} onSelect={() => setConfirmDestroy(true)}>
                            <Flame /> {t("Détruire définitivement")}
                          </DropdownItem>)}
                      </>
                    )}
                  </DropdownContent>
                </DropdownMenu>
              </>
            )
          )}
        </div>
      </div>
      {doc.checked_out_by && <div className="-mt-2 mb-3 overflow-hidden rounded-lg border"><CheckoutBanner doc={doc} /></div>}

      {!doc.deleted_at && <SplitBanner doc={doc} />}
      {doc.legal_hold && (
        <div className="mb-4 flex items-start gap-2 rounded-lg border border-primary/30 bg-primary/5 px-4 py-3 text-sm">
          <Scale className="mt-0.5 size-4 shrink-0 text-primary" />
          <div><strong>{t("Blocage juridique")}</strong> — {doc.legal_hold_reason}. Le document ne peut être ni supprimé ni détruit tant que le blocage est actif.</div>
        </div>
      )}
      {doc.retention_status && ["due", "pending_destruction"].includes(doc.retention_status) && (
        <div className="mb-4 rounded-lg border border-warning/30 bg-warning/5 px-4 py-3 text-sm">
          <strong>{t("Fin de conservation")}</strong> atteinte le {doc.retention_until && new Date(doc.retention_until).toLocaleDateString("fr-FR")} — {doc.retention_status === "pending_destruction" ? "destruction proposée" : t("revue demandée")} (Administration › Conservation).
        </div>
      )}
      {doc.status_reason && (
        <div className={cn("mb-4 rounded-lg border px-4 py-3 text-sm", doc.status_reason_kind === "rejected" ? "border-destructive/30 bg-destructive/5" : "border-warning/30 bg-warning/5")}>
          <strong>{doc.status_reason_kind === "rejected" ? "Refusé" : t("En attente")}</strong>
          {doc.status_reason_by_name && <> par {doc.status_reason_by_name}</>} — {doc.status_reason}
          {doc.follow_up_at && <span className="ml-2 text-xs text-muted-foreground">Prochaine relance : {new Date(doc.follow_up_at).toLocaleDateString("fr-FR")}{doc.follow_up_count ? ` (${doc.follow_up_count} relance(s) envoyée(s))` : ""}</span>}
        </div>
      )}
      {mailing && <MailDialog ids={[doc.id]} onClose={() => setMailing(false)} />}
      {requesting && <RequestDialog docId={doc.id} onClose={() => setRequesting(false)} />}
      {reasonKind && <ReasonDialog docId={doc.id} kind={reasonKind} onClose={() => setReasonKind(null)} onDone={() => { setReasonKind(null); invalidate(); }} />}
      {!doc.deleted_at && <AIBar doc={doc} />}
      <div className="mb-3 empty:hidden"><AssignmentCards documentId={doc.id} /></div>
      {isSpreadsheet(doc.extension) && <div className="mb-3"><SpreadsheetPanel documentId={doc.id} /></div>}
      <div className="mb-2 flex items-center justify-end gap-1 text-xs">
        <span className="mr-1 text-muted-foreground">{t("Affichage :")}</span>
        {([["docked", PanelRight, t("Panneau à droite")], ["floating", PictureInPicture2, t("Panneau flottant")]] as const).map(([m, Icon, l]) => (
          <button key={m} onClick={() => setLayout(m)} title={l} aria-label={l}
                  className={cn("rounded-md p-1.5", layout === m ? "bg-accent text-accent-foreground" : "text-muted-foreground hover:bg-muted")}><Icon className="size-4" /></button>))}
        <button onClick={() => setPopup(true)} title={t("Ouvrir l'aperçu en grand")} aria-label={t("Ouvrir l'aperçu en grand")} className="rounded-md p-1.5 text-muted-foreground hover:bg-muted"><Maximize2 className="size-4" /></button>
      </div>
      <div className={cn("grid min-h-0 flex-1 gap-4", layout === "docked" && "lg:grid-cols-[minmax(0,1fr)_420px]")}>
        <Card className="relative flex min-h-[60vh] flex-col overflow-hidden">
          <OcrProgress doc={doc} watch={ocrWatch} onDone={() => setOcrWatch(false)} />
          {(doc.mime_type === "application/pdf" || (doc.mime_type.startsWith("image/") && doc.mime_type !== "image/tiff")) && (
            <div className="flex gap-1 border-b px-3 py-1.5" role="tablist" aria-label="Affichage du document">
              {([["preview", "Aperçu"], ["notes", "Notes posées sur le document"]] as const).map(([v, l]) => (
                <button key={v} type="button" role="tab" aria-selected={surface === v} onClick={() => setSurface(v)}
                        className={cn("rounded-md px-2.5 py-1 text-xs font-medium", surface === v ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-muted")}>{l}</button>))}
            </div>
          )}
          <div className="min-h-0 flex-1">{surface === "notes" ? <StickyNotesView doc={doc} /> : <Preview doc={doc} version={doc.current_version} />}</div>
        </Card>
        <Card className={cn("flex min-h-0 flex-col overflow-hidden", layout === "floating" && "fixed z-30 shadow-2xl", layout === "floating" && minimized && "h-auto")}
              style={layout === "floating" ? { right: float.right, top: float.top, width: 420, height: minimized ? undefined : "min(72vh, 760px)" } : undefined}>
          {layout === "floating" && (
            <div className="flex cursor-move items-center gap-2 border-b bg-muted/40 px-3 py-1.5 text-xs font-medium"
                 onPointerDown={(e) => {
                   const start = { x: e.clientX, y: e.clientY, ...float };
                   const move = (ev: PointerEvent) => setFloat({ right: Math.max(8, start.right - (ev.clientX - start.x)), top: Math.max(8, start.top + (ev.clientY - start.y)) });
                   const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
                   window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
                 }}>
              <GripHorizontal className="size-3.5 text-muted-foreground" /> Actions & métadonnées
              <button className="ml-auto rounded p-0.5 hover:bg-muted" onPointerDown={(e) => e.stopPropagation()} onClick={() => setLayout("docked")} title={t("Ancrer à droite")} aria-label={t("Ancrer à droite")}><PanelRight className="size-3.5" /></button>
              <button className="rounded p-0.5 hover:bg-muted" onPointerDown={(e) => e.stopPropagation()} onClick={() => setMinimized(!minimized)} aria-label={minimized ? "Déplier" : t("Réduire")}>{minimized ? <ChevronDown className="size-3.5" /> : <ChevronUp className="size-3.5" />}</button>
            </div>)}
          {!(layout === "floating" && minimized) && <>
          <KeywordsBar doc={doc} />
          <div className="flex gap-1 overflow-x-auto border-b px-2" role="tablist">
            {TABS.map((t) => (
              <button
                key={t.id}
                role="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
                className={cn(
                  "whitespace-nowrap border-b-2 px-3 py-2.5 text-xs font-medium transition-colors",
                  tab === t.id ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                {t.label}
              </button>
            ))}
          </div>
          <div className="min-h-0 flex-1">
            {tab === "metadata" && <MetadataPanel doc={doc} type={type} />}
            {tab === "objects" && <ObjectsPanel doc={doc} />}
            {tab === "text" && <TextPanel doc={doc} />}
            {tab === "workflows" && <WorkflowPanel doc={doc} />}
            {tab === "signatures" && <>
              <DocumentSignatures docId={doc.id} docTitle={doc.title} isPdf={doc.mime_type === "application/pdf"}
                                  canRequest={can("document:update") && !doc.deleted_at} />
              <DocumentCertification docId={doc.id} title={doc.title} isPdf={doc.mime_type === "application/pdf"}
                                     canCertify={can("document:certify") && !doc.deleted_at} />
            </>}
            {tab === "comments" && <CommentsPanel docId={doc.id} pageCount={doc.page_count} />}
            {tab === "requests" && <RequestsPanel docId={doc.id} />}
            {tab === "history" && <HistoryPanel docId={doc.id} />}
            {tab === "translations" && <TranslationPanel doc={doc} />}
            {tab === "processing" && <ProcessingPanel doc={doc} />}
            {tab === "versions" && <VersionsPanel doc={doc} />}
            {tab === "relations" && <RelationsPanel doc={doc} />}
            {tab === "info" && <div className="h-full overflow-y-auto"><InfoPanel doc={doc} /></div>}
          </div>
          </>}
        </Card>
      </div>
      <Dialog open={popup} onOpenChange={setPopup} title={doc.title} size="xl">
        <div className="h-[78vh]"><Preview doc={doc} version={doc.current_version} /></div>
      </Dialog>

      <ShareDialog target={shareTarget} onClose={() => setShareTarget(null)} />
      <StartDiscussionDialog target={discuss} onClose={() => setDiscuss(null)} />
      <Dialog open={editOpen} onOpenChange={setEditOpen} title={t("Modifier le document")}
              footer={<><Button variant="outline" onClick={() => setEditOpen(false)}>{t("Annuler")}</Button><Button loading={busy} onClick={saveEdit}>{t("Enregistrer")}</Button></>}>
        <div className="space-y-4">
          <Field label={t("Titre")}><Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} maxLength={500} /></Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("Dossier")}>
              <Select value={form.folder} onChange={(e) => setForm({ ...form, folder: e.target.value })}>
                <option value="">{t("Racine")}</option>
                {folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
              </Select>
            </Field>
            <Field label={t("Type documentaire")}>
              <Select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
                <option value="">{t("Non classé")}</option>
                {types.filter((t) => t.is_active || t.id === form.type).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </Select>
            </Field>
          </div>
          <Field label={t("Tags")} hint={t("Séparés par des virgules")}><Input value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} /></Field>
          {can("user:read") && (
            <Field label={t("Propriétaire / importé par")} hint="Transférer la responsabilité du document à un autre membre (tracé dans l'historique).">
              <Select value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })}>
                {members.map((m) => <option key={m.user.id} value={m.user.id}>{m.user.full_name}</option>)}
              </Select>
            </Field>)}
          <p className="text-xs text-muted-foreground">Identifiant technique (GUID) : <code className="select-all">{doc.id}</code> · version {doc.current_version}</p>
        </div>
      </Dialog>
      <Dialog open={holding} onOpenChange={setHolding} title={t("Placer sous blocage juridique")}
              description={t("Le document est figé : ni corbeille, ni destruction, ni purge, ni décision de fin de conservation tant que le blocage n'est pas levé.")}
              footer={<><Button variant="outline" onClick={() => setHolding(false)}>{t("Annuler")}</Button>
                <Button disabled={holdReason.trim().length < 3} onClick={() => run(async () => { await api(`/documents/${doc.id}/legal-hold`, { method: "POST", body: { reason: holdReason } }); setHolding(false); setHoldReason(""); }, t("Document placé sous blocage juridique"))}>{t("Bloquer")}</Button></>}>
        <Field label="Motif (litige, contrôle, enquête…)"><Input value={holdReason} onChange={(e) => setHoldReason(e.target.value)} autoFocus /></Field>
      </Dialog>
      <ConfirmDialog open={confirmDestroy} onOpenChange={setConfirmDestroy} title={t("Détruire définitivement ?")} destructive loading={busy}
                     description={t("Le document, toutes ses versions et son fichier seront supprimés sans retour possible. L'opération est inscrite au journal d'audit.")}
                     confirmLabel={t("Détruire définitivement")}
                     onConfirm={() => run(async () => {
                       if (!doc.deleted_at) await api(`/documents/${doc.id}`, { method: "DELETE" });
                       await api(`/documents/${doc.id}/purge`, { method: "DELETE" });
                       setConfirmDestroy(false); navigate("/documents");
                     }, t("Document détruit"))} />
      <ConfirmDialog open={confirmTrash} onOpenChange={setConfirmTrash} title={t("Mettre à la corbeille ?")} destructive loading={busy}
                     description={t("Le document restera récupérable depuis la corbeille.")}
                     confirmLabel={t("Mettre à la corbeille")}
                     onConfirm={() => run(async () => { await api(`/documents/${doc.id}`, { method: "DELETE" }); setConfirmTrash(false); navigate("/documents"); }, t("Document placé dans la corbeille"))} />
      {checkinDialog}
      {mergeOpen && <ConcatenateDialog doc={doc} onClose={() => setMergeOpen(false)} />}
      {magicOpen && <MagicTranslateDialog doc={doc} onClose={() => setMagicOpen(false)} />}
    </div>
  );
}
