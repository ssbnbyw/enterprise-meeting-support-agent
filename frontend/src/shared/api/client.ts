import type { AuditEvent, AuthUser, Conversation, ConversationSummary, EvaluationRun, KnowledgeDocument, KnowledgeDocumentImport, KnowledgeGap, KnowledgeSearchResponse, LoginResult, NotificationRecord, PublicTicket, RunCompleted, RunEvent, RunInterrupt, RunResumeInput, TenantMember, Ticket, TicketDraft, TicketReply, TicketStats, TicketStatus, TraceDetail, TraceSummary, WikiStatus } from "./types";

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
const TOKEN_KEY = "meeting-support-auth-token";

export function getAuthToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setAuthToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearAuthToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

export function authHeaders(): Record<string, string> {
  const token = getAuthToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit, options: { skipAuth?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    "X-Request-Id": crypto.randomUUID(),
    ...(options.skipAuth ? {} : authHeaders()),
    ...(init?.headers as Record<string, string> | undefined),
  };
  const response = await fetch(`${apiBase}${path}`, { ...init, headers });
  if (!response.ok) {
    const traceId = response.headers.get("X-Request-Id");
    let detail = "";
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") detail = payload.detail;
    } catch {
      detail = "";
    }
    throw new ApiError(
      `请求失败（${response.status}）${detail ? `：${detail}` : ""}${traceId ? `，trace: ${traceId}` : ""}`,
      response.status,
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function login(email: string, password: string): Promise<LoginResult> {
  return request<LoginResult>("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  }, { skipAuth: true });
}

export function fetchMe(): Promise<AuthUser> {
  return request<AuthUser>("/auth/me");
}

export function listTickets(
  tenantId: string,
  filters: { status?: string; category?: string; priority?: string; q?: string; sort?: string; assignee?: string } = {},
): Promise<Ticket[]> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  Object.entries(filters).forEach(([key, value]) => { if (value) query.set(key, value); });
  return request<Ticket[]>(`/tickets?${query}`);
}

export function getTicketStats(tenantId: string): Promise<TicketStats> {
  return request<TicketStats>(`/tickets/stats?tenant_id=${encodeURIComponent(tenantId)}`);
}

export function getTicketAudit(tenantId: string, ticketId: string): Promise<AuditEvent[]> {
  return request<AuditEvent[]>(`/tickets/${encodeURIComponent(ticketId)}/audit?tenant_id=${encodeURIComponent(tenantId)}`);
}

export function assignTicket(tenantId: string, ticketId: string, assignee: string): Promise<Ticket> {
  return request<Ticket>(`/tickets/${encodeURIComponent(ticketId)}/assign?tenant_id=${encodeURIComponent(tenantId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ assignee }),
  });
}

export async function downloadTicketsCsv(tenantId: string): Promise<void> {
  const response = await fetch(`${apiBase}/tickets/export?tenant_id=${encodeURIComponent(tenantId)}`, {
    headers: { Accept: "text/csv", ...authHeaders() },
  });
  if (!response.ok) throw new ApiError(`导出失败（${response.status}）`, response.status);
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "tickets.csv";
  link.click();
  URL.revokeObjectURL(url);
}

export function createConversation(tenantId: string): Promise<Conversation> {
  return request<Conversation>(`/conversations?tenant_id=${encodeURIComponent(tenantId)}`, { method: "POST" });
}

export function getConversation(tenantId: string, id: string): Promise<Conversation> {
  return request<Conversation>(`/conversations/${encodeURIComponent(id)}?tenant_id=${encodeURIComponent(tenantId)}`);
}

export async function sendChatMessage(tenantId: string, id: string, content: string,
                                      onStatus?: (status: string) => void): Promise<Conversation> {
  const response = await fetch(`${apiBase}/conversations/${encodeURIComponent(id)}/messages/stream?tenant_id=${encodeURIComponent(tenantId)}`, {
    method: "POST",
    headers: { Accept: "text/event-stream", "Content-Type": "application/json", "X-Request-Id": crypto.randomUUID(), ...authHeaders() },
    body: JSON.stringify({ content }),
  });
  if (!response.ok || !response.body) throw new ApiError(`消息发送失败（${response.status}）`, response.status);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let conversation: Conversation | null = null;
  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";
    for (const frame of frames) {
      const event = frame.match(/^event: (.+)$/m)?.[1];
      const data = frame.match(/^data: (.+)$/m)?.[1];
      if (!event || !data) continue;
      const payload = JSON.parse(data) as Record<string, unknown>;
      if (event === "status") onStatus?.(String(payload.status ?? "working"));
      if (event === "message" && Array.isArray(payload.messages)) {
        conversation = { id, tenant_id: tenantId, status: "active", messages: payload.messages as Conversation["messages"] };
      }
      if (event === "error") {
        throw new ApiError(
          `会话处理失败，请稍后重试。${payload.trace_id ? `（trace: ${String(payload.trace_id)}）` : ""}`,
          response.status || 500,
        );
      }
    }
    if (done) break;
  }
  if (!conversation) throw new ApiError("会话流未返回完成消息。", response.status);
  return conversation;
}

export function createTicketDraft(tenantId: string, id: string): Promise<{ draft: TicketDraft; confirmation_token: string }> {
  return request(`/conversations/${encodeURIComponent(id)}/draft?tenant_id=${encodeURIComponent(tenantId)}`, { method: "POST" });
}

export function updateTicketDraft(tenantId: string, id: string, draft: Pick<TicketDraft, "title" | "description" | "category" | "priority" | "meeting_no">): Promise<{ draft: TicketDraft; confirmation_token: string }> {
  return request(`/conversations/${encodeURIComponent(id)}/draft?tenant_id=${encodeURIComponent(tenantId)}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(draft),
  });
}

export function cancelTicketDraft(tenantId: string, id: string): Promise<void> {
  return request<void>(`/conversations/${encodeURIComponent(id)}/draft?tenant_id=${encodeURIComponent(tenantId)}`, { method: "DELETE" });
}

export function associateRelatedTicket(tenantId: string, conversationId: string, ticketId: string): Promise<{ ticket: Ticket; associated: boolean }> {
  return request(`/conversations/${encodeURIComponent(conversationId)}/draft/associate/${encodeURIComponent(ticketId)}?tenant_id=${encodeURIComponent(tenantId)}`, { method: "POST" });
}

export function submitKnowledgeFeedback(tenantId: string, conversationId: string, helpful: boolean): Promise<void> {
  return request(`/knowledge-gaps/${encodeURIComponent(conversationId)}?tenant_id=${encodeURIComponent(tenantId)}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ helpful }),
  });
}

export function getPublicTicket(trackingToken: string): Promise<PublicTicket> {
  return request(`/public/tickets/${encodeURIComponent(trackingToken)}`, undefined, { skipAuth: true });
}

export function replyPublicTicket(trackingToken: string, body: string): Promise<{ ticket: PublicTicket; reply: { id: string; body: string; created_at: string } }> {
  return request(`/public/tickets/${encodeURIComponent(trackingToken)}/replies`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ body }),
  }, { skipAuth: true });
}

export function ratePublicTicket(trackingToken: string, rating: number, comment?: string): Promise<PublicTicket> {
  return request(`/public/tickets/${encodeURIComponent(trackingToken)}/csat`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rating, comment: comment || null }),
  }, { skipAuth: true });
}

export function sendTicketReply(
  tenantId: string,
  ticketId: string,
  body: string,
  newStatus?: TicketStatus,
): Promise<{ ticket: Ticket; reply: TicketReply }> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  return request(`/tickets/${encodeURIComponent(ticketId)}/replies?${query}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ body, new_status: newStatus }),
  });
}

