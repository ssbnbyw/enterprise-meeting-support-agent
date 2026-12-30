export type TicketStatus =
  | "open"
  | "in_progress"
  | "waiting_for_applicant"
  | "waiting_approval"
  | "resolved"
  | "escalated";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: EvidenceCitation[];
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
  recording_asset_id: string | null;
  conversation_id?: string | null;
  title: string;
  description: string;
  category?: string;
  status: TicketStatus;
  priority: string;
  internal_note?: string | null;
  reply_draft?: string | null;
  created_at: string;
}

export interface EvaluationReport {
  sample_count: number;
  evaluation_scope: string;
  retrieval_recall_at_5: number | null;
  mrr_at_5: number | null;
  intent_accuracy: number | null;
  intent_macro_f1: number | null;
  abstention_accuracy: number | null;
  citation_support_rate: number | null;
  field_exact_rate: number | null;
  confirmation_gate_violations: number | null;
  duplicate_creates: number | null;
  tenant_leaks: number | null;
  latency_ms_mean: number | null;
  latency_ms_p50: number | null;
  latency_ms_p95: number | null;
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
}

export type RunEvent =
  | { type: "step"; node: string; status?: string }
  | { type: "interrupt"; value: RunInterrupt }
  | { type: "completed"; value: RunCompleted }
  | { type: "error"; code: string };

export type RunResumeInput =
  | { action: "information"; answers: Record<string, string> }
  | { action: "approval"; decision: "approved" | "rejected"; note?: string };
