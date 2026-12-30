import { useEffect, useState } from "react";
import { getPublicTicket } from "../../shared/api/client";
import type { PublicTicket } from "../../shared/api/types";
import { formatDateTime } from "../../shared/time";

export function TicketTrackingCard({ token, onClear }: { token: string; onClear?: () => void }) {
  const [data, setData] = useState<PublicTicket | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function load() {
    if (!token) return;
    setLoading(true);
    setError("");
    try {
      setData(await getPublicTicket(token));
    } catch {
      setError("暂时无法读取工单进度，请稍后刷新。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (token) void load();
    else setData(null);
  }, [token]);

  if (!token) return null;

  return (
    <section className="tracking-card" aria-labelledby="tracking-title">
      <div className="tracking-heading">
        <div>
          <p className="section-kicker">我的工单进度</p>
          <h3 id="tracking-title">{data ? data.ticket.title : "读取中…"}</h3>
        </div>
        <div className="button-row">
          <button type="button" className="quiet-button" disabled={loading} onClick={load}>
            {loading ? "刷新中…" : "刷新进度"}
          </button>
          <a className="quiet-button link-button" href={`/track/${encodeURIComponent(token)}`} target="_blank" rel="noreferrer">打开完整进度页</a>
          {onClear && <button type="button" className="quiet-button" onClick={onClear}>清除</button>}
        </div>
      </div>
      {error && <p className="run-error" role="alert">{error}</p>}
      {data && (
        <>
          <p className="tracking-meta">
            工单号 <strong>{data.ticket.id}</strong> · 当前状态：
            <span className={`ticket-status status-${data.ticket.status}`}>{data.ticket.status_label}</span>
            {data.ticket.meeting_no ? ` · 会议号 ${data.ticket.meeting_no}` : ""}
            {data.ticket.assignee ? ` · 处理人 ${data.ticket.assignee}` : ""}
          </p>
          <ol className="tracking-timeline">
            {data.timeline.map((item, index) => (
              <li key={`${item.kind}-${index}`}>
                <strong>{item.label}</strong>
                {item.detail && <p>{item.detail}</p>}
                <span>{formatDateTime(item.created_at)}</span>
              </li>
            ))}
          </ol>
          {data.csat.rating !== null && <p className="tracking-hint">已评价：{data.csat.rating} / 5{data.csat.comment ? ` · ${data.csat.comment}` : ""}</p>}
          <p className="tracking-hint">
            {data.can_reply
              ? "支持人员的回复与状态变更会显示在这里；可在完整进度页补充信息。"
              : data.can_rate
                ? "工单已解决：可在完整进度页提交满意度评价。"
                : "工单已解决。"}
          </p>
        </>
      )}
    </section>
  );
}
