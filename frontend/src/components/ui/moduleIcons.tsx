import {
  Bot, Boxes, BrainCircuit, Cable, Cloud, Database, FileSearch, FileText, FolderKanban, FolderSync, Globe2, HardDrive, KeyRound,
  LifeBuoy, Mail, Puzzle, ScanText, Server, Share2, Signature, Sparkles, Webhook, Workflow, BarChart3, type LucideIcon,
} from "lucide-react";
import { cn } from "@/utils/format";

/** One icon and one tint per module, used wherever modules are listed (Pilot, licences, offers). */
const ICONS: Record<string, [LucideIcon, string]> = {
  ged: [FileText, "text-blue-600 bg-blue-500/10"], ocr: [ScanText, "text-sky-600 bg-sky-500/10"],
  search: [FileSearch, "text-indigo-600 bg-indigo-500/10"], sharing: [Share2, "text-teal-600 bg-teal-500/10"],
  workflows: [Workflow, "text-amber-600 bg-amber-500/10"], signature: [Signature, "text-rose-600 bg-rose-500/10"],
  ai: [BrainCircuit, "text-violet-600 bg-violet-500/10"], lina: [Bot, "text-fuchsia-600 bg-fuchsia-500/10"],
  victor: [Sparkles, "text-purple-600 bg-purple-500/10"], connectors: [Cable, "text-emerald-600 bg-emerald-500/10"],
  "connector.imap": [Mail, "text-emerald-600 bg-emerald-500/10"], "connector.sharepoint": [Cloud, "text-emerald-600 bg-emerald-500/10"],
  "connector.watched_folder": [FolderSync, "text-emerald-600 bg-emerald-500/10"], "connector.s3": [Database, "text-emerald-600 bg-emerald-500/10"],
  "connector.azure_blob": [HardDrive, "text-emerald-600 bg-emerald-500/10"], "connector.google_drive": [Globe2, "text-emerald-600 bg-emerald-500/10"],
  "connector.sftp": [Server, "text-emerald-600 bg-emerald-500/10"], api: [KeyRound, "text-slate-600 bg-slate-500/10"],
  webhooks: [Webhook, "text-slate-600 bg-slate-500/10"], projects: [FolderKanban, "text-orange-600 bg-orange-500/10"],
  reporting: [BarChart3, "text-cyan-600 bg-cyan-500/10"], sso: [KeyRound, "text-blue-700 bg-blue-600/10"],
  support: [LifeBuoy, "text-red-600 bg-red-500/10"], users: [Boxes, "text-blue-600 bg-blue-500/10"],
};

export function ModuleIcon({ code, className, size = "md" }: { code: string; className?: string; size?: "sm" | "md" }) {
  const [Icon, tint] = ICONS[code] ?? [Puzzle, "text-muted-foreground bg-muted"];
  return (
    <span className={cn("inline-flex shrink-0 items-center justify-center rounded-lg", tint, size === "sm" ? "size-5 rounded-md" : "size-8", className)} aria-hidden="true">
      <Icon className={size === "sm" ? "size-3" : "size-4"} />
    </span>
  );
}

export function ModuleChip({ code, label }: { code: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-border/80 bg-card py-0.5 pl-0.5 pr-2.5 text-xs font-medium">
      <ModuleIcon code={code} size="sm" className="rounded-full" />{label}
    </span>
  );
}
