export type TicketStatus =
  | "open"
  | "in_progress"
  | "waiting_for_applicant"
  | "waiting_approval"
  | "resolved"
  | "escalated";

export type UserRole = "applicant" | "support" | "knowledge_admin" | "admin";

export interface AuthUser {
  id: string;
  tenant_id: string;
  email: string;
  display_name: string;
  role: UserRole;
  member_id: string | null;
}

export interface LoginResult {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: EvidenceCitation[];
  meta?: Record<string, unknown>;
  created_at: string;
}

export interface Conversation {
  id: string;
  tenant_id: string;
  status: string;
  messages: ChatMessage[];
}

export interface TicketDraft {
  title: string;
  description: string;
  category: string;
  priority: "normal" | "high" | "urgent";
  meeting_no: string;
  meeting_no_source: string;
  resource: string;
  tried_steps: string;
  citations: EvidenceCitation[];
  related_tickets?: Array<{ id: string; title: string; status: string }>;
  conversation_id: string;
}

export interface Ticket {
  id: string;
  tenant_id: string;
  applicant_member_id: string | null;
  meeting_id: string | null;
  meeting_no?: string | null;
  meeting_subject?: string | null;
  recording_asset_id: string | null;
  conversation_id?: string | null;
  title: string;
  description: string;
  category?: string;
  status: TicketStatus;
  priority: string;
  internal_note?: string | null;
  reply_draft?: string | null;
  tracking_token?: string | null;
  assignee?: string | null;
  sla_due_at?: string | null;
  sla_breached?: boolean;
  resolved_at?: string | null;
  first_response_at?: string | null;
  csat_rating?: number | null;
  csat_comment?: string | null;
  created_at: string;
}

export interface TicketReply {
  id: string;
  ticket_id: string;
  author_role: string;
  author_name: string;
  body: string;
  created_at: string;
}

export interface TicketStats {
  total: number;
  unresolved: number;
  by_status: Record<string, number>;
  by_priority: Record<string, number>;
  by_category: Record<string, number>;
  sla_breached: number;
  sla_policy_hours: Record<string, number>;
  avg_first_response_minutes: number | null;
  avg_resolution_minutes: number | null;
  csat_count: number;
  csat_average: number | null;
  csat_satisfaction_rate: number | null;
  daily: Array<{ date: string; created: number; resolved: number }>;
  generated_at: string;
}

export interface AuditEvent {
  id: string;
  action: string;
  outcome: string;
  details: Record<string, unknown>;
  actor_member_id?: string | null;
  created_at: string;
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  source_url: string;
  source_version: string;
  is_active: boolean;
  chunk_count: number;
  updated_at: string;
}

export interface KnowledgeDocumentImport {
  format: "json" | "markdown";
  id: string;
  title: string;
  source_url: string;
  source_version: string;
  content: string;
}

export interface KnowledgeGap {
  id: string;
  conversation_id: string;
  note: string | null;
  addressed: boolean;
  addressed_note: string | null;
  addressed_at: string | null;
  created_at: string;
  messages: string[];
}

export interface PublicTicketTimelineItem {
  kind: string;
  label: string;
  detail?: string;
  status?: string;
  author?: string;
  created_at: string;
}

export interface PublicTicket {
  ticket: {
    id: string;
    title: string;
    category: string;
    priority: string;
    status: TicketStatus;
    status_label: string;
    meeting_no?: string | null;
    assignee?: string | null;
    sla_due_at?: string | null;
    sla_breached?: boolean;
    created_at: string;
    resolved_at?: string | null;
  };
  timeline: PublicTicketTimelineItem[];
  replies: Array<{ id: string; author_role: string; author_name: string; body: string; created_at: string }>;
  can_reply: boolean;
  can_rate: boolean;
  csat: { rating: number | null; comment: string | null; submitted_at: string | null };
}

