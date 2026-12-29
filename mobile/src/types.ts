export interface Tenant { id: string; slug: string; name: string }
export interface User { id: string; email: string; full_name: string; must_change_password?: boolean }

export interface Session {
  access_token: string;
  refresh_token: string;
  device_id: string;
  device_secret: string | null;
  user: User;
  tenant: Tenant | null;
  tenants: Tenant[];
  permissions: string[];
}

export type ApprovalStatus = "pending" | "approved" | "denied" | "expired" | "used";
export interface PendingEnrolment { approval_required: true; status: ApprovalStatus; number: number; expires_in: number; approval_token: string }

export interface Approval {
  id: string;
  kind: "web" | "device";
  via: string;
  device_name: string | null;
  user_agent: string | null;
  ip_address: string | null;
  tenant_name: string | null;
  created_at: string;
  expires_in: number;
  choices: number[];
}

export interface Device { id: string; name: string; platform: string; created_at: string; last_seen_at: string | null; current: boolean }
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }

export interface Doc {
  id: string;
  title: string;
  file_name: string;
  mime_type: string;
  extension: string;
  file_size: number;
  page_count: number | null;
  document_type: { name: string; color: string | null } | null;
  status: string;
  created_at: string;
  tags: string[];
}
export interface DocDetail extends Doc {
  owner_name: string | null;
  metadata: { definition_id: string; display_name: string; value: unknown; display_value: string | null; sensitive: boolean }[];
}

export interface WorkflowTask {
  id: string;
  workflow: string;
  step_name: string;
  due_at: string | null;
  overdue: boolean;
  document: { id: string; title: string; document_type: string | null } | null;
}
export interface Assignment {
  id: string;
  purpose: "validation" | "review" | "information";
  purpose_label: string;
  status: string;
  target_label: string;
  document_ids: string[];
  created_by: string | null;
  instructions: string | null;
  due_at: string | null;
}

export interface Citation { document_id?: string; title?: string; page_from?: number | null }
export interface LinaMessage { id: string; role: "user" | "assistant"; content: string; citations: Citation[] | null }
export interface Service { id: string; name: string }
