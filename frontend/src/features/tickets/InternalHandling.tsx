import { useEffect, useState } from "react";
import { assignTicket, sendTicketReply, updateTicketInternal } from "../../shared/api/client";
import type { Ticket, TicketStatus } from "../../shared/api/types";

const nextStatusOptions: Array<{ value: "" | TicketStatus; label: string }> = [
  { value: "", label: "仅发送回复，不改变状态" },
  { value: "in_progress", label: "同时改为：处理中" },
  { value: "waiting_for_applicant", label: "同时改为：等待补充" },
  { value: "waiting_approval", label: "同时改为：等待审批" },
  { value: "escalated", label: "同时改为：已转交" },
  { value: "resolved", label: "同时改为：已解决" },
];

export function InternalHandling({ ticket, tenantId, onUpdated }: { ticket: Ticket; tenantId: string; onUpdated: (ticket: Ticket) => void }) {
  const [note, setNote] = useState(ticket.internal_note ?? "");
  const [reply, setReply] = useState(ticket.reply_draft ?? "");
  const [nextStatus, setNextStatus] = useState<"" | TicketStatus>("");
  const [assignee, setAssignee] = useState(ticket.assignee ?? "");
  const [status, setStatus] = useState("");
  const [sending, setSending] = useState(false);
  const [assigning, setAssigning] = useState(false);
  useEffect(() => {
    setNote(ticket.internal_note ?? "");
    setReply(ticket.reply_draft ?? "");
    setAssignee(ticket.assignee ?? "");
  }, [ticket.id, ticket.internal_note, ticket.reply_draft, ticket.assignee]);
  async function save() {
    try { onUpdated(await updateTicketInternal(tenantId, ticket.id, { internal_note: note, reply_draft: reply })); setStatus("已保存到内部记录"); }
    catch { setStatus("保存失败，请重试"); }
  }
  async function assign() {
    if (!assignee.trim()) { setStatus("请填写处理人"); return; }
    setAssigning(true);
    try {
      onUpdated(await assignTicket(tenantId, ticket.id, assignee.trim()));
      setStatus(`已分派给 ${assignee.trim()}`);
    } catch {
      setStatus("分派失败：工单已解决或服务不可用");
    } finally {
      setAssigning(false);
    }
  }
  async function sendReply() {
    if (!reply.trim()) { setStatus("请先填写回复内容"); return; }
    setSending(true);
    try {
      const result = await sendTicketReply(tenantId, ticket.id, reply.trim(), nextStatus || undefined);
      onUpdated(result.ticket);
      setNextStatus("");
      setStatus("回复已发送，用户可在工单进度页看到");
    } catch {
      setStatus("发送失败：状态流转不合法或服务不可用");
    } finally {
      setSending(false);
    }
  }
  return <section className="conversation-context"><p className="section-kicker">内部处理</p>
    <div className="assign-row">
      <label className="form-field">处理人（分派）
        <input value={assignee} maxLength={120} onChange={(event) => setAssignee(event.target.value)} placeholder="例如 Li Wei" />
      </label>
      <button type="button" className="quiet-button" disabled={assigning || ticket.status === "resolved"} onClick={() => void assign()}>{assigning ? "分派中…" : "分派工单"}</button>
      <span className="assign-hint">当前处理人：{ticket.assignee ?? "未分派"}</span>
    </div>
    <label className="form-field">内部备注（仅支持人员可见）<textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} /></label>
    <label className="form-field">回复内容（保存为草稿；发送后会出现在用户的工单进度页）<textarea rows={3} value={reply} onChange={(event) => setReply(event.target.value)} /></label>
    <div className="button-row reply-actions">
      <button className="quiet-button" onClick={save}>保存内部内容</button>
      <select aria-label="发送回复时同时更新状态" value={nextStatus} onChange={(event) => setNextStatus(event.target.value as "" | TicketStatus)}>
        {nextStatusOptions.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
      <button className="primary-button" disabled={sending || !reply.trim()} onClick={sendReply}>{sending ? "发送中…" : "发送回复给用户"}</button>
    </div>
    {status && <span role="status"> {status}</span>}
  </section>;
}
