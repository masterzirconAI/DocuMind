export type Methodology = "v_cycle" | "scrum" | "kanban" | "hybrid";
export type TaskStatus = "backlog" | "todo" | "in_progress" | "review" | "blocked" | "done";
export type TaskKind = "epic" | "story" | "task" | "bug" | "deliverable";

export interface ProjectMember { user_id: string; name: string | null; role: "manager" | "member" | "viewer"; weekly_capacity_hours: number; skills: string[] }
export interface ProjectDetail {
  id: string; code: string; name: string; description: string | null; methodology: Methodology; status: string;
  start_date: string | null; end_date: string | null; budget_amount: number | null; spent_amount: number; currency: string;
  hourly_rate: number | null; sprint_length_days: number; folder_id: string | null; owner_id: string; owner_name: string | null;
  my_role: "manager" | "member" | "viewer" | null; members: ProjectMember[];
}
export interface PortfolioItem {
  id: string; code: string; name: string; status: string; methodology: Methodology; health: "green" | "amber" | "red";
  progress_percent: number; issues: string[]; end_date: string | null; forecast_end: string | null;
  budget: { amount: number | null; spent: number; currency: string; percent: number | null };
}
export interface Task {
  id: string; key: string; number: number; kind: TaskKind; title: string; description: string | null; acceptance_criteria: string | null;
  status: TaskStatus; priority: number; assignee_id: string | null; assignee_name: string | null; parent_id: string | null;
  sprint_id: string | null; milestone_id: string | null; story_points: number | null; estimate_hours: number | null; spent_hours: number;
  start_date: string | null; due_date: string | null; completed_at: string | null; position: number; tags: string[]; overdue: boolean;
  depends_on?: string[]; project_id?: string;
}
export interface Sprint {
  id: string; name: string; goal: string | null; start_date: string; end_date: string; status: "planned" | "active" | "closed";
  committed_points: number | null; points: number; done_points: number; items: number; review_notes: string | null;
  retrospective: { went_well?: string[]; to_improve?: string[]; actions?: string[] };
}
export interface Milestone { id: string; name: string; description: string | null; due_date: string; reached_at: string | null; late: boolean }
export interface Risk { id: string; title: string; description: string | null; probability: number; impact: number; score: number; status: string;
  mitigation: string | null; owner_id: string | null; owner_name: string | null; due_date: string | null }
export interface Analysis {
  health: "green" | "amber" | "red"; issues: string[]; progress_percent: number;
  counts: { open: number; done: number; overdue: number; blocked: number };
  overdue: { task: string; title: string; due_date: string; days_late: number }[];
  late_milestones: { name: string; due_date: string }[]; next_milestones: { name: string; due_date: string }[];
  top_risks: { title: string; score: number; status: string; mitigation: string | null }[];
  waiting_on_dependencies: { task: string; title: string; waits_for: string[] }[];
  velocity: { sprint: string; committed: number; completed: number }[]; average_velocity: number | null; remaining_points: number;
  forecast_end: string | null; budget: { amount: number | null; spent: number; currency: string; percent: number | null; logged_hours: number };
  overloaded_people: { name: string; weeks: string[] }[];
}
export interface CapacityRow { user_id: string; name: string; conflicts: string[];
  weeks: { week: string; allocation_percent: number; planned_hours: number; capacity_hours: number; overloaded: boolean; projects: string[] }[] }

export const METHODOLOGY: Record<Methodology, string> = { v_cycle: "Cycle en V", scrum: "Scrum", kanban: "Kanban", hybrid: "Hybride" };
export const PROJECT_STATUS: Record<string, string> = { planned: "Planifié", active: "En cours", on_hold: "En pause", completed: "Terminé", cancelled: "Annulé" };
export const TASK_STATUS: Record<TaskStatus, string> = { backlog: "Backlog", todo: "À faire", in_progress: "En cours", review: "En revue", blocked: "Bloqué", done: "Terminé" };
export const TASK_KIND: Record<TaskKind, string> = { epic: "Epic", story: "User story", task: "Tâche", bug: "Anomalie", deliverable: "Livrable" };
export const PRIORITY: Record<number, string> = { 1: "Critique", 2: "Haute", 3: "Normale", 4: "Basse" };
export const HEALTH: Record<string, { label: string; dot: string }> = {
  green: { label: "Sain", dot: "bg-success" }, amber: { label: "À surveiller", dot: "bg-warning" }, red: { label: "En difficulté", dot: "bg-destructive" },
};
