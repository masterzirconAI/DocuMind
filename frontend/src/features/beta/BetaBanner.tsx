import { FlaskConical } from "lucide-react";
import { t } from "@/i18n";
import { cn } from "@/utils/format";

export const LAUNCH_DATE = "2027-02-01";

/** Thin bar shown at the top of every screen until the official launch. */
export function BetaBanner({ className }: { className?: string }) {
  if (Date.now() >= new Date(`${LAUNCH_DATE}T00:00:00+01:00`).getTime()) return null;
  return (
    <div role="note" className={cn("flex h-7 shrink-0 items-center justify-center gap-2 bg-gradient-to-r from-violet-600 via-indigo-600 to-sky-600 px-3 text-xs font-medium text-white print:hidden", className)}>
      <FlaskConical className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="truncate">{t("Version bêta")} — {t("lancement officiel le 1er février 2027")}</span>
    </div>
  );
}

/** « BETA » sticker for the logo mark. */
export function BetaTag({ className }: { className?: string }) {
  return (
    <span className={cn("pointer-events-none select-none rounded-[4px] bg-amber-400 px-1 py-px text-[8px] font-extrabold leading-none tracking-wider text-amber-950 shadow-sm ring-1 ring-amber-500/60", className)}>
      BETA
    </span>
  );
}
