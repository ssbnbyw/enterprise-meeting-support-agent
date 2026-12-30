import type { Conversation, EvaluationRun, RunCompleted, RunEvent, RunInterrupt, RunResumeInput, Ticket, TicketDraft, TicketStatus } from "./types";

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    headers: { Accept: "application/json", ...init?.headers },
  });
  if (!response.ok) {
    throw new ApiError(`请求失败（${response.status}）`, response.status);
  }
  return (await response.json()) as T;
}

export function listTickets(tenantId: string, filters: { status?: string; category?: string; priority?: string } = {}): Promise<Ticket[]> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  Object.entries(filters).forEach(([key, value]) => { if (value) query.set(key, value); });
  return request<Ticket[]>(`/tickets?${query}`);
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
    method: "POST", headers: { Accept: "text/event-stream", "Content-Type": "application/json" }, body: JSON.stringify({ content }),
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
      if (event === "error") throw new ApiError("会话处理失败，请稍后重试。", response.status || 500);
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
  return fetch(`${apiBase}/conversations/${encodeURIComponent(id)}/draft?tenant_id=${encodeURIComponent(tenantId)}`, { method: "DELETE" })
    .then((response) => { if (!response.ok) throw new ApiError(`取消草稿失败（${response.status}）`, response.status); });
}

export function associateRelatedTicket(tenantId: string, conversationId: string, ticketId: string): Promise<{ ticket: Ticket; associated: boolean }> {
  return request(`/conversations/${encodeURIComponent(conversationId)}/draft/associate/${encodeURIComponent(ticketId)}?tenant_id=${encodeURIComponent(tenantId)}`, { method: "POST" });
}

export function submitKnowledgeFeedback(tenantId: string, conversationId: string, helpful: boolean): Promise<void> {
  return request(`/knowledge-gaps/${encodeURIComponent(conversationId)}?tenant_id=${encodeURIComponent(tenantId)}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ helpful }),
  });
}

export function runEvaluation(tenantId: string): Promise<EvaluationRun> {
  return request(`/evaluations/run?tenant_id=${encodeURIComponent(tenantId)}`, { method: "POST" });
}

export function listEvaluationRuns(): Promise<EvaluationRun[]> {
  return request("/evaluations/runs");
}

export function compareEvaluationRuns(runId: string, baselineId: string): Promise<{
  current_run_id: string; baseline_run_id: string;
  metrics: Record<string, { baseline: number | null; current: number | null; delta: number | null }>;
}> {
  return request(`/evaluations/runs/${encodeURIComponent(runId)}/compare/${encodeURIComponent(baselineId)}`);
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
    { method: "POST", headers: { Accept: "text/event-stream" }, signal },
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
  const headers: Record<string, string> = { Accept: "text/event-stream", "Content-Type": "application/json" };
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
    throw new ApiError(`诊断请求失败（${response.status}）`, response.status);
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
