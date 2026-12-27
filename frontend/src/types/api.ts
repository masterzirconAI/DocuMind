export type UUID = string;

export type StepStatus = "pending" | "running" | "completed" | "failed" | "skipped" | "not_configured";
export type DocumentStatus =
  | "uploaded"
  | "processing"
  | "pending_validation"
  | "published"
  | "rejected"
  | "archived"
  | "failed";
export type DataType =
  | "text"
  | "long_text"
  | "integer"
  | "decimal"
  | "currency"
  | "date"
  | "datetime"
  | "boolean"
  | "dropdown"
  | "multi_select"
  | "reference"
  | "calculated";

export interface TenantBrief {
  id: UUID;
  slug: string;
  name: string;
  status: string;
  /** Set for a self-service demo: the organisation is locked after this instant. */
  trial_ends_at?: string | null;
}

export interface User {
  id: UUID;
  email: string;
  full_name: string;
  platform_role: "super_admin" | "support_admin" | "auditor" | null;
  is_active: boolean;
  locale: string;
  last_login_at: string | null;
  must_change_password?: boolean;
}

export interface Session {
  access_token: string;
  expires_in: number;
  user: User;
  tenant: TenantBrief | null;
  tenants: TenantBrief[];
  permissions: string[];
  platform_capabilities: string[];
  /** Set while a Pilot views a tenant through its administrator's eyes (read-only). */
  supervision?: { tenant_id: UUID; tenant_name: string; expires_at: string; read_only: true; session_id: UUID };
}