export function listKnowledgeGaps(tenantId: string): Promise<KnowledgeGap[]> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  return request<KnowledgeGap[]>(`/knowledge-gaps?${query}`);
}

export function updateKnowledgeGap(
  tenantId: string,
  gapId: string,
  addressed: boolean,
  addressedNote?: string,
): Promise<KnowledgeGap> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  return request(`/knowledge-gaps/${encodeURIComponent(gapId)}?${query}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ addressed, addressed_note: addressedNote ?? null }),
  });
}

export function listKnowledgeDocuments(): Promise<KnowledgeDocument[]> {
  return request<KnowledgeDocument[]>("/knowledge/documents");
}

export function importKnowledgeDocument(payload: KnowledgeDocumentImport): Promise<{ id: string; title: string; source_version: string; chunk_count: number }> {
  return request("/knowledge/documents/import", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
}

export function setKnowledgeDocumentActive(documentId: string, active: boolean): Promise<{ id: string; is_active: boolean }> {
  return request(`/knowledge/documents/${encodeURIComponent(documentId)}/active?active=${active}`, { method: "PATCH" });
}

export function runEvaluation(tenantId: string): Promise<EvaluationRun> {
  return request(`/evaluations/run?tenant_id=${encodeURIComponent(tenantId)}`, { method: "POST" });
}

export function listEvaluationRuns(): Promise<EvaluationRun[]> {
  return request<EvaluationRun[]>("/evaluations/runs");
}

export function compareEvaluationRuns(runId: string, baselineId: string): Promise<{
  current_run_id: string; baseline_run_id: string;
  metrics: Record<string, { baseline: number | null; current: number | null; delta: number | null }>;
}> {
  return request(`/evaluations/runs/${encodeURIComponent(runId)}/compare/${encodeURIComponent(baselineId)}`);
}

export function evaluationReportUrl(runId: string, options: { baselineId?: string; download?: boolean } = {}): string {
  const query = new URLSearchParams();
  if (options.baselineId) query.set("baseline_id", options.baselineId);
  if (options.download) query.set("download", "true");
  const suffix = query.toString() ? `?${query}` : "";
  return `${apiBase}/evaluations/runs/${encodeURIComponent(runId)}/report${suffix}`;
}

export async function fetchEvaluationReportHtml(runId: string, options: { baselineId?: string } = {}): Promise<string> {
  const response = await fetch(evaluationReportUrl(runId, options), {
    headers: { Accept: "text/html", ...authHeaders() },
  });
  if (!response.ok) throw new ApiError(`评测报告读取失败（${response.status}）`, response.status);
  return await response.text();
}

export function confirmTicketDraft(tenantId: string, id: string, token: string): Promise<{ ticket: Ticket; created: boolean }> {
  return request(`/conversations/${encodeURIComponent(id)}/confirm?tenant_id=${encodeURIComponent(tenantId)}`, {
    method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify({ confirmation_token: token }),
  });
}

export function getTicket(tenantId: string, ticketId: string): Promise<Ticket> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  return request<Ticket>(`/tickets/${encodeURIComponent(ticketId)}?${query}`);
}

export function updateTicketStatus(
  tenantId: string,
  ticketId: string,
  status: TicketStatus,
): Promise<Ticket> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  return request<Ticket>(`/tickets/${encodeURIComponent(ticketId)}/status?${query}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
}

