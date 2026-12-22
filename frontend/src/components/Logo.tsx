import { useId } from "react";
import { cn } from "@/utils/format";

/** Doctasens AI mark: a document whose content grows into a tree of meaning (roots → trunk → three nodes). */
export function LogoMark({ className }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg viewBox="0 0 64 64" className={cn("size-7 shrink-0", className)} aria-hidden="true">
      <defs>
        <linearGradient id={`dm-bg-${id}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#2563eb" />
          <stop offset="0.55" stopColor="#4f46e5" />
          <stop offset="1" stopColor="#7c3aed" />
        </linearGradient>
        <linearGradient id={`dm-sheen-${id}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity="0.28" />
          <stop offset="0.5" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="17" fill={`url(#dm-bg-${id})`} />
      <rect width="64" height="64" rx="17" fill={`url(#dm-sheen-${id})`} />
      {/* page */}
      <path d="M14 14a4 4 0 0 1 4-4h19L50 23v27a4 4 0 0 1-4 4H18a4 4 0 0 1-4-4z" fill="#fff" />
      <path d="M37 10v9a4 4 0 0 0 4 4h9" fill="#c7d2fe" />
      {/* tree of meaning: roots → trunk → a crown of five nodes */}
      <g stroke="#4f46e5" strokeLinecap="round" fill="none">
        <path d="M32 48V37" strokeWidth="3.2" />
        <path d="M32 37C28 36 23 34 22.5 30M32 37c-2-3-4.5-6-5-13M32 37V20M32 37c2-3 4.5-6 5-13M32 37c4-1 9-3 9.5-7" strokeWidth="2.2" />
        <path d="M32 48c-3 0-6 1-8 3M32 48c3 0 6 1 8 3" strokeWidth="2" strokeOpacity="0.5" />
      </g>
      <circle cx="22.5" cy="29.5" r="3.1" fill="#2563eb" />
      <circle cx="27" cy="23" r="3.1" fill="#3b5bdb" />
      <circle cx="32" cy="19.5" r="3.5" fill="#4f46e5" />
      <circle cx="37" cy="23" r="3.1" fill="#6741d9" />
      <circle cx="41.5" cy="29.5" r="3.1" fill="#7c3aed" />
    </svg>
  );
}

export function Logo({ className, markClassName, tone = "light" }: { className?: string; markClassName?: string; tone?: "light" | "dark" }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark className={markClassName} />
      <span className={cn("inline-flex items-center gap-1.5 text-[15px] font-semibold tracking-tight", tone === "light" ? "text-white" : "text-foreground")}>
        Doctasens
        <span className={cn("rounded-md px-1.5 py-px text-[0.68em] font-bold leading-tight tracking-wide",
                            tone === "light" ? "bg-white/15 text-blue-100 ring-1 ring-inset ring-white/20" : "bg-primary/10 text-primary")}>AI</span>
      </span>
    </span>
  );
}
