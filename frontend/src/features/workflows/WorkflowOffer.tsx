/** Right after an upload and its OCR: « Faut-il traiter ce document par un workflow ? » — if yes, the workflows this
 *  person may start on it (their roles, the document's type, their service) are listed to choose from. */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { CheckCircle2, ChevronRight, GitBranch, Loader2, Play, Sparkles, Zap } from "lucide-react";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { useCan } from "@/stores/session";
import { useFeatures } from "@/hooks/features";
import { cn } from "@/utils/format";
import { Button } from "@/components/ui/primitives";

type Startable = { id: string; name: string; description: string | null; kind: string; stages: string[]; for_type: boolean; automatic: boolean };

export function WorkflowOffer({ documentId, direct = false }: { documentId: string; direct?: boolean }) {
  const can = useCan();
  const hasModule = useFeatures();
  const qc = useQueryClient();
  const allowed = can("workflow:read") && can("document:update") && hasModule("workflows");
  const [step, setStep] = useState<"ask" | "choose" | "started" | "declined">(direct ? "choose" : "ask");
  const [pick, setPick] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [started, setStarted] = useState<string | null>(null);
  const list = useQuery({ queryKey: ["startable-workflows", documentId], enabled: allowed,
                          queryFn: () => api<Startable[]>(`/documents/${documentId}/startable-workflows`) });
  if (!allowed) return null;
  const items = list.data ?? [];
  const chosen = items.find((w) => w.id === (pick ?? items[0]?.id));

  const launch = async () => {
    if (!chosen) return;
    setBusy(true);
    try {
      await api(`/documents/${documentId}/workflows`, { method: "POST", body: { definition_id: chosen.id } });
      setStarted(chosen.name); setStep("started");
      toast.success(`${t("Workflow lancé")} : ${chosen.name}`);
      qc.invalidateQueries({ queryKey: ["document", documentId] });
      qc.invalidateQueries({ queryKey: ["workspace"] });
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };

  if (step === "declined") {
    return (
      <div className="flex items-center justify-between gap-2 rounded-xl border bg-muted/30 px-3 py-2 text-xs text-muted-foreground" data-testid="wf-offer-declined">
        {t("Pas de workflow pour ce document.")}
        <button className="font-medium text-primary hover:underline" onClick={() => setStep("ask")}>{t("Changer d'avis")}</button>
      </div>
    );
  }
  if (step === "started") {
    return (
      <div className="flex items-start gap-2.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-sm" data-testid="wf-offer-started">
        <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" />
        <div><div className="font-semibold">{t("Workflow lancé")} : {started}</div>
          <div className="text-xs text-muted-foreground">{t("Les personnes de la première étape sont prévenues ; suivez l'avancement dans l'onglet Workflow du document.")}</div></div>
      </div>
    );
  }
  return (
    <div className="overflow-hidden rounded-xl border border-primary/30 bg-gradient-to-br from-primary/[0.07] to-violet-500/[0.05]" data-testid="wf-offer">
      <div className="flex items-start gap-3 p-3.5">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-primary/15 text-primary"><GitBranch className="size-4.5" /></span>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold">{t("Traiter ce document via un workflow ?")}</div>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {list.isLoading ? t("Recherche des workflows autorisés pour votre compte…")
              : items.length ? `${items.length} ${t("workflow(s) autorisé(s) pour votre compte sur ce document.")}`
              : t("Aucun workflow ne vous est ouvert pour ce type de document.")}
          </p>
        </div>
      </div>
      {step === "ask" && (
        <div className="flex gap-2 border-t border-primary/15 bg-card/60 px-3.5 py-2.5">
          <Button size="sm" className="flex-1" disabled={list.isLoading || !items.length} onClick={() => setStep("choose")} data-testid="wf-offer-yes">
            {list.isLoading ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />} {t("Oui, choisir un workflow")}
          </Button>
          <Button size="sm" variant="outline" onClick={() => setStep("declined")} data-testid="wf-offer-no">{t("Non, merci")}</Button>
        </div>
      )}
      {step === "choose" && (
        <div className="space-y-2 border-t border-primary/15 bg-card/60 p-3">
          <ul className="max-h-64 space-y-1.5 overflow-y-auto" role="radiogroup" aria-label={t("Workflows autorisés")}>
            {items.map((w) => {
              const active = chosen?.id === w.id;
              return (
                <li key={w.id}>
                  <button role="radio" aria-checked={active} onClick={() => setPick(w.id)} data-testid="wf-offer-item"
                          className={cn("w-full rounded-lg border px-3 py-2 text-left transition", active ? "border-primary bg-primary/[0.06] shadow-[0_0_0_3px_hsl(var(--primary)/0.12)]" : "bg-background hover:border-primary/40")}>
                    <div className="flex items-center gap-2">
                      <span className={cn("size-3.5 shrink-0 rounded-full border-2", active ? "border-primary bg-primary shadow-[inset_0_0_0_2px_hsl(var(--card))]" : "border-muted-foreground/40")} />
                      <span className="min-w-0 flex-1 truncate text-sm font-medium">{w.name}</span>
                      {w.for_type && <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300"><Sparkles className="size-3" /> {t("Recommandé")}</span>}
                      {w.automatic && <Zap className="size-3.5 shrink-0 text-amber-500" aria-label={t("Se lance aussi automatiquement à la publication")} />}
                    </div>
                    {w.description && <p className="mt-1 line-clamp-2 pl-5.5 text-xs text-muted-foreground">{w.description}</p>}
                    {w.stages.length > 0 && (
                      <div className="mt-1.5 flex flex-wrap items-center gap-1 pl-5.5 text-[11px] text-muted-foreground">
                        {w.stages.map((s, i) => <span key={i} className="inline-flex items-center gap-1">{i > 0 && <ChevronRight className="size-3 opacity-50" />}<span className="rounded bg-muted px-1.5 py-0.5">{s}</span></span>)}
                      </div>
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="flex gap-2">
            <Button size="sm" className="flex-1" onClick={launch} loading={busy} disabled={!chosen} data-testid="wf-offer-start"><Play className="size-3.5" /> {t("Lancer le workflow")}</Button>
            <Button size="sm" variant="ghost" onClick={() => setStep("ask")}>{t("Retour")}</Button>
          </div>
        </div>
      )}
    </div>
  );
}
