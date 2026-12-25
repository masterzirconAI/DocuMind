import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, CloudUpload, FileText, Loader2, X, XCircle } from "lucide-react";
import { UploadReview } from "@/features/UploadReview";
import { api, ApiError } from "@/api/client";
import { useDocumentTypes, useFolders, useInvalidateDocs } from "@/hooks/queries";
import type { DocumentDetail } from "@/types/api";
import { cn, formatBytes } from "@/utils/format";
import { Button, Field, Input, Select } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";

type Dup = { visible: { id: string; title: string; created_at: string; type: string | null }[]; hidden: number };
type Item = { file: File; state: "queued" | "uploading" | "done" | "error" | "skipped"; message?: string; doc?: DocumentDetail;
  sha?: string; dup?: Dup | null; confirmed?: boolean };

async function sha256(file: File): Promise<string | undefined> {
  try {
    if (!crypto?.subtle || file.size > 200 * 1024 * 1024) return undefined;
    const buf = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
  } catch { return undefined; }
}

const ACCEPT = ".pdf,.png,.jpg,.jpeg,.tif,.tiff,.txt,.csv,.md,.docx,.xlsx,.pptx,.eml";

export function UploadDialog({
  open,
  onOpenChange,
  defaultFolder,
  initialFiles,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  defaultFolder: string | null;
  initialFiles?: File[] | null;
}) {
  const { data: folders = [] } = useFolders();
  const { data: types = [] } = useDocumentTypes();
  const invalidate = useInvalidateDocs();
  const [items, setItems] = useState<Item[]>([]);
  const [folder, setFolder] = useState<string>(defaultFolder ?? "");
  const [docType, setDocType] = useState("");
  const [tags, setTags] = useState("");
  const [dragging, setDragging] = useState(false);
  const [running, setRunning] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) setFolder(defaultFolder ?? "");
  }, [open, defaultFolder]);

  const [review, setReview] = useState<string | null>(null);
  const add = useCallback((files: FileList | File[]) => {
    const list = Array.from(files);
    setItems((prev) => [...prev, ...list.map((file) => ({ file, state: "queued" as const }))]);
    // checksum in the browser, then ask whether these files already exist in the organisation
    void (async () => {
      const hashes = await Promise.all(list.map(sha256));
      const known = hashes.filter(Boolean) as string[];
      let dups: Record<string, Dup> = {};
      if (known.length) {
        try { dups = await api<Record<string, Dup>>("/documents/duplicates", { method: "POST", body: { hashes: known } }); } catch { /* checked again server-side */ }
      }
      setItems((prev) => prev.map((it) => {
        const k = list.indexOf(it.file);
        if (k < 0) return it;
        const h = hashes[k];
        return { ...it, sha: h, dup: h ? dups[h] ?? null : null };
      }));
    })();
  }, []);

  useEffect(() => {
    if (open && initialFiles?.length) add(initialFiles);
  }, [open, initialFiles, add]);

  const start = async () => {
    setRunning(true);
    for (let i = 0; i < items.length; i++) {
      if (items[i].state === "done" || items[i].state === "skipped") continue;
      if (items[i].dup && !items[i].confirmed) {
        setItems((prev) => prev.map((it, j) => (j === i ? { ...it, state: "skipped", message: "Non importé : ce document existe déjà" } : it)));
        continue;
      }
      setItems((prev) => prev.map((it, j) => (j === i ? { ...it, state: "uploading" } : it)));
      const fd = new FormData();
      fd.append("file", items[i].file);
      if (folder) fd.append("folder_id", folder);
      if (docType) fd.append("document_type_id", docType);
      if (tags.trim()) fd.append("tags", tags);
      try {
        const doc = await api<DocumentDetail>("/documents", { method: "POST", body: fd });
        setItems((prev) =>
          prev.map((it, j) =>
            j === i
              ? { ...it, state: "done", doc, message: doc.duplicate_of_id ? "Doublon d'un document existant" : undefined }
              : it,
          ),
        );
      } catch (e) {
        setItems((prev) =>
          prev.map((it, j) => (j === i ? { ...it, state: "error", message: e instanceof ApiError ? e.message : "Erreur" } : it)),
        );
      }
    }
    setRunning(false);
    invalidate();
    setItems((prev) => {
      const ok = prev.filter((it) => it.state === "done" && it.doc);
      if (ok.length === 1) setReview(ok[0].doc!.id);
      return prev;
    });
  };

  const close = (o: boolean) => {
    if (running) return;
    onOpenChange(o);
    if (!o) {
      setItems([]);
      setReview(null);
      setDocType("");
      setTags("");
      setFolder(defaultFolder ?? "");
    }
  };

  const done = items.length > 0 && items.every((i) => i.state === "done" || i.state === "error" || i.state === "skipped");
  if (review) {
    return (
      <Dialog open={open} onOpenChange={close} title="Document importé" size="xl"
              description="Vérification, OCR et extraction terminés : contrôlez le document et ses métadonnées."
              footer={<>{items.filter((i) => i.state === "done").length > 1 && <Button variant="outline" onClick={() => setReview(null)}>Retour à la liste</Button>}
                <Button onClick={() => close(false)}>Terminer</Button></>}>
        <UploadReview documentId={review} />
      </Dialog>
    );
  }

  return (
    <Dialog
      open={open}
      onOpenChange={close}
      title="Déposer des documents"
      description="Chaque fichier est contrôlé et haché (SHA-256) : un document déjà présent est signalé avant l'import. Il est ensuite stocké, océrisé et ses métadonnées extraites."
      size="lg"
      footer={
        done ? (
          <Button onClick={() => close(false)}>Terminer</Button>
        ) : (
          <>
            <Button variant="outline" onClick={() => close(false)} disabled={running}>Annuler</Button>
            <Button onClick={start} loading={running} disabled={!items.length}>
              Déposer {items.length > 0 && `(${items.length})`}
            </Button>
          </>
        )
      }
    >
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Dossier">
          <Select value={folder} onChange={(e) => setFolder(e.target.value)} disabled={running}>
            <option value="">Racine</option>
            {folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </Select>
        </Field>
        <Field label="Type documentaire" hint="Sinon : classification IA (phase 3)">
          <Select value={docType} onChange={(e) => setDocType(e.target.value)} disabled={running}>
            <option value="">À déterminer</option>
            {types.filter((t) => t.is_active).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </Select>
        </Field>
        <Field label="Tags" hint="Séparés par des virgules">
          <Input value={tags} onChange={(e) => setTags(e.target.value)} disabled={running} placeholder="finance, 2026" />
        </Field>
      </div>

      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); add(e.dataTransfer.files); }}
        onClick={() => inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => e.key === "Enter" && inputRef.current?.click()}
        className={cn(
          "mt-5 flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-10 text-center transition-colors",
          dragging ? "border-primary bg-accent" : "border-border hover:border-primary/50 hover:bg-muted/50",
        )}
      >
        <CloudUpload className="size-8 text-primary" />
        <p className="mt-3 text-sm font-medium">Glissez-déposez vos fichiers ici</p>
        <p className="mt-1 text-xs text-muted-foreground">PDF, images (OCR), Office, texte — 100 Mo max par fichier</p>
        <input ref={inputRef} type="file" multiple accept={ACCEPT} className="hidden"
               onChange={(e) => e.target.files && add(e.target.files)} />
      </div>

      {items.length > 0 && (
        <ul className="mt-4 divide-y rounded-lg border">
          {items.map((it, i) => (
            <li key={i} className="flex items-center gap-3 px-3 py-2.5 text-sm">
              <FileText className="size-4 shrink-0 text-muted-foreground" />
              <div className="min-w-0 flex-1">
                <div className="truncate font-medium">{it.file.name}</div>
                <div className={cn("text-xs", it.state === "error" ? "text-destructive" : "text-muted-foreground")}>
                  {it.message ?? formatBytes(it.file.size)}
                </div>
              </div>
              {it.dup && it.state === "queued" && (
                <label className="flex shrink-0 cursor-pointer items-center gap-1.5 rounded-md border border-amber-500/40 bg-amber-500/10 px-2 py-1 text-[11px] text-amber-800 dark:text-amber-200" data-testid="dup-warning">
                  <AlertTriangle className="size-3.5" />
                  {it.dup.visible.length ? `Existe déjà : « ${it.dup.visible[0].title} »` : "Un document identique existe déjà"}
                  <input type="checkbox" className="ml-1 size-3.5" checked={!!it.confirmed} data-testid="dup-confirm"
                         onChange={(e) => setItems((p) => p.map((x, j) => (j === i ? { ...x, confirmed: e.target.checked } : x)))} />
                  Importer quand même
                </label>
              )}
              {it.state === "done" && it.doc && (
                <button type="button" className="text-xs font-medium text-primary hover:underline" onClick={() => setReview(it.doc!.id)}>Voir</button>
              )}
              {it.state === "skipped" && <AlertTriangle className="size-4 text-amber-600" />}
              {it.state === "uploading" && <Loader2 className="size-4 animate-spin text-primary" />}
              {it.state === "done" && <CheckCircle2 className="size-4 text-success" />}
              {it.state === "error" && <XCircle className="size-4 text-destructive" />}
              {it.state === "queued" && !running && (
                <button aria-label="Retirer" onClick={() => setItems((p) => p.filter((_, j) => j !== i))}>
                  <X className="size-4 text-muted-foreground" />
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}
