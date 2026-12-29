import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ScanText, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useInvalidateDocs, useJobs } from "@/hooks/queries";
import type { DocumentDetail } from "@/types/api";
import { LogoMark } from "@/components/Logo";
import { cn } from "@/utils/format";
import { t } from "@/i18n";

const STEPS: [string, string][] = [["text_extraction", "Lecture du texte (OCR)"], ["language", "Détection de la langue"], ["indexing", "Indexation pour la recherche"]];

/** Re-run the OCR of a document. */
export async function rerunOcr(docId: string): Promise<void> {
  await api(`/documents/${docId}/ocr`, { method: "POST" });
}

/** While a document is being OCR'd: the app logo filling up with the real progress of the pipeline steps. */
export function OcrProgress({ doc, watch, onDone }: { doc: DocumentDetail; watch: boolean; onDone: () => void }) {
  const active = watch || doc.ocr_status === "running" || doc.ocr_status === "pending";
  const { data: jobs } = useJobs(doc.id, active);
  const invalidate = useInvalidateDocs();
  const qc = useQueryClient();
  const [shown, setShown] = useState(active);
  const byStep = Object.fromEntries((jobs ?? []).map((j) => [j.step, j]));
  const finished = (s: string) => ["completed", "skipped", "not_configured"].includes(byStep[s]?.status ?? "");
  const failed = STEPS.some(([s]) => byStep[s]?.status === "failed");
  const done = STEPS.filter(([s]) => finished(s)).length;
  const running = STEPS.find(([s]) => byStep[s]?.status === "running");
  const pct = Math.round(((done + (running ? 0.5 : 0)) / STEPS.length) * 100);
  const complete = !!jobs && done === STEPS.length;

  useEffect(() => { if (active) setShown(true); }, [active]);
  useEffect(() => {
    if (!shown || !jobs) return;
    if (complete || failed) {
      invalidate();
      qc.invalidateQueries({ queryKey: ["pages", doc.id] });
      if (watch) (failed ? toast.error(t("L'océrisation a échoué : voir l'onglet Traitement")) : toast.success(t("Océrisation terminée")));
      const timer = setTimeout(() => { setShown(false); onDone(); }, failed ? 4000 : 1800);
      return () => clearTimeout(timer);
    }
  }, [complete, failed, shown, jobs]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!shown) return null;
  const r = 30, c = 2 * Math.PI * r;
  return (
    <div role="status" aria-live="polite" aria-label={t("Océrisation en cours")}
         className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center bg-background/70 backdrop-blur-[2px]">
      <div className="pointer-events-auto w-72 rounded-2xl border bg-card p-5 text-center shadow-xl">
        <div className="relative mx-auto size-20">
          <svg viewBox="0 0 72 72" className="absolute inset-0 -rotate-90" aria-hidden="true">
            <circle cx="36" cy="36" r={r} fill="none" strokeWidth="5" className="stroke-muted" />
            <circle cx="36" cy="36" r={r} fill="none" strokeWidth="5" strokeLinecap="round"
                    className={cn("transition-[stroke-dashoffset] duration-700", failed ? "stroke-destructive" : "stroke-primary")}
                    strokeDasharray={c} strokeDashoffset={c * (1 - pct / 100)} />
          </svg>
          <span className={cn("absolute inset-0 m-auto flex size-11 items-center justify-center", !complete && !failed && "animate-pulse motion-reduce:animate-none")}>
            <LogoMark className="size-11" />
          </span>
        </div>
        <div className="mt-3 text-sm font-semibold">{failed ? t("Océrisation en échec") : complete ? t("Océrisation terminée") : t("Océrisation en cours…")}</div>
        <div className="text-2xl font-semibold tabular-nums">{pct} %</div>
        <ul className="mt-3 space-y-1 text-left text-xs">
          {STEPS.map(([s, label]) => {
            const st = byStep[s]?.status;
            return (
              <li key={s} className={cn("flex items-center gap-2", st === "running" ? "font-medium text-foreground" : "text-muted-foreground")}>
                {finished(s) ? <CheckCircle2 className="size-3.5 text-success" /> : st === "failed" ? <XCircle className="size-3.5 text-destructive" />
                  : <ScanText className={cn("size-3.5", st === "running" && "animate-pulse text-primary")} />}
                {t(label)}
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
