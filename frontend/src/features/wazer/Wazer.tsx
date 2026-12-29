import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertOctagon, AlertTriangle, ArrowRight, Info, Radar, ShieldCheck, Sparkles, X } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/api/client";
import { useSessionStore } from "@/stores/session";
import { Button } from "@/components/ui/primitives";
import { cn, formatDateTime } from "@/utils/format";
import { t } from "@/i18n";

type Finding = { code: string; severity: "high" | "medium" | "low"; title: string; advice: string; count: number; link: string;
                 documents: { id: string | null; title: string }[] };
type Audit = { generated_at: string; documents_checked: number; score: number; findings: Finding[]; summary: string; ai_summary: string | null };
type Summary = { score: number; total: number; by_severity: { high: number; medium: number; low: number } };

const SEV = {
  high: { label: "Prioritaire", icon: AlertOctagon, cls: "text-destructive bg-destructive/10 border-destructive/30" },
  medium: { label: "À surveiller", icon: AlertTriangle, cls: "text-warning bg-warning/10 border-warning/30" },
  low: { label: "Information", icon: Info, cls: "text-muted-foreground bg-muted border-border" },
} as const;

/** Wazer: a small floating radar that runs an audit of what the person can see and lists the anomalies. */
export function Wazer() {
  const session = useSessionStore((s) => s.session);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [audit, setAudit] = useState<Audit | null>(null);
  const [running, setRunning] = useState(false);
  const summary = useQuery({ queryKey: ["wazer", "summary"], queryFn: () => api<Summary>("/wazer/summary"),
                             refetchInterval: 300_000, enabled: !!session?.tenant && !session?.supervision });
  if (!session?.tenant || session.supervision) return null;
  const high = summary.data?.by_severity.high ?? 0;
  const trial = !!session.tenant.trial_ends_at;

  const run = async () => {
    setRunning(true);
    try {
      setAudit(await api<Audit>("/wazer/audit", { method: "POST" }));
      qc.invalidateQueries({ queryKey: ["wazer", "summary"] });
    } catch (e) { toast.error((e as Error).message); } finally { setRunning(false); }
  };

  return (
    <>
      <button type="button" onClick={() => { setOpen(true); if (!audit) void run(); }} aria-label={t("Wazer, audit des anomalies")} title={t("Wazer — lancer un audit")}
              className={cn("fixed right-3 z-30 flex size-8 items-center justify-center rounded-full border bg-card/80 text-muted-foreground opacity-80 shadow-sm backdrop-blur transition hover:opacity-100 hover:text-primary print:hidden",
                            trial ? "top-[11rem]" : "top-[8.75rem]")}>
        <Radar className={cn("size-4", running && "animate-spin motion-reduce:animate-none")} />
        {high > 0 && <span className="absolute -right-1 -top-1 flex size-4 items-center justify-center rounded-full bg-destructive text-[9px] font-semibold text-white">{high > 9 ? "9+" : high}</span>}
      </button>
      {open && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/20" onClick={(e) => { if (e.target === e.currentTarget) setOpen(false); }}>
          <aside role="dialog" aria-modal="true" aria-labelledby="wazer-title" className="flex h-full w-full max-w-md flex-col border-l bg-card shadow-2xl"
                 onKeyDown={(e) => e.key === "Escape" && setOpen(false)}>
            <header className="flex items-center gap-3 border-b px-5 py-4">
              <span className="flex size-9 items-center justify-center rounded-xl bg-primary/10 text-primary"><Radar className="size-5" /></span>
              <div className="min-w-0 flex-1">
                <h2 id="wazer-title" className="font-semibold">Wazer</h2>
                <p className="text-xs text-muted-foreground">{t("Audit des anomalies sur les documents et le travail que vous voyez")}</p>
              </div>
              <button type="button" onClick={() => setOpen(false)} aria-label={t("Fermer")} className="rounded-md p-1 text-muted-foreground hover:bg-muted"><X className="size-4" /></button>
            </header>
            <div className="flex items-center gap-4 border-b px-5 py-4">
              <ScoreRing score={audit?.score ?? summary.data?.score ?? null} />
              <div className="min-w-0 flex-1 text-sm">
                {audit ? (
                  <>
                    <p className="font-medium">{audit.summary}</p>
                    <p className="text-xs text-muted-foreground">{t("{n} document(s) vérifié(s)", { n: audit.documents_checked })} · {formatDateTime(audit.generated_at)}</p>
                  </>
                ) : <p className="text-muted-foreground">{running ? t("Audit en cours…") : t("Lancez un audit pour voir les anomalies.")}</p>}
              </div>
              <Button size="sm" variant="outline" loading={running} onClick={run}>{t("Relancer")}</Button>
            </div>
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-5">
              {audit?.ai_summary && (
                <div className="rounded-xl border border-primary/20 bg-primary/5 p-3 text-sm">
                  <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-primary"><Sparkles className="size-3.5" /> {t("Synthèse de Wazer (IA)")}</div>
                  <p className="leading-relaxed">{audit.ai_summary}</p>
                </div>
              )}
              {audit && !audit.findings.length && (
                <div className="flex flex-col items-center gap-2 py-10 text-center text-sm text-muted-foreground">
                  <ShieldCheck className="size-8 text-success" /> {t("Aucune anomalie détectée. Tout est en ordre.")}
                </div>
              )}
              {audit?.findings.map((f) => {
                const s = SEV[f.severity];
                return (
                  <section key={f.code} className="rounded-xl border p-3">
                    <div className="flex items-start gap-2">
                      <span className={cn("mt-0.5 inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-medium", s.cls)}><s.icon className="size-3" />{t(s.label)}</span>
                      <h3 className="min-w-0 flex-1 text-sm font-semibold">{f.title}</h3>
                    </div>
                    <p className="mt-1.5 text-xs text-muted-foreground">{f.advice}</p>
                    {f.documents.length > 0 && (
                      <ul className="mt-2 space-y-0.5">
                        {f.documents.map((d, i) => (
                          <li key={d.id ?? i} className="truncate text-xs">
                            {d.id ? <Link to={`/documents/${d.id}`} onClick={() => setOpen(false)} className="text-primary hover:underline">{d.title}</Link> : d.title}
                          </li>
                        ))}
                        {f.count > f.documents.length && <li className="text-xs text-muted-foreground">{t("et {n} autre(s)", { n: f.count - f.documents.length })}</li>}
                      </ul>
                    )}
                    <button type="button" className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                            onClick={() => { setOpen(false); navigate(f.link); }}>{t("Traiter")} <ArrowRight className="size-3" /></button>
                  </section>
                );
              })}
            </div>
            <footer className="border-t px-5 py-2.5 text-[11px] text-muted-foreground">
              {t("Wazer ne voit que ce que vous pouvez ouvrir. Les constats viennent des données ; la synthèse IA, quand elle est disponible, ne lit que ces constats.")}
            </footer>
          </aside>
        </div>
      )}
    </>
  );
}

function ScoreRing({ score }: { score: number | null }) {
  const r = 22, c = 2 * Math.PI * r, v = score ?? 0;
  const color = score === null ? "stroke-muted" : v >= 80 ? "stroke-success" : v >= 50 ? "stroke-warning" : "stroke-destructive";
  return (
    <div className="relative size-14 shrink-0" aria-label={score === null ? t("Score inconnu") : t("Score {n} sur 100", { n: v })}>
      <svg viewBox="0 0 52 52" className="absolute inset-0 -rotate-90" aria-hidden="true">
        <circle cx="26" cy="26" r={r} fill="none" strokeWidth="5" className="stroke-muted" />
        <circle cx="26" cy="26" r={r} fill="none" strokeWidth="5" strokeLinecap="round" className={cn("transition-[stroke-dashoffset] duration-700", color)}
                strokeDasharray={c} strokeDashoffset={c * (1 - v / 100)} />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center text-sm font-semibold tabular-nums">{score ?? "–"}</span>
    </div>
  );
}
