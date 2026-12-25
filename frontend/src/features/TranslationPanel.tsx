/** Translations of a document: request a language, then read the original and the translation side by side. */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Languages, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { usePages } from "@/hooks/queries";
import type { DocumentDetail } from "@/types/api";
import { cn } from "@/utils/format";
import { Button, Select } from "@/components/ui/primitives";

interface Tr { language: string; label: string; status: string; error: string | null; pages: number }
export const LANGS: Record<string, string> = { fr: "Français", en: "Anglais", ar: "Arabe", es: "Espagnol", de: "Allemand", it: "Italien", pt: "Portugais", nl: "Néerlandais", zh: "Chinois", tr: "Turc" };

export function TranslationPanel({ doc }: { doc: DocumentDetail }) {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["translations", doc.id], queryFn: () => api<Tr[]>(`/documents/${doc.id}/translations`),
                          refetchInterval: (q) => (q.state.data ?? []).some((x) => ["pending", "running"].includes(x.status)) ? 3000 : false });
  const [lang, setLang] = useState<string | null>(null);
  const [want, setWant] = useState("en");
  const current = lang ?? list.data?.find((x) => x.status === "completed")?.language ?? null;
  const pages = usePages(doc.id, doc.current_version);
  const tr = useQuery({ queryKey: ["translation", doc.id, current], enabled: !!current,
                        queryFn: () => api<{ pages: { page: number; text: string }[]; status: string }>(`/documents/${doc.id}/translations/${current}`) });
  const request = async () => {
    try {
      await api("/documents/translate", { method: "POST", body: { ids: [doc.id], languages: [want] } });
      toast.success(t("Traduction lancée"));
      setLang(want);
      qc.invalidateQueries({ queryKey: ["translations", doc.id] });
    } catch (e) { toast.error((e as Error).message); }
  };
  return (
    <div className="flex h-full flex-col" data-testid="translation-panel">
      <div className="flex flex-wrap items-center gap-2 border-b p-3">
        <Languages className="size-4 text-primary" />
        {(list.data ?? []).map((x) => (
          <button key={x.language} type="button" onClick={() => setLang(x.language)}
                  className={cn("rounded-full border px-2.5 py-0.5 text-xs", current === x.language ? "border-primary bg-primary/10 text-primary" : "hover:bg-muted")}>
            {LANGS[x.language] ?? x.language}{["pending", "running"].includes(x.status) && <Loader2 className="ml-1 inline size-3 animate-spin" />}
            {x.status === "failed" && " ⚠"}
          </button>))}
        <div className="ml-auto flex items-center gap-2">
          <Select value={want} onChange={(e) => setWant(e.target.value)} className="h-8 w-36 text-xs" aria-label={t("Langue")}>
            {Object.entries(LANGS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Button size="sm" onClick={request} data-testid="translate-request">{t("Traduire")}</Button>
        </div>
      </div>
      {!current ? <p className="p-5 text-sm text-muted-foreground">{t("Aucune traduction. Choisissez une langue puis « Traduire ».")}</p> : (
        <div className="grid min-h-0 flex-1 grid-cols-2 divide-x overflow-y-auto text-sm">
          <div className="space-y-3 p-4"><div className="text-xs font-medium text-muted-foreground">{t("Original")}</div>
            {(pages.data ?? []).map((p) => <p key={p.page_number} className="whitespace-pre-wrap">{p.text}</p>)}</div>
          <div className="space-y-3 p-4"><div className="text-xs font-medium text-muted-foreground">{LANGS[current] ?? current}</div>
            {tr.data?.status === "failed" && <p className="text-destructive">{list.data?.find((x) => x.language === current)?.error}</p>}
            {(tr.data?.pages ?? []).map((p) => <p key={p.page} className="whitespace-pre-wrap">{p.text}</p>)}
            {["pending", "running"].includes(tr.data?.status ?? "") && <p className="flex items-center gap-2 text-muted-foreground"><Loader2 className="size-4 animate-spin" /> {t("Traduction en cours…")}</p>}
          </div>
        </div>
      )}
    </div>
  );
}
