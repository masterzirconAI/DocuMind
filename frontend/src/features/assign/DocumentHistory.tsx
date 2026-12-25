/** Business history (what happened, by whom) and technical history (processing steps, AI calls, raw audit). */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, BriefcaseBusiness, ChevronDown } from "lucide-react";
import { api } from "@/api/client";
import { t } from "@/i18n";
import { useCan } from "@/stores/session";
import { cn, formatDateTime } from "@/utils/format";

interface Entry { at: string; kind: string; action: string; label: string; who?: string; detail?: unknown; status?: string; attempts?: number; duration_ms?: number | null; error?: string | null }

export function EntityHistory({ path, queryKey }: { path: string; queryKey: string }) {
  const can = useCan();
  const technicalAllowed = can("audit:read") || can("processing:read") || can("tenant_settings:administer");
  const [kind, setKind] = useState<"business" | "technical">("business");
  const q = useQuery({ queryKey: ["doc-history", queryKey, kind], queryFn: () => api<Entry[]>(`${path}?kind=${kind}`) });
  const [open, setOpen] = useState<number | null>(null);
  return (
    <div data-testid="entity-history">
      <div className="mb-3 inline-flex rounded-lg border bg-muted/50 p-0.5 text-xs">
        <button type="button" onClick={() => setKind("business")} className={cn("inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium", kind === "business" ? "bg-card shadow-sm" : "text-muted-foreground")}>
          <BriefcaseBusiness className="size-3.5" /> {t("Métier")}</button>
        {technicalAllowed && (
          <button type="button" onClick={() => setKind("technical")} data-testid="history-technical" className={cn("inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium", kind === "technical" ? "bg-card shadow-sm" : "text-muted-foreground")}>
            <Activity className="size-3.5" /> {t("Technique")}</button>
        )}
      </div>
      {q.isLoading ? <p className="text-xs text-muted-foreground">{t("Chargement…")}</p> : !q.data?.length ? <p className="text-xs text-muted-foreground">{t("Aucun événement.")}</p> : (
        <ol className="relative space-y-3 border-l border-border pl-4">
          {q.data.map((e, i) => (
            <li key={i} className="relative">
              <span className={cn("absolute -left-[21px] top-1.5 size-2.5 rounded-full ring-4 ring-card",
                e.status === "failed" || e.error ? "bg-red-500" : e.kind === "ai" ? "bg-violet-500" : e.kind === "job" || e.kind === "processing" ? "bg-sky-500" : e.kind === "assignment" ? "bg-amber-500" : "bg-primary")} />
              <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
                <span className="font-medium">{e.label}</span>
                {e.who && <span className="text-xs text-muted-foreground">· {e.who}</span>}
                {e.status && <span className={cn("text-[11px]", e.status === "failed" || e.status === "error" ? "text-red-600" : "text-muted-foreground")}>· {e.status}</span>}
                {e.duration_ms != null && <span className="text-[11px] text-muted-foreground">· {e.duration_ms} ms</span>}
              </div>
              <div className="text-[11px] text-muted-foreground">{formatDateTime(e.at)}</div>
              {typeof e.detail === "string" && e.detail && <div className="text-xs text-muted-foreground">{e.detail}</div>}
              {e.error && <div className="text-xs text-red-600">{e.error}</div>}
              {e.detail != null && typeof e.detail === "object" ? (
                <>
                  <button type="button" onClick={() => setOpen(open === i ? null : i)} className="mt-0.5 inline-flex items-center gap-0.5 text-[11px] text-primary">
                    <ChevronDown className={cn("size-3 transition", open === i && "rotate-180")} /> {t("Détails")}</button>
                  {open === i && <pre className="mt-1 max-h-48 overflow-auto rounded-md bg-muted p-2 text-[11px]">{JSON.stringify(e.detail, null, 2)}</pre>}
                </>
              ) : null}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
