/** « Traduction magique » : the document translated into a new, editable Word document in one click. */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Loader2, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { cn } from "@/utils/format";
import { Dialog } from "@/components/ui/overlay";

const CHOICES: { code: string; native: string; label: string; sample: string }[] = [
  { code: "en", native: "English", label: "Anglais", sample: "Hello" },
  { code: "de", native: "Deutsch", label: "Allemand", sample: "Hallo" },
  { code: "fr", native: "Français", label: "Français", sample: "Bonjour" },
  { code: "ar", native: "العربية", label: "Arabe", sample: "مرحبا" },
  { code: "zh", native: "中文", label: "Chinois", sample: "你好" },
];

export function MagicTranslateDialog({ doc, onClose }: { doc: { id: string; title: string; language: string | null }; onClose: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const go = async (code: string, label: string) => {
    setBusy(code);
    try {
      const r = await api<{ status: string; document_id: string | null; created: boolean }>(`/documents/${doc.id}/magic-translate`, { method: "POST", body: { language: code } });
      qc.invalidateQueries({ queryKey: ["translations", doc.id] });
      if (r.status === "ready" && r.document_id) {
        toast.success(r.created ? t("Document traduit créé") : t("Ce document était déjà traduit"), { action: { label: t("Ouvrir"), onClick: () => navigate(`/documents/${r.document_id}`) } });
      } else {
        toast.success(`${t("Traduction en")} ${t(label).toLowerCase()} ${t("lancée : vous serez prévenu dès que le document traduit sera prêt.")}`);
      }
      onClose();
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(null); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("Traduction magique")}
            description={t("Choisissez une langue : un nouveau document Word traduit est créé à côté de l'original, dans le même dossier, relié à lui. L'original ne change pas.")}>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {CHOICES.map((c) => {
          const same = !!doc.language && doc.language.startsWith(c.code);
          return (
            <button key={c.code} type="button" disabled={same || !!busy} onClick={() => go(c.code, c.label)}
                    className={cn("group relative flex flex-col items-start gap-1 rounded-xl border p-4 text-left transition",
                                  same ? "cursor-not-allowed opacity-50" : "hover:border-primary hover:bg-primary/5 hover:shadow-sm focus-visible:ring-2 focus-visible:ring-primary")}>
              <span className="text-2xl font-semibold" dir={c.code === "ar" ? "rtl" : undefined} lang={c.code}>{c.sample}</span>
              <span className="text-sm font-medium" lang={c.code}>{c.native}</span>
              <span className="text-xs text-muted-foreground">{same ? t("Langue du document") : t(c.label)}</span>
              {busy === c.code ? <Loader2 className="absolute right-3 top-3 size-4 animate-spin text-primary" />
                : <Sparkles className="absolute right-3 top-3 size-4 text-violet-500 opacity-0 transition group-hover:opacity-100" />}
            </button>
          );
        })}
      </div>
    </Dialog>
  );
}
