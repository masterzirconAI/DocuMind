import { cn } from "@/utils/format";

/** Filewit AI mark: the folder with the AI brain and its orbit (transparent PNG, sharp up to 128 px). */
export function LogoMark({ className }: { className?: string }) {
  return (
    <img src="/brand/filewit-mark-128.png" srcSet="/brand/filewit-mark-128.png 1x, /brand/filewit-mark-512.png 4x" alt=""
         aria-hidden="true" draggable={false} className={cn("size-7 shrink-0 object-contain", className)} />
  );
}

export function Logo({ className, markClassName, tone = "light" }: { className?: string; markClassName?: string; tone?: "light" | "dark" }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <LogoMark className={markClassName} />
      <span className={cn("inline-flex items-center gap-1.5 text-[15px] font-semibold tracking-tight", tone === "light" ? "text-white" : "text-foreground")}>
        Filewit
        <span className={cn("rounded-md px-1.5 py-px text-[0.68em] font-bold leading-tight tracking-wide",
                            tone === "light" ? "bg-white/15 text-blue-100 ring-1 ring-inset ring-white/20" : "bg-primary/10 text-primary")}>AI</span>
      </span>
    </span>
  );
}
