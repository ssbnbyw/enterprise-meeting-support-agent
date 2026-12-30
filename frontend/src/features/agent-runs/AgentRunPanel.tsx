import { useEffect, useState } from "react";
import {
  ApiError,
  diagnoseTicket,
  getTicket,
  listMembers,
  resumeAgentRun,
  updateTicketStatus,
} from "../../shared/api/client";
import type { RunCompleted, RunEvent, RunInterrupt, TenantMember, Ticket } from "../../shared/api/types";

const fieldLabels: Record<string, string> = {
  applicant_member_id: "申请人",
  meeting_no: "会议号",
  recording_asset_id: "录制或转写资源 ID",
  requested_asset_type: "要核查的内容",
};

const fieldHelp: Record<string, string> = {
  applicant_member_id: "可填成员 ID、姓名或邮箱，例如 member-applicant / Kai Zhang / kai@northstar.example；外部成员场景可填 member-outsider。",
  meeting_no: "演示会议号：846-210-375。",
  recording_asset_id: "仅当同一会议存在多个同类型资源时需要填写。",
};

const fieldPlaceholders: Record<string, string> = {
  applicant_member_id: "例如 member-applicant",
  meeting_no: "例如 846-210-375",
  recording_asset_id: "例如 asset-requestable-recording",
};

const nodeLabels: Record<string, string> = {
  load_context: "核对工单与会议上下文",
  request_missing_info: "等待补充关键信息",
  retrieve_rules: "检索公开规则依据",
  diagnose: "生成处理建议",
  wait_for_approval: "等待授权人员审批",
  finalize: "整理回复草稿",
};

const diagnosisLabels: Record<string, string> = {
  access_allowed: "当前账号已有访问权限",
  approval_required: "需要录制管理者审批",
  owner_action_required: "需要录制创建者调整分享范围",
  outside_tenant: "申请人不属于当前企业",
  asset_processing: "录制仍在生成处理中",
  asset_failed: "录制生成失败",
  asset_unavailable: "目标内容当前不可用",
  account_restricted: "账户状态限制访问",
  context_required: "还需要人工核实",
  resource_not_found: "未找到匹配的会议或资源",
};

const statusLabels: Record<string, string> = {
  ready_to_reply: "已完成核查",
  waiting_approval: "等待授权人员审批",
  needs_information: "等待补充信息",
  escalated: "建议转交人工处理",
  access_granted: "审批通过，访问权限已更新",
  approval_rejected: "审批未通过",
};

interface AgentRunPanelProps {
  tenantId: string;
  ticket: Ticket;
  onTicketUpdated: (ticket: Ticket) => void;
}

