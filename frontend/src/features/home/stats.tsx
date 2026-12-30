import { Link } from "react-router-dom";
import { FileImage, FileSpreadsheet, FileText } from "lucide-react";
import { cn } from "@/utils/format";

export const lang = () => (document.documentElement.lang || "fr").startsWith("en") ? "en-GB" : "fr-FR";

/** A file icon whose colour tells the format at a glance. */
export function FileBadge({ ext }: { ext?: string }) {
  const e = (ext ?? "").toLowerCase();
  const [Icon, tone] = ["xlsx", "xls", "csv", "ods"].includes(e) ? [FileSpreadsheet, "bg-emerald-500/10 text-emerald-600"]
    : ["png", "jpg", "jpeg", "tif", "tiff", "gif", "webp"].includes(e) ? [FileImage, "bg-violet-500/10 text-violet-600"]
    : ["doc", "docx", "odt", "rtf"].includes(e) ? [FileText, "bg-sky-500/10 text-sky-600"]
    : [FileText, "bg-rose-500/10 text-rose-600"];
  return <span className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg", tone)}><Icon className="size-[18px]" /></span>;
}

export function Meter({ value }: { value: number }) {
  return (
    <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted" role="presentation">
      <div className={cn("h-full rounded-full", value > 90 ? "bg-destructive" : value > 75 ? "bg-warning" : "bg-primary")} style={{ width: `${Math.max(2, value)}%` }} />
    </div>
  );
}

export function Stat({ icon: Icon, tone, label, value, sub, to, meter }: {
  icon: typeof FileText; tone: string; label: string; value: string | number; sub?: string; to?: string; meter?: number | null;
}) {
  const body = (
    <div className="group flex h-full items-start gap-3.5 p-5 transition-colors hover:bg-muted/40">
      <span className={cn("flex size-10 shrink-0 items-center justify-center rounded-xl", tone)}><Icon className="size-5" /></span>
      <div className="min-w-0 flex-1">
        <div className="text-[13px] text-muted-foreground">{label}</div>
        <div className="tabular text-2xl font-semibold tracking-tight">{value}</div>
        {meter != null && <Meter value={meter} />}
        {sub && <div className="mt-1 text-xs text-muted-foreground">{sub}</div>}
      </div>
    </div>
  );
  return to ? <Link to={to} className="block h-full">{body}</Link> : body;
}
