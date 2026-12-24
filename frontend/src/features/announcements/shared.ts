import { AlertTriangle, Info, MessageCircleQuestion, OctagonAlert, type LucideIcon } from "lucide-react";

export type AnnouncementKind = "info" | "incident" | "question";
export type Severity = "info" | "warning" | "critical";

export interface Announcement {
  id: string;
  kind: AnnouncementKind;
  severity: Severity;
  title: string;
  subject: string | null;
  body: string;
  response_required: boolean;
  audience: { all?: boolean; users?: string[]; groups?: string[]; services?: string[] };
  status: "active" | "closed" | "expired";
  expires_at: string | null;
  closed_at: string | null;
  created_at: string;
  author_name: string | null;
  author_id: string | null;
  recipient_count: number;
  seen_count: number;
  acknowledged_count: number;
  answered_count: number;
  // received list only
  acknowledged_at?: string | null;
  my_response?: string | null;
}

export interface Recipient {
  user_id: string; full_name: string; email: string;
  seen_at: string | null; acknowledged_at: string | null; response: string | null; responded_at: string | null;
}

export interface Directory {
  can_address_all: boolean;
  member_count: number;
  users: { id: string; full_name: string; email: string; department: string | null; job_title: string | null }[];
  groups: { id: string; name: string; member_count: number }[];
  services: { id: string; name: string; member_count: number }[];
}

/** Visual identity of an announcement: icon, accent colours, label. */
export function look(a: Pick<Announcement, "kind" | "severity">): { icon: LucideIcon; label: string; band: string; tile: string; tone: "blue" | "amber" | "red" | "neutral" } {
  if (a.kind === "question") return { icon: MessageCircleQuestion, label: "Demande d'information", band: "from-violet-500 to-indigo-500", tile: "bg-violet-500/12 text-violet-600 dark:text-violet-300", tone: "blue" };
  if (a.kind === "incident") {
    if (a.severity === "critical") return { icon: OctagonAlert, label: "Incident critique", band: "from-rose-500 to-red-600", tile: "bg-rose-500/12 text-rose-600 dark:text-rose-300", tone: "red" };
    return { icon: AlertTriangle, label: a.severity === "warning" ? "Incident" : "Incident mineur", band: "from-amber-400 to-orange-500", tile: "bg-amber-500/15 text-amber-600 dark:text-amber-300", tone: "amber" };
  }
  return { icon: Info, label: "Information", band: "from-blue-500 to-cyan-500", tile: "bg-blue-500/12 text-blue-600 dark:text-blue-300", tone: "blue" };
}

export function timeAgo(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "à l'instant";
  if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
  const d = Math.floor(s / 86400);
  return d === 1 ? "hier" : `il y a ${d} jours`;
}