export function AgentRunPanel({ tenantId, ticket, onTicketUpdated }: AgentRunPanelProps) {
  const [runId, setRunId] = useState<string | null>(null);
  const [interrupt, setInterrupt] = useState<RunInterrupt | null>(null);
  const [result, setResult] = useState<RunCompleted | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [actorId, setActorId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [traceId, setTraceId] = useState<string | null>(null);
  const [members, setMembers] = useState<TenantMember[]>([]);

  useEffect(() => {
    listMembers(tenantId).then(setMembers).catch(() => setMembers([]));
  }, [tenantId]);

  useEffect(() => {
    setRunId(null);
    setInterrupt(null);
    setResult(null);
    setEvents([]);
    setAnswers({});
    setError(null);
    setTraceId(null);
  }, [ticket.id]);

  const receiveEvent = (event: RunEvent) => {
    setEvents((current) => [...current, event]);
    if (event.type === "interrupt") {
      setInterrupt(event.value);
      if (event.value.kind === "request_information") {
        const requested = new Set(event.value.missing_fields ?? []);
        setAnswers((current) => Object.fromEntries(
          Object.entries(current).filter(([field]) => requested.has(field)),
        ));
      }
      if (event.value.eligible_approver_ids?.length) {
        setActorId(event.value.eligible_approver_ids[0]);
      }
    } else if (event.type === "completed") {
      setResult(event.value);
      if (event.value.trace_id) setTraceId(event.value.trace_id);
      if (!event.value.interrupted) setInterrupt(null);
    } else if (event.type === "error") {
      setError("工作流运行失败，请检查后端日志后重试。");
    }
  };

  async function startRun() {
    setBusy(true);
    setError(null);
    setRunId(null);
    setInterrupt(null);
    setResult(null);
    setEvents([]);
    setTraceId(null);
    try {
      const newRunId = await diagnoseTicket(tenantId, ticket.id, receiveEvent);
      setRunId(newRunId);
      await refreshTicket();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "无法启动工单诊断。");
    } finally {
      setBusy(false);
    }
  }

  async function resume(input: Parameters<typeof resumeAgentRun>[2], approver?: string) {
    if (!runId) return;
    setBusy(true);
    setError(null);
    try {
      await resumeAgentRun(tenantId, runId, input, receiveEvent, approver);
      await refreshTicket();
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "无法继续当前工单处理。");
    } finally {
      setBusy(false);
    }
  }

  async function refreshTicket() {
    try {
      onTicketUpdated(await getTicket(tenantId, ticket.id));
    } catch {
      // Keep the completed run visible if the queue refresh fails.
    }
  }

  async function markResolved() {
    setBusy(true);
    setError(null);
    try {
      const updated = await updateTicketStatus(tenantId, ticket.id, "resolved");
      onTicketUpdated(updated);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "无法更新工单状态。");
    } finally {
      setBusy(false);
    }
  }

  const missingFields = interrupt?.kind === "request_information" ? interrupt.missing_fields ?? [] : [];
  const approvers = interrupt?.kind === "recording_access_approval"
    ? interrupt.eligible_approver_ids ?? []
    : [];

  return (
    <section className="run-panel" aria-labelledby="run-panel-title">
      <div className="run-panel-heading">
        <div>
          <p className="section-kicker">处理工作区</p>
          <h2 id="run-panel-title">诊断与建议</h2>
        </div>
        <button className="primary-button" onClick={startRun} disabled={busy}>
          {busy ? "处理中…" : "启动 AI 诊断"}
        </button>
      </div>

      {error && <p className="run-error" role="alert">{error}</p>}
      {events.length > 0 && (
        <ol className="run-timeline" aria-label="工作流步骤">
          {events.filter((event) => event.type === "step").map((event, index) => (
            <li key={`${event.type}-${index}`}>
              {event.type === "step" ? nodeLabels[event.node] ?? event.node : "工作流事件"}
            </li>
          ))}
        </ol>
      )}

      {interrupt?.kind === "request_information" && (
        <form className="interrupt-card" onSubmit={(event) => {
          event.preventDefault();
          const requestedAnswers = Object.fromEntries(
            missingFields.map((field) => [field, answers[field] ?? ""]),
          );
          void resume({ action: "information", answers: requestedAnswers });
        }}>
          <h3>需要补充信息</h3>
          <p>请补齐下面缺少的信息。提交后，Agent 会继续查找会议资源、检索规则并给出处理结果。</p>
          {missingFields.map((field) => (
            <label className="form-field" key={field}>
              <span>{fieldLabels[field] ?? field}</span>
              {field === "requested_asset_type" ? (
                <select
                  required
                  value={answers[field] ?? ""}
                  onChange={(event) => setAnswers((current) => ({ ...current, [field]: event.target.value }))}
                >
                  <option value="">选择需要核查的内容</option>
                  <option value="cloud_recording">云录制</option>
                  <option value="transcript">会议转写</option>
                </select>
              ) : field === "applicant_member_id" ? (
                <>
                  <input
                    required
                    autoComplete="off"
                    list="applicant-member-options"
                    placeholder="member-applicant 或 Kai Zhang"
                    value={answers[field] ?? ""}
                    onChange={(event) => setAnswers((current) => ({ ...current, [field]: event.target.value }))}
                  />
                  <datalist id="applicant-member-options">
                    {members.map((member) => (
                      <option key={member.id} value={member.id}>{member.display_name} · {member.email} · {member.role}</option>
                    ))}
                    <option value="member-outsider">Sam Lee · sam@lakeside.example · 外部成员示例</option>
                  </datalist>
                </>
              ) : (
                <input
                  required
                  autoComplete="off"
                  placeholder={fieldPlaceholders[field] ?? "请输入"}
                  value={answers[field] ?? ""}
                  onChange={(event) => setAnswers((current) => ({ ...current, [field]: event.target.value }))}
                />
              )}
              {fieldHelp[field] && <small>{fieldHelp[field]}</small>}
            </label>
          ))}
          <button className="secondary-button" disabled={busy}>
            {busy ? "正在继续核查…" : "提交信息并继续核查"}
          </button>
        </form>
      )}

      {interrupt?.kind === "recording_access_approval" && (
        <div className="interrupt-card">
          <h3>访问申请等待审批</h3>
          <p>仅展示后端策略认可的审批成员。登录态下审批人取自当前账号绑定的成员，演示可用 creator@northstar.example（member-creator）审批。</p>
          <label className="form-field">
            <span>审批人</span>
            <select value={actorId} onChange={(event) => setActorId(event.target.value)}>
              {approvers.map((id) => <option key={id} value={id}>{id}</option>)}
            </select>
          </label>
          <div className="button-row">
            <button className="secondary-button" disabled={busy} onClick={() => void resume(
              { action: "approval", decision: "approved" }, actorId,
            )}>批准</button>
            <button className="quiet-button" disabled={busy} onClick={() => void resume(
              { action: "approval", decision: "rejected" }, actorId,
            )}>拒绝</button>
          </div>
        </div>
      )}

      {result && (
        <div className="run-result">
          <div className="result-summary">
            <div className="result-status">
              {diagnosisLabels[result.diagnosis ?? ""] ?? result.diagnosis ?? "诊断结果"}
            </div>
            <span className={`result-badge ${result.interrupted ? "result-badge-waiting" : ""}`}>
              {statusLabels[result.status] ?? result.status}
            </span>
          </div>
          {result.reply_draft && (
            <div className="reply-section">
              <h3>建议回复</h3>
              <p className="reply-draft">{result.reply_draft}</p>
            </div>
          )}
          {result.next_action && <p className="next-action"><strong>下一步：</strong>{
            result.next_action === "reply_with_access_granted" ? "通知申请人重新打开内容。" :
            result.next_action === "reply_and_escalate" ? "将核查结果和证据交给有权限的责任人。" :
            "客服确认回复草稿后发送给申请人。"
          }</p>}
          {!result.interrupted && ticket.status !== "resolved" && (
            <button className="secondary-button" disabled={busy} onClick={() => void markResolved()}>
              {busy ? "正在更新工单…" : "确认处理完成"}
            </button>
          )}
          {result.evidence.length > 0 && (
            <div className="evidence-list">
              <div className="evidence-heading">
                <h3>知识库检索依据</h3>
                <span>{result.evidence.length} 条命中</span>
              </div>
              {result.evidence.map((item, index) => (
                <article className="evidence-item" key={`${item.citation.document_id}-${index}`}>
                  <strong>{item.citation.title ?? item.citation.document_id}</strong>
                  <p>{item.text}</p>
                  {item.citation.source_version && <small>规则快照：{item.citation.source_version}</small>}
                  {item.citation.source_url && (
                    <a href={item.citation.source_url} target="_blank" rel="noreferrer">查看公开来源</a>
                  )}
                </article>
              ))}
            </div>
          )}
        </div>
      )}
      {runId && <p className="run-id">运行记录：{runId}{traceId ? ` · trace：${traceId}（可在「链路与通知」按 trace_id 或工单号查询）` : ""}</p>}
    </section>
  );
}
