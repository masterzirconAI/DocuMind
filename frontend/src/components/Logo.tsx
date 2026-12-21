import { cn } from "@/utils/format";

/** Doctasens AI mark: a document with an AI spark, on a blue → indigo tile. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={cn("size-7 shrink-0", className)} aria-hidden="true">
      <defs>
        <linearGradient id="dm-mark-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#3b82f6" />
          <stop offset="1" stopColor="#4f46e5" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="url(#dm-mark-bg)" />
      <rect x="21" y="13" width="26" height="33" rx="5" fill="#fff" opacity="0.35" />
      <path d="M17 18a5 5 0 0 1 5-5h13l9 9v24a5 5 0 0 1-5 5H22a5 5 0 0 1-5-5z" fill="#fff" />
      <path d="M35 13v6a3 3 0 0 0 3 3h6" fill="#c7d2fe" />
      <path d="M30.5 27.5c.9 3.3 2.2 4.6 5.5 5.5-3.3.9-4.6 2.2-5.5 5.5-.9-3.3-2.2-4.6-5.5-5.5 3.3-.9 4.6-2.2 5.5-5.5z" fill="#4f46e5" />
      <circle cx="38.5" cy="40.5" r="2" fill="#3b82f6" />
    </svg>
  );
}

export function Logo({ className, markClassName, tone = "light" }: { className?: string; markClassName?: string; tone?: "light" | "dark" }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark className={markClassName} />
      <span className={cn("text-[15px] font-semibold tracking-tight", tone === "light" ? "text-white" : "text-foreground")}>
        Doctasens<span className="ml-1 bg-gradient-to-r from-blue-400 to-indigo-400 bg-clip-text text-transparent">AI</span>
      </span>
    </span>
  );
}
