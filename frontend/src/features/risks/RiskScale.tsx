import { cn } from "@/utils/format";

/** 1–5 segmented selector with a label per level. */
export function RiskScale({ value, onChange, labels, disabled, name }: {
  value: number | null; onChange: (v: number) => void; labels: string[]; disabled?: boolean; name: string;
}) {
  return (
    <div role="radiogroup" aria-label={name} className="grid grid-cols-5 gap-1.5">
      {[1, 2, 3, 4, 5].map((v) => {
        const on = value === v;
        return (
          <button key={v} type="button" role="radio" aria-checked={on} disabled={disabled} onClick={() => onChange(v)} title={labels[v - 1]}
                  className={cn("flex flex-col items-center gap-0.5 rounded-lg border px-1 py-2 text-center transition disabled:cursor-not-allowed disabled:opacity-60",
                                on ? "border-primary bg-primary text-primary-foreground shadow-sm" : "border-border bg-card hover:border-primary/40")}>
            <span className="text-sm font-semibold tabular-nums">{v}</span>
            <span className={cn("line-clamp-2 text-[10px] leading-tight", on ? "text-primary-foreground/85" : "text-muted-foreground")}>{labels[v - 1]}</span>
          </button>
        );
      })}
    </div>
  );
}
