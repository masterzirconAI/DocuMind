/** After an upload: a few seconds of checks and extraction, then the document, its metadata, its checksums and the
 *  metadata found on it that the type does not have yet (import all or a selection). */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Copy, Fingerprint, Loader2, Sparkles, Wand2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { useDocument, useDocumentTypes } from "@/hooks/queries";
import { cn } from "@/utils/format";
import { Badge, Button, Select } from "@/components/ui/primitives";
import { DocumentStatusBadge } from "@/components/StatusBadge";
import { Preview } from "@/features/viewer/Preview";
import { MetadataPanel } from "@/features/viewer/MetadataPanel";
import { SpreadsheetPanel, isSpreadsheet } from "@/features/SpreadsheetPanel";

interface Found { label: string; technical_name: string; value: string; data_type: string; source?: string; field?: string; current?: unknown }
interface Discovery {
  found: number; configured: number; configured_fields: number; document_type: string | null; matched: Found[]; extra: Found[];
  can_import: boolean; checksums: { file_sha256: string; content_sha256: string | null; duplicate_of_id: string | null };
}

const MIN_WAIT_MS = 3000;

export function UploadReview({ documentId }: { documentId: string }) {
  const qc = useQueryClient();
  const [ready, setReady] = useState(false);
  const [started] = useState(() => Date.now());
  const doc = useDocument(documentId);
  const types = useDocumentTypes();
  const processing = !doc.data || ["uploaded", "processing"].includes(doc.data.status) && doc.data.ocr_status !== "completed";

  // at least 3 s of « vérification », then wait for OCR / extraction (polling), max ~20 s
  useEffect(() => {
    if (ready) return;
    const id = setInterval(() => {
      const elapsed = Date.now() - started;
      if (elapsed >= MIN_WAIT_MS && (!processing || elapsed > 20_000)) setReady(true);
      else void qc.invalidateQueries({ queryKey: ["document", documentId] });
    }, 1000);
    return () => clearInterval(id);
  }, [ready, processing, started, qc, documentId]);

  const disc = useQuery({
    queryKey: ["discovery", documentId], enabled: ready,
    queryFn: () => api<Discovery>(`/documents/${documentId}/metadata-discovery`),
  });
  const [pick, setPick] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (disc.data) setPick(new Set(disc.data.extra.map((f) => f.technical_name))); }, [disc.data]);

  if (!ready || !doc.data) {
    return (
      <div className="flex flex-col items-center gap-3 py-14 text-center" data-testid="upload-checking">
        <Loader2 className="size-8 animate-spin text-primary" />
        <div className="text-sm font-medium">{t("Vérification et extraction des métadonnées…")}</div>
        <div className="text-xs text-muted-foreground">{t("Empreinte, OCR, classement et lecture des informations du document.")}</div>
      </div>
    );
  }
  const d = doc.data;
  const type = types.data?.find((x) => x.id === d.document_type?.id);
  const importFields = async (fields: string[] | null) => {
    setBusy(true);
    try {
      const r = await api<{ added: string[] }>(`/documents/${documentId}/metadata-discovery/import`, { method: "POST", body: { fields } });
      toast.success(`${r.added.length} ${t("métadonnée(s) ajoutée(s) au type")} « ${disc.data?.document_type} »`);
      qc.invalidateQueries({ queryKey: ["discovery", documentId] });
      qc.invalidateQueries({ queryKey: ["document", documentId] });
      qc.invalidateQueries({ queryKey: ["document-types"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  const ds = disc.data;
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["document", documentId] });
    qc.invalidateQueries({ queryKey: ["discovery", documentId] });
  };
  const setType = async (id: string) => {
    try { await api(`/documents/${documentId}`, { method: "PATCH", body: { document_type_id: id } }); refresh(); }
    catch (e) { toast.error((e as Error).message); }
  };
  const processAuto = async () => {
    setBusy(true);
    try {
      await api("/auto-processing/process", { method: "POST", body: { ids: [documentId] } });
      toast.success(t("Traitement automatique lancé"));
      setTimeout(refresh, 4000);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_380px]" data-testid="upload-review">
      <div className="min-h-[360px] overflow-hidden rounded-xl border bg-muted/30"><Preview doc={d} version={d.current_version} /></div>
      <div className="space-y-4">
        <div>
          <div className="flex items-center gap-2 font-semibold"><CheckCircle2 className="size-4 text-emerald-600" /> {d.title}</div>
          <div className="mt-1 flex flex-wrap gap-1.5">
            {d.document_type ? <Badge tone="blue">{d.document_type.name}</Badge> : <Badge tone="neutral">{t("Non classé")}</Badge>}
            <DocumentStatusBadge status={d.status} />
          </div>
          {!d.document_type && (
            <div className="mt-2 flex gap-2">
              <Select value="" onChange={(e) => e.target.value && setType(e.target.value)} aria-label={t("Type documentaire")} className="h-9 flex-1 text-sm">
                <option value="">{t("Choisir le type du document…")}</option>
                {(types.data ?? []).filter((x) => x.is_active).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
              </Select>
              {d.status === "uploaded" && (
                <Button size="sm" variant="outline" onClick={processAuto} loading={busy}><Wand2 className="size-3.5" /> {t("Classer automatiquement")}</Button>
              )}
            </div>
          )}
        </div>
        {ds && (
          <div className="rounded-lg border p-3 text-xs">
            <div className="flex items-center gap-1.5 font-medium"><Fingerprint className="size-3.5" /> {t("Empreintes")}</div>
            <div className="mt-1 font-mono text-[11px] text-muted-foreground">{t("Fichier")} : {ds.checksums.file_sha256.slice(0, 16)}…</div>
            <div className="font-mono text-[11px] text-muted-foreground">{t("Contenu (après OCR)")} : {ds.checksums.content_sha256 ? `${ds.checksums.content_sha256.slice(0, 16)}…` : "—"}</div>
            {ds.checksums.duplicate_of_id && (
              <div className="mt-2 flex items-center gap-1.5 text-amber-700 dark:text-amber-300"><Copy className="size-3.5" />
                {t("Même contenu qu'un document existant")} — <Link className="underline" to={`/documents/${ds.checksums.duplicate_of_id}`}>{t("l'ouvrir")}</Link></div>
            )}
          </div>
        )}
        {disc.isLoading && <div className="flex items-center gap-2 text-xs text-muted-foreground"><Loader2 className="size-3.5 animate-spin" /> {t("Lecture des informations du document…")}</div>}
        {ds && (
          <div className="rounded-lg border border-primary/25 bg-primary/5 p-3 text-sm" data-testid="discovery">
            <div className="flex items-center gap-1.5 font-semibold"><Sparkles className="size-4 text-primary" />
              {ds.found} {t("métadonnée(s) trouvée(s) sur le document")}</div>
            <p className="mt-1 text-xs text-muted-foreground">
              {ds.configured} {t("correspondent à des champs déjà configurés")}{ds.document_type ? ` (${ds.document_type})` : ""} ;
              {" "}{ds.extra.length} {t("ne sont pas encore configurées.")}
            </p>
            {ds.extra.length > 0 && (
              <>
                <ul className="mt-2 max-h-48 space-y-1 overflow-y-auto">
                  {ds.extra.map((f) => (
                    <li key={f.technical_name}>
                      <label className="flex cursor-pointer items-start gap-2 rounded-md px-1.5 py-1 text-xs hover:bg-background/70">
                        <input type="checkbox" className="mt-0.5 size-3.5 accent-[hsl(var(--primary))]" disabled={!ds.can_import}
                               checked={pick.has(f.technical_name)}
                               onChange={(e) => { const n = new Set(pick); if (e.target.checked) n.add(f.technical_name); else n.delete(f.technical_name); setPick(n); }} />
                        <span className="min-w-0 flex-1"><span className="font-medium">{f.label}</span> <span className="text-muted-foreground">· {f.value}</span></span>
                        <span className="shrink-0 text-[10px] text-muted-foreground">{f.data_type}</span>
                      </label>
                    </li>))}
                </ul>
                {ds.can_import ? (
                  <div className="mt-2 flex gap-2">
                    <Button size="sm" onClick={() => importFields(null)} loading={busy} data-testid="discovery-import-all"><Wand2 className="size-3.5" /> {t("Tout importer")}</Button>
                    <Button size="sm" variant="outline" disabled={!pick.size || busy} onClick={() => importFields([...pick])}>{t("Importer la sélection")} ({pick.size})</Button>
                  </div>
                ) : (
                  <p className={cn("mt-2 flex items-start gap-1.5 text-xs text-muted-foreground")}><AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
                    {d.document_type ? t("Seul un administrateur des types documentaires peut ajouter ces champs.") : t("Choisissez d'abord le type du document : les champs s'ajouteront à ce type.")}</p>
                )}
              </>
            )}
          </div>
        )}
        {isSpreadsheet(d.extension) && <SpreadsheetPanel documentId={d.id} />}
        <div className="max-h-[320px] overflow-y-auto"><MetadataPanel doc={d} type={type} /></div>
        <Link to={`/documents/${d.id}`} className="inline-block text-sm font-medium text-primary hover:underline">{t("Ouvrir le document")}</Link>
      </div>
    </div>
  );
}
