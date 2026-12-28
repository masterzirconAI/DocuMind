import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Copy, Download, FileUp, Link2, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { api, downloadFile } from "@/api/client";
import { useDocument, useInvalidateDocs, useJobs, usePages, useRelations, useVersions } from "@/hooks/queries";
import { useCan, useSessionStore } from "@/stores/session";
import type { DocumentDetail } from "@/types/api";
import { cn, formatBytes, formatDateTime } from "@/utils/format";
import { Badge, Button, Field, Input, Spinner } from "@/components/ui/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/overlay";
import { STEP_LABELS, StepBadge } from "@/components/StatusBadge";
import { t } from "@/i18n";

export function TextPanel({ doc }: { doc: DocumentDetail }) {
  const { data, isLoading } = usePages(doc.id, doc.current_version);
  if (isLoading) return <div className="p-6"><Spinner /></div>;
  if (!data?.length)
    return (
      <p className="p-6 text-sm text-muted-foreground">
        {doc.ocr_status === "not_configured" ? "Aucun moteur OCR n'est configuré pour ce format." : t("Aucun texte extrait pour le moment.")}
      </p>
    );
  return (
    <div className="h-full space-y-4 overflow-y-auto p-5">
      {data.map((p) => (
        <section key={p.page_number}>
          <div className="mb-1.5 flex items-center gap-2 text-xs text-muted-foreground">
            <span className="font-medium text-foreground">Page {p.page_number}</span>
            <span>· {p.method === "tesseract" ? "OCR Tesseract" : p.method === "text_layer" ? "Couche texte" : p.method}</span>
            {p.confidence !== null && p.method === "tesseract" && <span>· confiance {Math.round(p.confidence * 100)} %</span>}
          </div>
          <pre className="whitespace-pre-wrap rounded-md border bg-muted/30 p-3 font-mono text-xs leading-relaxed">
            {p.text || "(page sans texte)"}
          </pre>
        </section>
      ))}
    </div>
  );
}

