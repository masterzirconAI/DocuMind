import { t } from "@/i18n";

/** Time left before a demo ends, as a short human label ("2 j 5 h", "3 h 20 min", "12 min"). */
export function trialLeft(endsAt: string, now = Date.now()): { ms: number; label: string; urgency: "calm" | "soon" | "urgent" | "over" } {
  const ms = new Date(endsAt).getTime() - now;
  if (ms <= 0) return { ms: 0, label: t("terminée"), urgency: "over" };
  const min = Math.floor(ms / 60000);
  const d = Math.floor(min / 1440), h = Math.floor((min % 1440) / 60), m = min % 60;
  const label = d > 0 ? `${d} ${t("j")} ${h} h` : h > 0 ? `${h} h ${String(m).padStart(2, "0")} min` : `${Math.max(m, 1)} min`;
  return { ms, label, urgency: ms < 6 * 3600e3 ? "urgent" : ms < 24 * 3600e3 ? "soon" : "calm" };
}
