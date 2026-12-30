import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import {
  ApiError,
  associateRelatedTicket,
  cancelTicketDraft,
  confirmTicketDraft,
  createConversation,
  createTicketDraft,
  getConversation,
  listConversations,
  sendChatMessage,
  submitKnowledgeFeedback,
  updateTicketDraft,
} from "../../shared/api/client";
import type { Conversation, ConversationSummary, TicketDraft } from "../../shared/api/types";
import { formatDateTime } from "../../shared/time";
import { TicketTrackingCard } from "../tickets/TicketTrackingCard";

interface Props { tenantId: string; onTicketCreated: () => void }

function errorText(reason: unknown, fallback: string): string {
  return reason instanceof ApiError ? reason.message : fallback;
}

export function ChatPanel({ tenantId, onTicketCreated }: Props) {
  const storageKey = `meeting-support-conversation-${tenantId}`;
  const trackingKey = `meeting-support-ticket-token-${tenantId}`;
  const [trackingToken, setTrackingToken] = useState(() => localStorage.getItem(trackingKey) ?? "");
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [summaries, setSummaries] = useState<ConversationSummary[]>([]);
  const [draft, setDraft] = useState<TicketDraft | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [agentStatus, setAgentStatus] = useState("");
  const [feedbackSent, setFeedbackSent] = useState<"" | "helpful" | "unhelpful">("");
  const [draftError, setDraftError] = useState("");
  const endRef = useRef<HTMLDivElement | null>(null);

  async function refreshSummaries() {
    try {
      setSummaries(await listConversations(tenantId));
    } catch {
      // History list is a convenience; do not block the chat on it.
    }
  }

  useEffect(() => {
    void refreshSummaries();
    const saved = localStorage.getItem(storageKey);
    if (saved) {
      getConversation(tenantId, saved)
        .then((value) => { setConversation(value); setFeedbackSent(""); })
        .catch(() => localStorage.removeItem(storageKey));
    }
  }, [storageKey, tenantId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [conversation?.messages.length, agentStatus]);

  async function startConversation() {
    setBusy(true); setError(""); setNotice("");
    try {
      const next = await createConversation(tenantId);
      localStorage.setItem(storageKey, next.id);
      setConversation(next);
      setDraft(null);
      setFeedbackSent("");
      setDraftError("");
      await refreshSummaries();
    } catch (reason) {
      setError(errorText(reason, "无法创建会话，请确认后端服务已启动。"));
    } finally { setBusy(false); }
  }

  async function switchConversation(id: string) {
    if (id === conversation?.id) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const next = await getConversation(tenantId, id);
      localStorage.setItem(storageKey, id);
      setConversation(next);
      setDraft(null);
      setDraftError("");
      setFeedbackSent("");
    } catch (reason) {
      setError(errorText(reason, "无法打开历史会话，请刷新后重试。"));
    } finally { setBusy(false); }
  }

  async function send(content: string) {
    if (!content.trim()) return;
    setBusy(true); setError(""); setNotice("");
    try {
      let active = conversation;
      if (!active) {
        active = await createConversation(tenantId);
        localStorage.setItem(storageKey, active.id);
      }
      setInput("");
      setAgentStatus("正在检索知识库…");
      setConversation(await sendChatMessage(tenantId, active.id, content.trim(), (status) => {
        setAgentStatus(status === "retrieving" ? "正在检索知识库并生成引用…" : status);
      }));
      setFeedbackSent("");
      await refreshSummaries();
    } catch (reason) {
      setError(errorText(reason, "消息未能发送。请稍后重试；已保存的会话仍可恢复。"));
    } finally { setBusy(false); setAgentStatus(""); }
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    await send(input);
  }

  async function makeDraft() {
    if (!conversation) return;
    setBusy(true); setError(""); setDraftError("");
    try {
      const result = await createTicketDraft(tenantId, conversation.id);
      setDraft(result.draft);
      setConversation({ ...conversation, status: "draft" });
    } catch (reason) {
      setError(errorText(reason, "请先在对话中描述问题，再生成工单草稿。"));
    } finally { setBusy(false); }
  }

  async function saveDraft() {
    if (!conversation || !draft) return;
    setBusy(true); setError(""); setDraftError("");
    try {
      const result = await updateTicketDraft(tenantId, conversation.id, {
        title: draft.title,
        description: draft.description,
        category: draft.category,
        priority: draft.priority,
        meeting_no: draft.meeting_no,
      });
      const created = await confirmTicketDraft(tenantId, conversation.id, result.confirmation_token);
      setNotice(`工单 ${created.ticket.id} 已创建，状态：待处理。可在下方查看进度与支持回复。`);
      if (created.ticket.tracking_token) {
        localStorage.setItem(trackingKey, created.ticket.tracking_token);
        setTrackingToken(created.ticket.tracking_token);
      }
      setConversation({ ...conversation, status: "submitted" });
      setDraft(null);
      onTicketCreated();
      await refreshSummaries();
    } catch (reason) {
      setDraftError(errorText(reason, "提交失败，草稿已保留。请检查会议号或稍后重试。"));
    } finally { setBusy(false); }
  }

  async function cancelDraft() {
    if (!conversation) return;
    setBusy(true);
    try {
      await cancelTicketDraft(tenantId, conversation.id);
      setDraft(null);
      setConversation({ ...conversation, status: "active" });
    }
    catch (reason) { setError(errorText(reason, "草稿取消失败，请重试。")); }
    finally { setBusy(false); }
  }

  async function associateTicket(ticketId: string) {
    if (!conversation) return;
    setBusy(true);
    try {
      const result = await associateRelatedTicket(tenantId, conversation.id, ticketId);
      setNotice(`已关联已有工单 ${result.ticket.id}。`);
      setDraft(null);
      onTicketCreated();
      await refreshSummaries();
    } catch (reason) { setError(errorText(reason, "无法关联该工单，请刷新后重试。")); }
    finally { setBusy(false); }
  }

  async function sendFeedback(helpful: boolean) {
    if (!conversation || feedbackSent) return;
    try {
      await submitKnowledgeFeedback(tenantId, conversation.id, helpful);
      setFeedbackSent(helpful ? "helpful" : "unhelpful");
      setNotice(helpful ? "感谢反馈，已记录下来。" : "已记录未解决问题，供知识维护使用。");
    } catch (reason) {
      const message = errorText(reason, "反馈已提交过，或暂时无法保存。");
      setError(message);
    }
  }

  const hasUserMessage = conversation?.messages.some((item) => item.role === "user");

  return <div className="chat-layout">
    <aside className="chat-history" aria-label="历史会话">
      <div className="chat-history-head">
        <div><p className="section-kicker">我的会话</p><strong>{summaries.length} 个</strong></div>
        <button type="button" className="quiet-button" disabled={busy} onClick={() => void startConversation()}>新会话</button>
      </div>
      {summaries.length === 0 && <p className="history-empty">还没有历史会话，发送第一条问题后会自动保存在这里。</p>}
      <ul>
        {summaries.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={`history-item ${conversation?.id === item.id ? "active" : ""}`}
              disabled={busy}
              onClick={() => void switchConversation(item.id)}
            >
              <strong>{item.title || "新会话"}</strong>
              <span>{item.message_count} 条消息 · {formatDateTime(item.updated_at)}</span>
            </button>
          </li>
        ))}
      </ul>
    </aside>
    <section className="chat-card" aria-labelledby="chat-title">
      <div className="chat-heading">
        <div><p className="section-kicker">自助支持</p><h2 id="chat-title">描述你遇到的问题</h2></div>
        {conversation && <button className="quiet-button" onClick={() => void startConversation()} disabled={busy}>新会话</button>}
      </div>
      {!conversation?.messages.length && <div className="prompt-start">
        <p>先查会议云录制、转写与会议支持的合成知识库；回答会附带可核对的引用片段。仍未解决时，可以从当前对话生成工单草稿并确认提交。</p>
        <div className="suggestions">
          {["我找不到昨天会议的转写内容", "云录制提示我没有访问权限", "会议里听不到声音，换了耳机也没用", "企业要求单点登录但同事登录失败"].map((text) =>
            <button key={text} className="suggestion" disabled={busy} onClick={() => void send(text)}>{text}</button>)}
        </div>
      </div>}
      <div className="chat-messages" aria-live="polite">
        {conversation?.messages.map((message) => <article key={message.id} className={`chat-message ${message.role}`}>
          <span>{message.role === "user" ? "你" : "支持助手"}</span>
          <p>{message.content}</p>
          {message.citations.length > 0 && <div className="citation-links"><strong>知识依据（点击展开引用原文）</strong>
            {message.citations.map((citation, index) =>
              <details key={`${citation.document_id}-${index}`} className="citation-item">
                <summary>[{index + 1}] {citation.title}{citation.section ? ` · ${citation.section}` : ""} · {citation.source_version}</summary>
                {citation.quote && <blockquote className="citation-quote">{citation.quote}</blockquote>}
                <div className="citation-foot">
                  <span>{citation.document_id} · chunk {citation.chunk_index ?? "—"}</span>
                  {citation.source_url && <a href={citation.source_url} target="_blank" rel="noreferrer">查看来源</a>}
                </div>
              </details>)}
          </div>}
          {message.role === "assistant" && typeof message.meta?.trace_id === "string" && <small className="message-trace">trace {message.meta.trace_id} · {typeof message.meta.answer_mode === "string" ? message.meta.answer_mode : "extractive"}</small>}
        </article>)}
        <div ref={endRef} />
      </div>
      {agentStatus && <p className="agent-status" role="status">{agentStatus}</p>}
      {notice && <p className="success-note" role="status">{notice}</p>}
      <TicketTrackingCard token={trackingToken} onClear={() => { localStorage.removeItem(trackingKey); setTrackingToken(""); }} />
      {conversation?.messages.some((message) => message.role === "assistant") && conversation.status !== "submitted" &&
        <div className="feedback-row">
          <span>这个回答解决了吗？</span>
          <button className="quiet-button" disabled={Boolean(feedbackSent)} onClick={() => void sendFeedback(true)}>{feedbackSent === "helpful" ? "已反馈：有用" : "有用"}</button>
          <button className="quiet-button" disabled={Boolean(feedbackSent)} onClick={() => void sendFeedback(false)}>{feedbackSent === "unhelpful" ? "已记录未解决" : "没解决"}</button>
        </div>}
      {error && <p className="run-error" role="alert">{error}</p>}
      <form className="chat-composer" onSubmit={onSubmit}>
        <textarea value={input} onChange={(event) => setInput(event.target.value)} placeholder="描述会议号、遇到的问题和已经尝试的步骤（Ctrl/⌘ + Enter 发送）" rows={3} maxLength={12000}
          onKeyDown={(event) => { if ((event.ctrlKey || event.metaKey) && event.key === "Enter") void send(input); }} />
        <div className="button-row"><button className="primary-button" aria-busy={busy} disabled={busy || !input.trim()}>{busy ? "处理中…" : "发送消息"}</button>
          <button type="button" className="quiet-button" disabled={busy || !hasUserMessage} onClick={() => void makeDraft()}>仍未解决？创建工单</button></div>
      </form>
      {draft && <section className="draft-card"><p className="section-kicker">提交前确认</p><h3>检查工单内容</h3>
        <label className="form-field">标题<input value={draft.title} onChange={(event) => setDraft({ ...draft, title: event.target.value })} /></label>
        <label className="form-field">问题描述<textarea rows={5} value={draft.description} onChange={(event) => setDraft({ ...draft, description: event.target.value })} /></label>
        <label className="form-field">类别<select value={draft.category} onChange={(event) => setDraft({ ...draft, category: event.target.value })}>{["访问权限", "录制状态", "转写可用性", "账户/企业设置", "其他"].map((item) => <option key={item}>{item}</option>)}</select></label>
        <label className="form-field">会议号（选填）<input placeholder="例如 846-210-375" value={draft.meeting_no} onChange={(event) => setDraft({ ...draft, meeting_no: event.target.value, meeting_no_source: "用户确认/编辑" })} /><small>当前来源：{draft.meeting_no_source}。会议号只用于关联演示会议。</small></label>
        <label className="form-field">紧急程度<select value={draft.priority} onChange={(event) => setDraft({ ...draft, priority: event.target.value as TicketDraft["priority"] })}><option value="normal">普通</option><option value="high">高</option><option value="urgent">紧急</option></select></label>
        <p className="draft-meta">会议号：{draft.meeting_no || "未提供"}（{draft.meeting_no_source}） · 目标资源：{draft.resource} · 引用 {draft.citations.length} 条{draft.tried_steps ? ` · 已尝试：${draft.tried_steps}` : ""}</p>
        {draft.related_tickets?.length ? <div className="related-tickets"><strong>发现同会话/同会议未结工单</strong>{draft.related_tickets.map((ticket) => <p key={ticket.id}>{ticket.title} · {ticket.id} <button type="button" className="quiet-button" disabled={busy} onClick={() => void associateTicket(ticket.id)}>关联此工单</button></p>)}</div> : null}
        {draftError && <p className="run-error" role="alert">{draftError}</p>}
        <div className="button-row"><button className="primary-button" disabled={busy} onClick={() => void saveDraft()}>确认提交工单</button><button className="quiet-button" disabled={busy} onClick={() => void cancelDraft()}>取消</button></div>
      </section>}
    </section>
  </div>;
}
