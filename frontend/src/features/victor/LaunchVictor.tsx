/** « Lancer Victor » — available on every module: opens the Victor panel with the page or the selected item as context. */
import { Sparkles } from "lucide-react";
import { useLocation } from "react-router-dom";
import { t } from "@/i18n";
import { useFeatures } from "@/hooks/features";
import { useCan, useSessionStore } from "@/stores/session";
import { useVictorStore, type VictorContext } from "@/stores/victor";
import { cn } from "@/utils/format";

export function useCanVictor() {
  const can = useCan();
  const hasModule = useFeatures();
  const tenant = useSessionStore((s) => s.session?.tenant);
  return !!tenant && can("ai_assistant:read") && hasModule("victor");
}

export function LaunchVictor({ context, prompt, compact, className, label }: {
  context?: VictorContext; prompt?: string; compact?: boolean; className?: string; label?: string;
}) {
  const ok = useCanVictor();
  const launch = useVictorStore((s) => s.launch);
  const { pathname } = useLocation();
  if (!ok) return null;
  return (
    <button type="button" data-testid="launch-victor"
            onClick={() => launch({ context: { path: pathname, ...context }, prompt })}
            title={t("Lancer Victor")}
            className={cn("group inline-flex items-center gap-1.5 rounded-xl border border-primary/25 bg-gradient-to-r from-indigo-500/10 via-violet-500/10 to-fuchsia-500/10 font-semibold text-primary transition hover:border-primary/50 hover:from-indigo-500/15 hover:to-fuchsia-500/20 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-primary/15",
                          compact ? "h-8 px-2.5 text-xs" : "h-10 px-3.5 text-sm", className)}>
      <Sparkles className={cn("transition group-hover:rotate-12", compact ? "size-3.5" : "size-4")} />
      {label ?? t("Lancer Victor")}
    </button>
  );
}
