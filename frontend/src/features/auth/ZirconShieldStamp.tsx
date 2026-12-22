import { useEffect, useId, useRef, useState } from "react";
import { X } from "lucide-react";
import { t } from "@/i18n";
import { cn } from "@/utils/format";

/** ZirconShield mark: a faceted shield (zircon cut) holding a Z. */
export function ZirconShieldMark({ className }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 40 46" className={cn("shrink-0", className)} aria-hidden="true">
      <defs>
        <linearGradient id={`zs-${id}`} x1="0" x2="1" y1="0" y2="1">
          <stop offset="0" stopColor="#22d3ee" />
          <stop offset="1" stopColor="#4f46e5" />
        </linearGradient>
      </defs>
      <path d="M20 1.5 37 7.5v13.2c0 11-7.1 19.4-17 23.8C10.1 40.1 3 31.7 3 20.7V7.5z" fill={`url(#zs-${id})`} />
      <path d="M20 1.5v43M3 7.5l17 9 17-9" stroke="#fff" strokeOpacity="0.22" strokeWidth="1" fill="none" />
      <path d="M12.5 15.5h15l-13.5 15h15" stroke="#fff" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" fill="none" />
    </svg>
  );
}

/** A small "stamp" pinned to the bottom-right corner; pressing it says who secures the browsing. */
export function ZirconShieldStamp({ className }: { className?: string }) {
  const [open, setOpen] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const pid = useId();
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    const onDown = (e: MouseEvent) => panel.current && !panel.current.parentElement?.contains(e.target as Node) && setOpen(false);
    window.addEventListener("keydown", onKey);
    window.addEventListener("mousedown", onDown);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener("mousedown", onDown); };
  }, [open]);

  return (
    <div className={cn("absolute bottom-3 right-3 z-40 sm:bottom-4 sm:right-4", className)}>
      {open && (
        <div ref={panel} id={pid} role="dialog" aria-label={t("Navigation sécurisée par ZirconShield")}
             className="absolute bottom-full right-0 mb-3 w-72 rounded-2xl border border-slate-700/60 bg-slate-950 p-4 text-slate-200 shadow-2xl shadow-indigo-950/40"
             data-testid="zirconshield-panel">
          <button type="button" onClick={() => setOpen(false)} aria-label={t("Fermer")}
                  className="absolute right-2 top-2 rounded-md p-1 text-slate-400 hover:bg-white/10 hover:text-white"><X className="size-4" /></button>
          <div className="flex items-center gap-3">
            <ZirconShieldMark className="h-11 w-10" />
            <div>
              <div className="text-[11px] font-medium text-cyan-300">{t("Navigation sécurisée par")}</div>
              <div className="text-lg font-semibold tracking-tight text-white">ZirconShield</div>
            </div>
          </div>
          <p className="mt-3 text-[13px] leading-relaxed text-slate-300">
            {t("ZirconShield est une IA spécialisée dans la défense contre les cyberattaques et dans le droit de l'information.")}
          </p>
          <span className="absolute -bottom-1.5 right-9 size-3 rotate-45 border-b border-r border-slate-700/60 bg-slate-950" aria-hidden="true" />
        </div>
      )}
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls={pid}
              aria-label={t("Navigation sécurisée par ZirconShield")} title="ZirconShield" data-testid="zirconshield-stamp"
              className="group relative block size-14 -rotate-[8deg] sm:size-[72px] rounded-full transition hover:rotate-0 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-indigo-400/40">
        <svg viewBox="0 0 100 100" className="absolute inset-0 size-full drop-shadow-md" aria-hidden="true">
          <defs><path id={`ring-${pid.replace(/:/g, "")}`} d="M50 50m-36 0a36 36 0 1 1 72 0a36 36 0 1 1-72 0" /></defs>
          <circle cx="50" cy="50" r="48" fill="#fff" />
          <circle cx="50" cy="50" r="46" fill="none" stroke="#4338ca" strokeWidth="2" />
          <circle cx="50" cy="50" r="27" fill="none" stroke="#4338ca" strokeWidth="1" strokeDasharray="2 2.5" />
          <text fontSize="8.2" fontWeight="700" letterSpacing="0.9" fill="#4338ca">
            <textPath href={`#ring-${pid.replace(/:/g, "")}`}>ZIRCONSHIELD • NAVIGATION SÉCURISÉE •</textPath>
          </text>
        </svg>
        <ZirconShieldMark className="absolute left-1/2 top-1/2 h-6 w-5 sm:h-[30px] sm:w-[26px] -translate-x-1/2 -translate-y-1/2" />
      </button>
    </div>
  );
}