export function ProcessingPanel({ doc }: { doc: DocumentDetail }) {
  const active = doc.status === "processing" || doc.status === "uploaded";
  const { data } = useJobs(doc.id, active);
  const can = useCan();
  const invalidate = useInvalidateDocs();
  const [busy, setBusy] = useState(false);
  const reprocess = async () => {
    setBusy(true);
    try {
      await api(`/documents/${doc.id}/reprocess`, { method: "POST" });
      toast.success("Traitement relancé");
      invalidate();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="h-full overflow-y-auto p-5">
      <ol className="relative space-y-4 border-l pl-5">
        {data?.map((j) => (
          <li key={j.id} className="relative">
            <span className="absolute -left-[25px] top-1 size-2.5 rounded-full border-2 border-card bg-primary" />
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-medium">{STEP_LABELS[j.step] ?? j.step}</span>
              <StepBadge status={j.status} />
            </div>
            <div className="mt-0.5 text-xs text-muted-foreground">
              {j.duration_ms !== null && `${j.duration_ms} ms`}
              {j.attempts > 1 && ` · ${j.attempts} tentatives`}
              {j.result && "reason" in j.result && ` · ${String(j.result.reason)}`}
              {j.result && "pages" in j.result && ` · ${String(j.result.pages)} page(s), ${String(j.result.chars)} caractères`}
            </div>
            {j.error && <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap rounded bg-destructive/5 p-2 text-[11px] text-destructive">{j.error.split("\n")[0]}</pre>}
          </li>
        ))}
      </ol>
      {can("processing:administer") && !doc.deleted_at && (
        <Button variant="outline" size="sm" className="mt-6" loading={busy} onClick={reprocess}>{t("Relancer le traitement")}</Button>
      )}
    </div>
  );
}

export function VersionsPanel({ doc }: { doc: DocumentDetail }) {
  const { data, refetch, isLoading } = useVersions(doc.id);
  const can = useCan();
  const me = useSessionStore((s) => s.session?.user.id);
  const invalidate = useInvalidateDocs();
  const [open, setOpen] = useState(false);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [restoreOf, setRestoreOf] = useState<number | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const lockedByOther = !!doc.checked_out_by && doc.checked_out_by !== me;

  const upload = async () => {
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    setBusy(true);
    const fd = new FormData();
    fd.append("file", file);
    if (comment) fd.append("comment", comment);
    try {
      await api(`/documents/${doc.id}/versions`, { method: "POST", body: fd });
      toast.success("Nouvelle version déposée");
      setOpen(false);
      setComment("");
      invalidate();
      refetch();
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const restore = async () => {
    if (restoreOf === null) return;
    try {
      await api(`/documents/${doc.id}/versions/${restoreOf}/restore`, { method: "POST" });
      toast.success(t("La version {n} est redevenue la version courante (nouvelle version créée)", { n: restoreOf }));
      invalidate();
      refetch();
    } catch (e) { toast.error((e as Error).message); } finally { setRestoreOf(null); }
  };

  return (
    <div className="h-full overflow-y-auto p-5">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="mr-auto">
          <div className="text-sm font-semibold">{t("Historique des versions")}</div>
          <div className="text-xs text-muted-foreground">{data ? t("{n} version(s) · courante : v{v}", { n: data.length, v: doc.current_version }) : ""}</div>
        </div>
        {can("document:update") && !doc.deleted_at && (
          <Button size="sm" variant="outline" disabled={lockedByOther} title={lockedByOther ? t("Document extrait par un autre utilisateur") : undefined}
                  onClick={() => setOpen(true)}>
            <FileUp /> {t("Nouvelle version")}
          </Button>
        )}
      </div>
      {isLoading && <Spinner />}
      <ol className="relative space-y-3 border-l pl-5">
        {data?.map((v, i) => {
          const prev = data[i + 1];
          return (
            <li key={v.id} className="relative">
              <span className={cn("absolute -left-[27px] top-3 flex size-3.5 rounded-full border-2 border-card", v.is_current ? "bg-primary" : "bg-muted-foreground/40")} />
              <div className={cn("rounded-md border p-3", v.is_current && "border-primary/40 bg-accent/40")}>
                <div className="flex items-start gap-3">
                  <span className="flex h-8 min-w-8 items-center justify-center rounded-md bg-accent px-1.5 text-xs font-semibold text-accent-foreground">v{v.version_number}</span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="truncate text-sm font-medium">{v.comment || (v.version_number === 1 ? t("Version initiale") : v.file_name)}</span>
                      {v.is_current && <Badge tone="blue">{t("Courante")}</Badge>}
                      {v.change_reason === "checkin" && <Badge tone="outline">{t("check-in")}</Badge>}
                      {v.change_reason?.startsWith("restore") && <Badge tone="outline">{t("restaurée")}</Badge>}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {v.author_name ?? t("Système")} · {formatDateTime(v.created_at)} · {formatBytes(v.file_size)}
                      {prev && v.file_size !== prev.file_size && <> · {v.file_size > prev.file_size ? "+" : "−"}{formatBytes(Math.abs(v.file_size - prev.file_size))}</>}
                      {prev && v.sha256 === prev.sha256 && <> · {t("contenu identique à v{n}", { n: prev.version_number })}</>}
                    </div>
                    <div className="truncate text-xs text-muted-foreground">{v.file_name}</div>
                    <div className="truncate font-mono text-[10px] text-muted-foreground" title={t("SHA-256")}>{v.sha256}</div>
                    <div className="truncate font-mono text-[10px] text-muted-foreground" title={t("GUID de la version")}>{t("GUID")} {v.id}</div>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    {can("document:download") && (
                      <Button variant="ghost" size="icon" aria-label={`Télécharger v${v.version_number}`} title={t("Télécharger")}
                              onClick={() => downloadFile(`/documents/${doc.id}/download`, v.file_name, { version: v.version_number }).catch((e) => toast.error(e.message))}>
                        <Download />
                      </Button>
                    )}
                    {can("document:update") && !v.is_current && !doc.deleted_at && (
                      <Button variant="ghost" size="icon" aria-label={`Restaurer v${v.version_number}`} title={t("Restaurer cette version")}
                              disabled={lockedByOther} onClick={() => setRestoreOf(v.version_number)}>
                        <RotateCcw />
                      </Button>
                    )}
                  </div>
                </div>
              </div>
            </li>
          );
        })}
      </ol>
      <Dialog open={open} onOpenChange={setOpen} title={t("Déposer une nouvelle version")} size="sm"
              footer={<><Button variant="outline" onClick={() => setOpen(false)}>{t("Annuler")}</Button><Button loading={busy} onClick={upload}>{t("Déposer")}</Button></>}>
        <div className="space-y-4">
          <Field label={t("Fichier")}><Input type="file" ref={fileRef} /></Field>
          <Field label={t("Commentaire")}><Input value={comment} onChange={(e) => setComment(e.target.value)} maxLength={1000} /></Field>
        </div>
      </Dialog>
      <ConfirmDialog open={restoreOf !== null} onOpenChange={(o) => !o && setRestoreOf(null)} title={t("Restaurer la version {n} ?", { n: restoreOf ?? "" })}
                     description={t("Une nouvelle version est créée à partir de celle-ci : rien n'est effacé, l'historique reste complet.")}
                     confirmLabel={t("Restaurer")} onConfirm={restore} />
    </div>
  );
}

/** Version history of a document selected in a list. */
export function VersionHistoryDialog({ docId, onClose }: { docId: string | null; onClose: () => void }) {
  const { data: doc } = useDocument(docId ?? "");
  if (!docId) return null;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={doc ? `${t("Versions")} — ${doc.title}` : t("Versions")} size="lg">
      <div className="-m-5 max-h-[70vh]">{doc ? <VersionsPanel doc={doc} /> : <div className="p-6"><Spinner /></div>}</div>
    </Dialog>
  );
}

export function RelationsPanel({ doc }: { doc: DocumentDetail }) {
  const { data } = useRelations(doc.id);
  if (!data?.length) return <p className="p-6 text-sm text-muted-foreground">{t("Aucune relation documentaire.")}</p>;
  return (
    <ul className="space-y-2 p-5">
      {data.map((r) => (
        <li key={r.id}>
          <Link to={`/documents/${r.document.id}`} className="flex items-center gap-3 rounded-md border p-3 hover:bg-muted/50">
            <Link2 className="size-4 text-muted-foreground" />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium">{r.document.title}</div>
              <div className="text-xs text-muted-foreground">{relationLabel(r.relation_type, r.direction)}</div>
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function InfoPanel({ doc }: { doc: DocumentDetail }) {
  const rows: [string, React.ReactNode][] = [
    ["Fichier d'origine", doc.original_file_name],
    ["Format", `${doc.mime_type}`],
    ["Taille", formatBytes(doc.file_size)],
    ["Pages", doc.page_count ?? "—"],
    ["Langue détectée", doc.language?.toUpperCase() ?? "—"],
    ["Version courante", `v${doc.current_version}`],
    ["Propriétaire", doc.owner_name ?? "—"],
    ["Déposé le", formatDateTime(doc.created_at)],
    ["Modifié le", formatDateTime(doc.updated_at)],
    ["Antivirus", <StepBadge key="av" status={doc.scan_status} />],
    ["OCR", <StepBadge key="ocr" status={doc.ocr_status} />],
    ["IA", <StepBadge key="ai" status={doc.ai_status} />],
    ["Conserver jusqu'au", doc.retention_until ? new Date(doc.retention_until).toLocaleDateString("fr-FR") + (doc.retention_status === "extended" ? " (prolongé)" : "") : doc.retention_status === "extended" ? "Conservation illimitée" : t("Pas de règle")],
    ["Blocage juridique", doc.legal_hold ? `Oui — ${doc.legal_hold_reason ?? ""}` : t("Non")],
    ["Identifiant (GUID)", <span key="id" className="flex items-start gap-1.5"><span className="select-all break-all font-mono text-[11px]">{doc.id}</span>
      <button type="button" className="shrink-0 text-muted-foreground hover:text-foreground" aria-label={t("Copier le GUID")} title={t("Copier le GUID")}
              onClick={() => navigator.clipboard?.writeText(doc.id).then(() => toast.success(t("GUID copié")))}><Copy className="size-3.5" /></button></span>],
    ["Empreinte SHA-256", <span key="sha" className="break-all font-mono text-[11px]">{doc.sha256}</span>],
  ];
  return (
    <dl className="divide-y px-5">
      {rows.map(([k, v]) => (
        <div key={k} className="grid grid-cols-[130px_1fr] gap-3 py-2.5 text-sm">
          <dt className="text-muted-foreground">{k}</dt>
          <dd className="min-w-0">{v}</dd>
        </div>
      ))}
      {doc.duplicate_of_id && (
        <div className="py-3 text-sm">
          <Link to={`/documents/${doc.duplicate_of_id}`} className="text-primary hover:underline">Voir le document original (doublon détecté)</Link>
        </div>
      )}
    </dl>
  );
}

const RELATION_LABELS: Record<string, [string, string]> = {
  split_into: ["Document extrait du lot", t("Lot d'origine")],
  copied_to: ["Copie", t("Original")],
  parent_of: ["Document enfant", t("Document parent")],
  replaces: ["Remplace", t("Remplacé par")],
  related: ["Lié", t("Lié")],
};

function relationLabel(type: string, direction: string) {
  const pair = RELATION_LABELS[type];
  if (pair) return direction === "outgoing" ? pair[0] : pair[1];
  return `${type} · ${direction === "outgoing" ? "sortante" : "entrante"}`;
}
