import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Hourglass } from "lucide-react";
import { t } from "@/i18n";
import { cn } from "@/utils/format";
import { trialLeft } from "@/features/demo/trial";

const TONES = {
  calm: "bg-indigo-600 text-white",
  soon: "bg-amber-400 text-amber-950",
  urgent: "bg-red-600 text-white",
  over: "bg-red-700 text-white",
} as const;

/** Reminder shown on every screen of a self-service demo: how long is left, and where to go to keep the data. */
export function TrialBanner({ endsAt, totalDays = 3 }: { endsAt: string; totalDays?: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(id);
  }, []);
  const left = trialLeft(endsAt, now);
  useEffect(() => {
    // The server refuses every call once the demo is over; send the person to the explanation instead of errors.
    if (left.urgency === "over") window.location.assign("/login?demo=expired");
  }, [left.urgency]);
  const spent = Math.min(1, Math.max(0, 1 - left.ms / (totalDays * 86400e3)));
  const end = new Date(endsAt).toLocaleString((document.documentElement.lang || "fr").startsWith("en") ? "en-GB" : "fr-FR", { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

  return (
    <div className={cn("relative flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-1.5 text-[13px]", TONES[left.urgency])}
         role="status" data-testid="trial-banner">
      <Hourglass className="size-4 shrink-0" />
      <span className="font-semibold">{t("Démo gratuite")} : {t("il reste")} {left.label}</span>
      <span className="hidden opacity-80 sm:inline">· {t("se termine le")} {end}</span>
      <Link to="/licences" className="ml-auto rounded-md bg-black/10 px-2.5 py-0.5 font-medium hover:bg-black/20">
        {t("Garder mon espace")}
      </Link>
      <span className="absolute inset-x-0 bottom-0 h-0.5 bg-black/10" aria-hidden="true">
        <span className="block h-full bg-white/70" style={{ width: `${spent * 100}%` }} />
      </span>
    </div>
  );
}
