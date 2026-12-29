import type { RunCompleted, RunEvent, RunInterrupt, RunResumeInput, Ticket, TicketStatus } from "./types";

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

export function listTickets(tenantId: string): Promise<Ticket[]> {
  const query = new URLSearchParams({ tenant_id: tenantId });
  return request<Ticket[]>(`/tickets?${query}`);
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
