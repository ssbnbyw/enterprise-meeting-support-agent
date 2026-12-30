import { useEffect, useState } from "react";
import { updateTicketInternal } from "../../shared/api/client";
import type { Ticket } from "../../shared/api/types";

export function InternalHandling({ ticket, tenantId, onUpdated }: { ticket: Ticket; tenantId: string; onUpdated: (ticket: Ticket) => void }) {
  const [note, setNote] = useState(ticket.internal_note ?? "");
  const [reply, setReply] = useState(ticket.reply_draft ?? "");
  const [status, setStatus] = useState("");
  useEffect(() => { setNote(ticket.internal_note ?? ""); setReply(ticket.reply_draft ?? ""); }, [ticket.id, ticket.internal_note, ticket.reply_draft]);
  async function save() {
    try { onUpdated(await updateTicketInternal(tenantId, ticket.id, { internal_note: note, reply_draft: reply })); setStatus("已保存到内部记录"); }
    catch { setStatus("保存失败，请重试"); }
  }
  return <section className="conversation-context"><p className="section-kicker">内部处理</p>
    <label className="form-field">内部备注<textarea rows={3} value={note} onChange={(event) => setNote(event.target.value)} /></label>
    <label className="form-field">回复草稿（不会发送给用户）<textarea rows={3} value={reply} onChange={(event) => setReply(event.target.value)} /></label>
    <button className="quiet-button" onClick={save}>保存内部内容</button>{status && <span role="status"> {status}</span>}
  </section>;
}
