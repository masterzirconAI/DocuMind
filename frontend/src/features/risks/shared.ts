export type Level = "low" | "moderate" | "high" | "critical";
export type RiskStatus = "open" | "treating" | "accepted" | "closed";

export interface Risk {
  id: string; reference: string; title: string; description: string | null;
  template: string | null; template_name: string | null; category: string; category_name: string;
  scenario_code: string | null; source: "manual" | "auto";
  probability: number; impact: number; score: number; level: Level;
  residual_probability: number | null; residual_impact: number | null; residual_score: number | null;
  exposure: number | null; count: number | null; status: RiskStatus; treatment: string | null;
  owner_id: string | null; owner_name: string | null; due_date: string | null;
  last_detected_at: string | null; closed_at: string | null; created_at: string; updated_at: string;
}

export interface RiskDetail extends Risk {
  scenario: { template: string; template_name: string; why: string; action: string; rule: string } | null;
  evidence: { count: number | null; total: number | null; amount_total?: number | null; detected_on: string | null; items: { document_id: string | null; title: string; detail: string }[] };
  impact_labels: string[];
  history: { action: string; from_score: number | null; to_score: number | null; note: string | null; user_name: string | null; created_at: string }[];
}

export interface Summary {
  heatmap: number[][]; by_level: Record<Level, number>;
  by_category: { category: string; name: string; count: number; score: number; exposure: number }[];
  open: number; treated: number; overdue_treatments: number; exposure: number; unowned: number;
  trend: { day: string; open: number; critical: number; high: number; score: number; exposure: number }[];
  last_evaluated_at: string | null; templates: { code: string; name: string }[];
  thresholds: { moderate: number; high: number; critical: number };
}

export interface RiskConfig {
  enabled: boolean; templates: string[]; thresholds: { moderate: number; high: number; critical: number };
  scenarios: Record<string, { enabled?: boolean; impact?: number; params?: Record<string, number> }>;
  can_administer: boolean; can_manage: boolean; can_read: boolean;
}

export interface Catalog {
  templates: { code: string; name: string; description: string; categories: Record<string, string>; impact_labels: string[];
               scenarios: { code: string; rule: string; category: string; impact: number; title: string; why: string; action: string; params: Record<string, unknown> }[] }[];
  impact_scale: string[]; probability_scale: string[];
}

export const LEVEL: Record<Level, { label: string; badge: "red" | "amber" | "green" | "neutral"; cell: string; dot: string; text: string }> = {
  critical: { label: "Critique", badge: "red", cell: "bg-rose-500 text-white", dot: "bg-rose-500", text: "text-rose-600 dark:text-rose-300" },
  high: { label: "Élevé", badge: "amber", cell: "bg-orange-500 text-white", dot: "bg-orange-500", text: "text-orange-600 dark:text-orange-300" },
  moderate: { label: "Modéré", badge: "amber", cell: "bg-amber-300 text-amber-950", dot: "bg-amber-400", text: "text-amber-600 dark:text-amber-300" },
  low: { label: "Faible", badge: "green", cell: "bg-emerald-400/80 text-emerald-950", dot: "bg-emerald-500", text: "text-emerald-600 dark:text-emerald-300" },
};

export const STATUS: Record<RiskStatus, { label: string; tone: "blue" | "amber" | "green" | "neutral" }> = {
  open: { label: "Ouvert", tone: "amber" }, treating: { label: "En traitement", tone: "blue" },
  accepted: { label: "Accepté", tone: "neutral" }, closed: { label: "Clos", tone: "green" },
};

export function levelOf(score: number, t: { moderate: number; high: number; critical: number }): Level {
  return score >= t.critical ? "critical" : score >= t.high ? "high" : score >= t.moderate ? "moderate" : "low";
}

export const euro = (n: number | null | undefined) =>
  n == null ? "—" : new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: n >= 1000 ? 0 : 2 }).format(n);

export const PROBABILITY = ["Rare", "Peu probable", "Possible", "Probable", "Quasi certain"];
