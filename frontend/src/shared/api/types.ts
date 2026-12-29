export type TicketStatus =
  | "open"
  | "in_progress"
  | "waiting_for_applicant"
  | "waiting_approval"
  | "resolved"
  | "escalated";

export interface Ticket {
  id: string;
  tenant_id: string;
  applicant_member_id: string | null;
  meeting_id: string | null;
  recording_asset_id: string | null;
  title: string;
  description: string;
  status: TicketStatus;
  priority: string;
  created_at: string;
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