export function updateTicketInternal(tenantId: string, ticketId: string, changes: { internal_note: string; reply_draft: string }): Promise<Ticket> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  return request<Ticket>(`/tickets/${encodeURIComponent(ticketId)}/internal?${query}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(changes),
  });
}

export async function diagnoseTicket(
  tenantId: string,
  ticketId: string,
  onEvent: (event: RunEvent) => void,
  signal?: AbortSignal,
): Promise<string> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  const response = await fetch(
    `${apiBase}/tickets/${encodeURIComponent(ticketId)}/diagnose?${query}`,
    { method: "POST", headers: { Accept: "text/event-stream", "X-Request-Id": crypto.randomUUID(), ...authHeaders() }, signal },
  );
  await consumeRunEvents(response, onEvent);
  const runId = response.headers.get("X-Agent-Run-Id");
  if (!runId) throw new ApiError("诊断响应缺少运行记录标识", response.status);
  return runId;
}

export async function resumeAgentRun(
  tenantId: string,
  runId: string,
  input: RunResumeInput,
  onEvent: (event: RunEvent) => void,
  actorMemberId?: string,
  signal?: AbortSignal,
): Promise<void> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  const headers: Record<string, string> = { Accept: "text/event-stream", "Content-Type": "application/json", "X-Request-Id": crypto.randomUUID(), ...authHeaders() };
  if (actorMemberId) headers["X-Demo-Actor-Id"] = actorMemberId;
  const response = await fetch(`${apiBase}/agent-runs/${encodeURIComponent(runId)}/resume?${query}`, {
    method: "POST",
    headers,
    body: JSON.stringify(input),
    signal,
  });
  await consumeRunEvents(response, onEvent);
}

async function consumeRunEvents(
  response: Response,
  onEvent: (event: RunEvent) => void,
): Promise<void> {
  if (!response.ok || !response.body) {
    let detail = "";
    let traceId = response.headers.get("X-Request-Id") ?? "";
    try {
      const payload = (await response.json()) as { detail?: unknown; trace_id?: unknown };
      if (typeof payload.detail === "string") detail = payload.detail;
      if (typeof payload.trace_id === "string" && payload.trace_id) traceId = payload.trace_id;
    } catch {
      // Non-JSON error response.
    }
    throw new ApiError(
      `诊断请求失败（${response.status}）${detail ? `：${detail}` : ""}${traceId ? `，trace: ${traceId}` : ""}`,
      response.status,
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";
    for (const frame of frames) {
      const event = frame.match(/^event: (.+)$/m)?.[1];
      const data = frame.match(/^data: (.+)$/m)?.[1];
      if (!event || !data) continue;
      const payload = JSON.parse(data) as Record<string, unknown>;
      if (event === "step" && typeof payload.node === "string") {
        onEvent({ type: "step", node: payload.node, status: payload.status as string | undefined });
      } else if (event === "interrupt") {
        onEvent({ type: "interrupt", value: payload as unknown as RunInterrupt });
      } else if (event === "completed") {
        onEvent({ type: "completed", value: payload as unknown as RunCompleted });
      } else if (event === "error") {
        onEvent({ type: "error", code: String(payload.code ?? "workflow_execution_failed") });
      }
    }
    if (done) break;
  }
}

export function listConversations(tenantId: string): Promise<ConversationSummary[]> {
  return request(`/conversations?tenant_id=${encodeURIComponent(tenantId)}`);
}

export function listTraces(
  tenantId: string,
  filters: { path?: string; q?: string; withSpans?: boolean; errorOnly?: boolean; limit?: number } = {},
): Promise<TraceSummary[]> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  if (filters.path) query.set("path", filters.path);
  if (filters.q) query.set("q", filters.q);
  if (filters.withSpans) query.set("with_spans", "true");
  if (filters.errorOnly) query.set("error_only", "true");
  if (filters.limit) query.set("limit", String(filters.limit));
  return request(`/traces?${query}`);
}

export function getTrace(tenantId: string, traceId: string): Promise<TraceDetail> {
  return request(`/traces/${encodeURIComponent(traceId)}?tenant_id=${encodeURIComponent(tenantId)}`);
}

export function listNotifications(
  tenantId: string,
  filters: { ticketId?: string; status?: string; limit?: number } = {},
): Promise<NotificationRecord[]> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  if (filters.ticketId) query.set("ticket_id", filters.ticketId);
  if (filters.status) query.set("status", filters.status);
  if (filters.limit) query.set("limit", String(filters.limit));
  return request(`/notifications?${query}`);
}

export function dispatchNotifications(tenantId: string): Promise<{ dispatched: number; sent: number; failed: number }> {
  return request(`/notifications/dispatch?tenant_id=${encodeURIComponent(tenantId)}`, { method: "POST" });
}

export function retryNotification(tenantId: string, notificationId: string): Promise<NotificationRecord> {
  return request(`/notifications/${encodeURIComponent(notificationId)}/retry?tenant_id=${encodeURIComponent(tenantId)}`, { method: "POST" });
}

export function searchKnowledge(payload: { query: string; limit?: number; as_of?: string }): Promise<KnowledgeSearchResponse> {
  return request("/knowledge/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getWikiStatus(): Promise<WikiStatus> {
  return request("/knowledge/wiki/status");
}


export function listMembers(tenantId: string): Promise<TenantMember[]> {
  return request(`/members?tenant_id=${encodeURIComponent(tenantId)}`);
}