/** A sign-in accepted by the server but waiting for the person's phone: no session yet. */
export interface ApprovalState {
  status: "pending" | "approved" | "denied" | "expired" | "used";
  number: number;
  expires_in: number;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Folder {
  id: UUID;
  parent_id: UUID | null;
  name: string;
  description: string | null;
  created_at: string;
  document_count: number;
}

export interface MetadataField {
  id?: UUID;
  technical_name: string;
  display_name: string;
  description?: string | null;
  data_type: DataType;
  required: boolean;
  default_value?: unknown;
  validation_rules: Record<string, unknown>;
  allowed_values?: string[] | null;
  searchable: boolean;
  visible: boolean;
  ai_extraction_enabled: boolean;
  extraction_prompt?: string | null;
  sensitive: boolean;
  requires_human_validation: boolean;
  position?: number;
}

export interface DocumentType {
  id: UUID;
  code: string;
  name: string;
  description: string | null;
  color: string | null;
  icon: string | null;
  schema_version: number;
  requires_validation: boolean;
  classification_hints: string | null;
  is_active: boolean;
  fields: MetadataField[];
  document_count: number;
  ocr_enabled?: boolean;
  title_template?: string | null;
  binder_rule?: { key_field?: string; name_template?: string } | null;
  retention_rule?: { years: number; months?: number; from: string; action: "review" | "archive" | "destroy" } | null;
}

export interface DocumentSummary {
  id: UUID;
  service_id?: UUID | null;
  on_hold?: boolean;
  status_reason?: string | null;
  status_reason_kind?: "rejected" | "on_hold" | null;
  status_reason_by_name?: string | null;
  follow_up_at?: string | null;
  follow_up_count?: number;
  retention_until?: string | null;
  retention_status?: string | null;
  legal_hold?: boolean;
  legal_hold_reason?: string | null;
  legal_hold_at?: string | null;
  title: string;
  file_name: string;
  original_file_name: string;
  mime_type: string;
  extension: string;
  file_size: number;
  sha256: string;
  page_count: number | null;
  folder_id: UUID | null;
  parent_document_id: UUID | null;
  document_type: { id: UUID; code: string; name: string; color: string | null; icon: string | null } | null;
  current_version: number;
  owner_id: UUID | null;
  status: DocumentStatus;
  language: string | null;
  scan_status: StepStatus;
  ocr_status: StepStatus;
  ai_status: StepStatus;
  classification_status: StepStatus;
  validation_status: StepStatus;
  classification_confidence: number | null;
  duplicate_of_id: UUID | null;
  checked_out_by: UUID | null;
  checked_out_at: string | null;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  tags: string[];
}

export interface MetadataValue {
  definition_id: UUID;
  technical_name: string;
  display_name: string;
  data_type: DataType;
  value: unknown;
  source: string;
  confidence: number | null;
  source_page: number | null;
  source_text: string | null;
  validation_status: StepStatus;
  validated_at: string | null;
  sensitive: boolean;
  required: boolean;
  display_value?: string | null;
  reference_type?: string | null;
}

export interface DocumentDetail extends DocumentSummary {
  metadata: MetadataValue[];
  owner_name: string | null;
  checked_out_by_name: string | null;
}

export interface Version {
  id: UUID;
  version_number: number;
  author_id: UUID | null;
  comment: string | null;
  change_reason: string | null;
  file_name: string;
  mime_type: string;
  file_size: number;
  sha256: string;
  status?: string;
  created_at: string;
  author_name?: string | null;
  is_current?: boolean;
}

export interface OcrPage {
  page_number: number;
  text: string;
  method: string;
  confidence: number | null;
}

export interface Job {
  id: UUID;
  document_id: UUID;
  version_number: number;
  step: string;
  status: StepStatus;
  attempts: number;
  duration_ms: number | null;
  error: string | null;
  result: Record<string, unknown> | null;
  started_at?: string | null;
  finished_at?: string | null;
  updated_at?: string;
  document_title?: string;
}

export interface Role {
  id: UUID;
  code: string;
  name: string;
  description: string | null;
  is_system: boolean;
  permissions: string[];
  document_type_scope?: string[] | null;
}

export interface Member {
  user: User;
  status: "invited" | "active" | "disabled";
  department: string | null;
  job_title: string | null;
  roles: { id: UUID; code: string; name: string }[];
  joined_at: string;
  locked_until?: string | null;
  active_sessions?: number;
  licences?: string[];
  mobile_devices?: number;
}

export interface AuditEntry {
  id: number;
  created_at: string;
  action: string;
  actor_email: string | null;
  actor_user_id: UUID | null;
  resource_type: string | null;
  resource_id: string | null;
  outcome: string;
  ip_address: string | null;
  details: Record<string, unknown> | null;
}

export interface Plan {
  id: UUID;
  code: string;
  name: string;
  max_users: number;
  max_storage_bytes: number;
  monthly_ai_credits: number;
  modules: string[];
}

export interface TenantDetail {
  id: UUID;
  slug: string;
  name: string;
  status: "provisioning" | "active" | "suspended" | "archived";
  storage_provider: string;
  created_at: string;
  suspended_at: string | null;
  trial_ends_at?: string | null;
  plan: Plan | null;
  usage?: Record<string, number>;
  quotas?: Record<string, number>;
  modules?: string[];
}

export interface DashboardStats {
  documents_total: number;
  by_status: Record<DocumentStatus, number>;
  by_type: { name: string; color: string; count: number }[];
  uploads_last_30_days: { date: string; uploads: number }[];
  storage_bytes: number;
  storage_quota_bytes: number | null;
  users: number;
  users_quota: number | null;
  ocr_avg_ms: number | null;
  failed_jobs: number;
  pending_validation: number;
}

export interface DocumentFilters {
  q?: string | null;
  folder_id?: UUID | null;
  recursive?: boolean;
  document_type_id?: UUID | null;
  status?: DocumentStatus | null;
  tag?: string | null;
  mine?: boolean;
  object_id?: UUID | null;
  created_from?: string | null;
  created_to?: string | null;
  meta?: Record<string, string>;
  attention?: boolean;
  on_hold?: boolean;
  checked_out?: "any" | "overdue" | "mine" | null;
  binder?: string | null;
  sort?: string;
  order?: "asc" | "desc";
}

export interface DocumentView {
  id: UUID;
  name: string;
  description: string | null;
  icon: string | null;
  scope: "tenant" | "personal";
  filters: DocumentFilters;
  is_default: boolean;
  position: number;
  is_mine: boolean;
  can_edit: boolean;
  audience?: { kind: "user" | "role" | "group"; id: string }[] | null;
  shared_with_me?: boolean;
}

export interface ViewsResponse {
  views: DocumentView[];
  default_view_id: UUID | null;
  default_source: "user" | "tenant" | "none";
}

export interface ObjectType {
  id: UUID;
  code: string;
  name: string;
  description: string | null;
  color: string | null;
  icon: string | null;
  schema_version: number;
  is_active: boolean;
  fields: MetadataField[];
  object_count: number;
}

export interface BusinessObject {
  id: UUID;
  object_type: { id: UUID; code: string; name: string; color: string | null; icon: string | null };
  code: string;
  name: string;
  description: string | null;
  status: "active" | "archived";
  attributes: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  document_count: number;
}

export interface ObjectLink {
  id: UUID;
  role: string;
  object: BusinessObject;
}

export type ProviderKind = "openai" | "azure_openai" | "anthropic" | "gemini" | "openai_compatible";

export interface AIProviderT {
  id: UUID;
  name: string;
  kind: ProviderKind;
  base_url: string | null;
  api_version: string | null;
  api_key_set: boolean;
  api_key_hint: string | null;
  default_model: string;
  embedding_model: string | null;
  temperature: number | null;
  max_tokens: number;
  timeout_seconds: number;
  is_active: boolean;
  is_default: boolean;
  fallback_provider_id: UUID | null;
  last_test_at: string | null;
  last_test_ok: boolean | null;
  last_test_message: string | null;
}

export interface PromptVersion {
  id: UUID;
  version: number;
  status: "draft" | "published" | "archived";
  system_prompt: string;
  user_template: string;
  variables: string[];
  output_format: string;
  model: string | null;
  notes: string | null;
  created_at: string;
  published_at: string | null;
}

export interface Prompt {
  id: UUID;
  code: string;
  name: string;
  description: string | null;
  category: string;
  scope: "platform" | "tenant";
  published_version: number | null;
  effective: boolean;
  versions: PromptVersion[];
}

export interface PromptTestResult {
  id: UUID;
  ok: boolean;
  parsed: Record<string, unknown> | null;
  output_text: string | null;
  error: string | null;
  model: string | null;
  provider: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  latency_ms: number | null;
  estimated_cost: string | number | null;
  credits: number | null;
  created_at: string;
}

export interface UsageGroup { key: string; calls: number; credits: number; tokens: number; cost: number | null }

export interface AIUsage {
  period_days: number;
  credits_used_month: number;
  credits_limit_month: number | null;
  totals: { calls: number; credits: number; input_tokens: number; output_tokens: number; cost: number | null; errors: number; avg_latency_ms: number | null };
  by_feature: UsageGroup[];
  by_model: UsageGroup[];
  per_day: { date: string; credits: number }[];
}

// ------------------------------------------------------------ document splitting
export interface SplitSegment {
  start_page: number;
  end_page: number;
  title: string | null;
  document_type_code?: string | null;
  document_type_id?: UUID | null;
  confidence?: number | null;
  reasons?: string[];
}

export interface SplitProposal {
  id: UUID;
  status: "proposed" | "applied" | "dismissed" | "superseded";
  method: "heuristic" | "ai" | "manual";
  version_number: number;
  page_count: number;
  segments: SplitSegment[];
  separator_pages: number[];
  confidence: number | null;
  details: { ai?: { status?: string; error?: string; model?: string; credits?: number } } & Record<string, unknown>;
  decided_at: string | null;
  child_document_ids: UUID[];
  created_at: string;
}

export interface SplitState {
  document_id: UUID;
  splittable: boolean;
  page_count: number | null;
  status: DocumentStatus;
  parent_document_id: UUID | null;
  proposal: SplitProposal | null;
  pages: { page_number: number; excerpt: string; chars: number }[];
}

// ------------------------------------------------------------ phase 4: search & Lina
export interface SearchHit {
  document: DocumentSummary;
  score: number;
  match: "keyword" | "semantic" | "both";
  passage: string | null;
  page_from: number | null;
  page_to: number | null;
  similarity: number | null;
}
export interface SearchResponse { query: string; semantic: string; semantic_detail: string | null; hits: SearchHit[] }

export interface LinaCitation { ref: string; document_id: UUID; title: string; page_from: number | null; page_to: number | null; excerpt: string; match: string }
export interface LinaMessage {
  id: UUID; role: "user" | "assistant"; content: string; citations: LinaCitation[];
  meta: { semantic?: string; sources_found?: number; insufficient?: boolean; model?: string; credits?: number; pending?: boolean; streaming?: boolean; streamed?: boolean };
  created_at: string;
}
export interface LinaConversation { id: UUID; title: string; scope: { document_ids?: UUID[]; folder_id?: UUID }; created_at: string; updated_at: string; messages?: LinaMessage[] }
export interface LinaStatus {
  chat_configured: boolean; semantic_configured: boolean; chunks: number; embedded_chunks: number; indexed_documents: number;
  embedding_provider: string | null; embedding_model: string | null;
}

// ------------------------------------------------------------ phase 5: workflows
export type AssigneeRef = { kind: "user" | "role" | "group"; id: UUID };
export interface WorkflowStep {
  name: string; assignee: AssigneeRef; mode: "any" | "all"; due_hours: number | null;
  remind_before_hours: number | null; escalate_to: AssigneeRef | null;
}
export interface WorkflowCondition { field: string; op: "eq" | "neq" | "gt" | "gte" | "lt" | "lte" | "contains"; value: string }
export interface WorkflowDefinition {
  id: UUID; name: string; description: string | null; is_active: boolean; version: number;
  trigger: { mode: "manual" | "on_publish"; document_type_id: UUID | null; conditions: WorkflowCondition[] };
  steps: WorkflowStep[]; reject_document: boolean; running_instances: number; created_at: string; updated_at: string;
  kind?: "approval" | "state_machine"; states?: unknown[]; transitions?: unknown[];
}
export interface WorkflowTaskT {
  id: UUID; instance_id: UUID; workflow: string; step_index: number; step_name: string; steps_total: number; kind?: "approval" | "assignment";
  status: "pending" | "approved" | "rejected" | "cancelled"; due_at: string | null; overdue: boolean; is_escalation: boolean;
  assignee_id: UUID; assignee_name: string | null; decided_by_name: string | null; decided_at: string | null;
  comment: string | null; created_at: string;
  document: { id: UUID; title: string; status: DocumentStatus; document_type: string | null } | null;
}
export interface WorkflowInstanceT {
  id: UUID; definition_id: UUID | null; workflow: string; version: number; status: "running" | "approved" | "rejected" | "cancelled";
  current_step: number; steps: WorkflowStep[]; trigger: "manual" | "automatic"; started_by_name: string | null;
  created_at: string; finished_at: string | null; tasks: WorkflowTaskT[];
}
export interface NotificationT { id: UUID; kind: string; title: string; body: string | null; link: string | null; is_read: boolean; created_at: string }

// ------------------------------------------------------------ external sharing
export interface ExternalShareT {
  id: UUID; recipient_email: string; recipient_name: string | null; message: string | null;
  mode: "documents" | "filter"; document_ids: UUID[]; document_titles: string[];
  filter: { folder_id?: UUID; document_type_id?: UUID; tag?: string };
  allow_download: boolean; password_protected: boolean; expires_at: string; revoked_at: string | null;
  status: "active" | "expired" | "revoked"; email_status: "queued" | "not_configured";
  access_count: number; last_accessed_at: string | null; created_at: string; created_by_name: string | null; link: string | null;
}