export interface EvaluationReport {
  sample_count: number;
  evaluation_scope: string;
  retrieval_recall_at_5: number | null;
  mrr_at_5: number | null;
  intent_accuracy: number | null;
  intent_macro_f1: number | null;
  answer_accuracy: number | null;
  abstention_accuracy: number | null;
  citation_support_rate: number | null;
  field_exact_rate: number | null;
  closed_loop_rate: number | null;
  access_control_accuracy: number | null;
  task_success_rate: number | null;
  citation_precision?: number | null;
  over_refusal_rate?: number | null;
  llm_fallback_rate?: number | null;
  auth_rbac_accuracy?: number | null;
  trace_coverage_rate?: number | null;
  notification_enqueue_rate?: number | null;
  confirmation_gate_violations: number | null;
  duplicate_creates: number | null;
  tenant_leaks: number | null;
  latency_ms_mean: number | null;
  latency_ms_p50: number | null;
  latency_ms_p95: number | null;
  threshold_used?: number | null;
  measurement_status: Record<string, "measured" | "unmeasured">;
  per_case: Array<Record<string, unknown>>;
  unmeasured: string[];
}

export interface EvaluationRun {
  id: string;
  dataset_version: string;
  run_at?: string;
  created_at?: string;
  prompt_version?: string;
  model_provider?: string;
  config?: Record<string, unknown>;
  report: EvaluationReport;
}

export interface EvidenceCitation {
  document_id: string;
  title?: string;
  source_url?: string;
  source_version?: string;
  chunk_index?: number;
  section?: string;
  doc_type?: string;
  quote?: string;
}

export interface RunEvidence {
  text: string;
  score: number;
  citation: EvidenceCitation;
}

export interface RunInterrupt {
  kind: "request_information" | "recording_access_approval";
  ticket_id: string;
  missing_fields?: string[];
  recording_asset_id?: string;
  eligible_approver_ids?: string[];
  reason_code?: string;
  evidence?: RunEvidence[];
}

export interface RunCompleted {
  status: string;
  diagnosis?: string;
  reply_draft?: string;
  next_action?: string;
  evidence: RunEvidence[];
  interrupted: boolean;
  trace_id?: string;
}

export type RunEvent =
  | { type: "step"; node: string; status?: string }
  | { type: "interrupt"; value: RunInterrupt }
  | { type: "completed"; value: RunCompleted }
  | { type: "error"; code: string };

export type RunResumeInput =
  | { action: "information"; answers: Record<string, string> }
  | { action: "approval"; decision: "approved" | "rejected"; note?: string };

export interface ConversationSummary {
  id: string;
  tenant_id: string;
  status: string;
  title: string;
  preview: string;
  message_count: number;
  created_at: string;
  updated_at: string;
  has_draft: boolean;
}

export interface TraceSummary {
  trace_id: string;
  tenant_id: string | null;
  user_id: string | null;
  method: string;
  path: string;
  route: string | null;
  status_code: number;
  duration_ms: number;
  span_count: number;
  error_count: number;
  created_at: string;
}

export interface TraceSpan {
  span: string;
  duration_ms: number;
  [key: string]: unknown;
}

export interface TraceDetail extends TraceSummary {
  spans: TraceSpan[];
  errors: Array<Record<string, unknown>>;
}

export interface NotificationRecord {
  id: string;
  tenant_id: string;
  ticket_id: string | null;
  event: string;
  channel: string;
  recipient: string | null;
  subject: string;
  body: string;
  status: "pending" | "sent" | "failed";
  attempts: number;
  last_error: string | null;
  trace_id: string | null;
  created_at: string;
  sent_at: string | null;
}

export interface KnowledgeSearchResult {
  document_id: string;
  title: string;
  section: string;
  source_url: string;
  source_version: string;
  chunk_index: number;
  doc_type: string;
  score: number;
  lexical_score: number;
  semantic_score: number;
  coverage: number;
  meta_coverage: number;
  preview: string;
}

export interface KnowledgeSearchResponse {
  query: string;
  as_of: string;
  count: number;
  results: KnowledgeSearchResult[];
}

export interface WikiStatus {
  pages: number;
  active: number;
  superseded: number;
  expired: number;
  raw_sources: number;
  links: number;
  error_count: number;
  warning_count: number;
  types: string[];
  issues: Array<{ level: string; page: string; rule: string; message: string }>;
}


export interface TenantMember {
  id: string;
  tenant_id: string;
  display_name: string;
  email: string;
  role: string;
}
