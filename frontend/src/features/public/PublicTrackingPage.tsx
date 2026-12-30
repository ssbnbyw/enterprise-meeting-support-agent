import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, getPublicTicket, ratePublicTicket, replyPublicTicket } from "../../shared/api/client";
import type { PublicTicket } from "../../shared/api/types";
import { formatDateTime } from "../../shared/time";

export function PublicTrackingPage({ token }: { token: string }) {
  const [data, setData] = useState<PublicTicket | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [replyText, setReplyText] = useState("");
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      setData(await getPublicTicket(token));
    } catch (reason) {
      setError(reason instanceof ApiError && reason.status === 404 ? "工单不存在或链接已失效。" : "暂时无法读取工单进度，请稍后刷新。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void load(); }, [token]);

  async function submitReply(event: FormEvent) {
    event.preventDefault();
    if (!replyText.trim()) return;
    setBusy(true); setNotice("");
    try {
      const result = await replyPublicTicket(token, replyText.trim());
      setData(result.ticket);
      setReplyText("");
      setNotice("补充信息已发送，支持人员会看到。");
    } catch (reason) {
      setNotice(reason instanceof ApiError ? reason.message : "发送失败，请稍后重试。");
    } finally { setBusy(false); }
  }

  async function submitRating() {
    if (!rating) { setNotice("请先选择满意度评分。"); return; }
    setBusy(true); setNotice("");
    try {
      setData(await ratePublicTicket(token, rating, comment.trim() || undefined));
      setNotice("感谢评价，反馈已记录。");
    } catch (reason) {
      setNotice(reason instanceof ApiError ? reason.message : "提交评价失败，请稍后重试。");
    } finally { setBusy(false); }
  }

  return (
    <main className="shell public-shell">
      <p className="eyebrow">工单进度 · 只读令牌访问</p>
      <h1>{data ? data.ticket.title : loading ? "读取中…" : "工单进度"}</h1>
      {error && <p className="run-error" role="alert">{error}</p>}
      {data && (
        <>
          <section className="status-card public-status">
            <span className={`ticket-status status-${data.ticket.status}`}>{data.ticket.status_label}</span>
            <span>工单号 {data.ticket.id}</span>
            {data.ticket.meeting_no && <span>会议号 {data.ticket.meeting_no}</span>}
            {data.ticket.assignee && <span>处理人 {data.ticket.assignee}</span>}
            {data.ticket.sla_due_at && <span>期望处理时间 {formatDateTime(data.ticket.sla_due_at)}</span>}
          </section>
          {notice && <p className="success-note" role="status">{notice}</p>}
          <section className="tracking-card public-tracking">
            <div className="tracking-heading">
              <div><p className="section-kicker">处理时间线</p><h3>进度与支持回复</h3></div>
              <button type="button" className="quiet-button" disabled={loading} onClick={() => void load()}>{loading ? "刷新中…" : "刷新进度"}</button>
            </div>
            <ol className="tracking-timeline">
              {data.timeline.map((item, index) => (
                <li key={`${item.kind}-${index}`}>
                  <strong>{item.label}</strong>
                  {item.detail && <p>{item.detail}</p>}
                  <span>{formatDateTime(item.created_at)}</span>
                </li>
              ))}
            </ol>
            {data.can_reply && (
              <form className="public-reply" onSubmit={submitReply}>
                <label className="form-field">补充信息或回复支持人员
                  <textarea rows={3} value={replyText} maxLength={12000} onChange={(event) => setReplyText(event.target.value)} placeholder="例如：补充会议号、已尝试的步骤或说明问题仍存在" />
                </label>
                <button className="primary-button" disabled={busy || !replyText.trim()} type="submit">{busy ? "发送中…" : "发送补充信息"}</button>
              </form>
            )}
          </section>
          <section className="tracking-card public-csat">
            <p className="section-kicker">服务评价</p>
            {data.csat.rating !== null ? (
              <p>你已评价：<strong>{data.csat.rating} / 5</strong>{data.csat.comment ? ` · ${data.csat.comment}` : ""}</p>
            ) : data.can_rate ? (
              <>
                <h3>问题解决了吗？给本次支持打分</h3>
                <div className="csat-stars" role="radiogroup" aria-label="满意度评分">
                  {[1, 2, 3, 4, 5].map((value) => (
                    <button key={value} type="button" role="radio" aria-checked={rating === value} className={value <= rating ? "star active" : "star"} onClick={() => setRating(value)}>★</button>
                  ))}
                </div>
                <label className="form-field">补充评价（选填）
                  <input value={comment} maxLength={1000} onChange={(event) => setComment(event.target.value)} placeholder="例如：处理很快，说明清楚" />
                </label>
                <button className="primary-button" disabled={busy || !rating} type="button" onClick={() => void submitRating()}>{busy ? "提交中…" : "提交评价"}</button>
              </>
            ) : (
              <p className="tracking-hint">工单解决后可以在这里提交满意度评价。</p>
            )}
          </section>
        </>
      )}
      <p className="identity-note">此链接包含只读追踪令牌，请勿转发给他人；页面不会展示租户、内部备注等内部字段。</p>
    </main>
  );
}
