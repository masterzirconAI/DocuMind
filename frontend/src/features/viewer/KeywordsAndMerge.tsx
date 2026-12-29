import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, FileStack, Hash, Search, Tags, Upload, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useDocuments, useInvalidateDocs } from "@/hooks/queries";
import type { DocumentDetail } from "@/types/api";
import { Button, Field, Input, Select } from "@/components/ui/primitives";
import { Dialog } from "@/components/ui/overlay";
import { cn } from "@/utils/format";
import { t } from "@/i18n";

const HIDE_KEY = "dm.viewer.keywords.hidden";

/** Right side of the viewer: the document's tags and most significant terms; can be folded away (remembered). */
export function KeywordsBar({ doc }: { doc: DocumentDetail }) {
  const navigate = useNavigate();
  const [hidden, setHidden] = useState<boolean>(() => { try { return localStorage.getItem(HIDE_KEY) === "1"; } catch { return false; } });
  const toggle = () => { const v = !hidden; setHidden(v); try { localStorage.setItem(HIDE_KEY, v ? "1" : "0"); } catch { /* storage unavailable */ } };
  const { data } = useQuery({
    queryKey: ["keywords", doc.id, doc.current_version, doc.status],
    queryFn: () => api<{ tags: string[]; keywords: { term: string; count: number }[]; has_text: boolean }>(`/documents/${doc.id}/keywords`),
    enabled: !hidden,
  });
  return (
    <div className="border-b">
      <button type="button" onClick={toggle} aria-expanded={!hidden}
              className="flex w-full items-center gap-2 px-3 py-2 text-xs font-medium text-muted-foreground hover:text-foreground">
        <Hash className="size-3.5" /> {t("Mots-clés")}
        {!hidden && data && <span className="rounded-full bg-muted px-1.5 text-[10px]">{data.tags.length + data.keywords.length}</span>}
        <span className="ml-auto inline-flex items-center gap-1">{hidden ? t("Afficher") : t("Masquer")}{hidden ? <ChevronDown className="size-3.5" /> : <ChevronUp className="size-3.5" />}</span>
      </button>
      {!hidden && (
        <div className="max-h-32 overflow-y-auto px-3 pb-2.5">
          {!data ? <p className="text-xs text-muted-foreground">{t("Chargement…")}</p> : (
            <div className="flex flex-wrap gap-1.5">
              {data.tags.map((tag) => (
                <button key={`t-${tag}`} type="button" onClick={() => navigate(`/documents?tag=${encodeURIComponent(tag)}`)}
                        className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary hover:bg-primary/20"
                        title={t("Documents avec cette étiquette")}><Tags className="size-3" />{tag}</button>
              ))}
              {data.keywords.map((k) => (
                <button key={`k-${k.term}`} type="button" onClick={() => navigate(`/documents?q=${encodeURIComponent(k.term)}`)}
                        className="rounded-full border px-2 py-0.5 text-[11px] text-foreground/80 hover:bg-muted"
                        title={t("{n} occurrence(s) — rechercher ce terme", { n: k.count })}>{k.term}</button>
              ))}
              {!data.tags.length && !data.keywords.length && (
                <p className="text-xs text-muted-foreground">{data.has_text ? t("Aucun mot-clé significatif.") : t("Les mots-clés apparaîtront après la lecture du texte (OCR).")}</p>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** Concatenate the current document with existing documents and/or an imported file (new version). */
export function ConcatenateDialog({ doc, onClose }: { doc: DocumentDetail; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState<{ id: string; title: string }[]>([]);
  const [position, setPosition] = useState<"end" | "start">("end");
  const [busy, setBusy] = useState(false);
  const [fileName, setFileName] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const invalidate = useInvalidateDocs();
  const qc = useQueryClient();
  const list = useDocuments({ q: q || undefined, page_size: 8, sort: q ? "relevance" : "created_at", order: "desc" });
  const candidates = (list.data?.items ?? []).filter((d) => d.id !== doc.id && !picked.some((p) => p.id === d.id));

  const submit = async () => {
    const file = fileRef.current?.files?.[0];
    if (!picked.length && !file) { toast.error(t("Choisissez un document ou importez un fichier")); return; }
    setBusy(true);
    const fd = new FormData();
    if (picked.length) fd.append("document_ids", picked.map((p) => p.id).join(","));
    if (file) fd.append("file", file);
    fd.append("position", position);
    try {
      await api(`/documents/${doc.id}/concatenate`, { method: "POST", body: fd });
      toast.success(t("Documents concaténés : nouvelle version créée"));
      invalidate();
      qc.invalidateQueries({ queryKey: ["versions", doc.id] });
      onClose();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("Concaténer avec « {t} »", { t: doc.title })} size="lg"
            description={t("Les pages choisies sont ajoutées au document courant, qui devient un PDF dans une nouvelle version. Les documents sources ne sont pas modifiés ; les versions précédentes restent dans l'historique.")}
            footer={<><Button variant="outline" onClick={onClose}>{t("Annuler")}</Button><Button loading={busy} onClick={submit}><FileStack /> {t("Concaténer")}</Button></>}>
      <div className="space-y-4">
        <Field label={t("Documents existants")}>
          <Input icon={Search} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Rechercher un document par titre, contenu ou GUID…")} />
        </Field>
        {picked.length > 0 && (
          <ol className="space-y-1">
            {picked.map((p, i) => (
              <li key={p.id} className="flex items-center gap-2 rounded-md border bg-accent/40 px-2.5 py-1.5 text-sm">
                <span className="w-5 text-xs text-muted-foreground">{i + 1}.</span><span className="min-w-0 flex-1 truncate">{p.title}</span>
                <button type="button" aria-label={t("Retirer")} onClick={() => setPicked(picked.filter((x) => x.id !== p.id))}><X className="size-3.5" /></button>
              </li>
            ))}
          </ol>
        )}
        <ul className="max-h-48 divide-y overflow-y-auto rounded-md border">
          {candidates.map((d) => (
            <li key={d.id}>
              <button type="button" onClick={() => setPicked([...picked, { id: d.id, title: d.title }])}
                      className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-muted/60">
                <span className="min-w-0 flex-1 truncate">{d.title}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{d.extension.toUpperCase()}{d.page_count ? ` · ${d.page_count} p.` : ""}</span>
              </button>
            </li>
          ))}
          {!candidates.length && <li className="px-3 py-4 text-center text-xs text-muted-foreground">{t("Aucun document trouvé.")}</li>}
        </ul>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("Ou importer un fichier")} hint={t("PDF, image, Word, Excel, PowerPoint…")}>
            <label className={cn("flex cursor-pointer items-center gap-2 rounded-md border border-dashed px-3 py-2 text-sm hover:bg-muted/50", fileName && "border-primary text-primary")}>
              <Upload className="size-4" /> <span className="truncate">{fileName ?? t("Choisir un fichier")}</span>
              <input ref={fileRef} type="file" className="sr-only" onChange={(e) => setFileName(e.target.files?.[0]?.name ?? null)} />
            </label>
          </Field>
          <Field label={t("Position")}>
            <Select value={position} onChange={(e) => setPosition(e.target.value as "end" | "start")}>
              <option value="end">{t("À la fin du document courant")}</option>
              <option value="start">{t("Au début du document courant")}</option>
            </Select>
          </Field>
        </div>
      </div>
    </Dialog>
  );
}
