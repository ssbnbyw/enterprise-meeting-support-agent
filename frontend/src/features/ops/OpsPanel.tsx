import { useEffect, useState } from "react";
import {
  ApiError,
  dispatchNotifications,
  getTrace,
  listNotifications,
  listTraces,
  retryNotification,
} from "../../shared/api/client";
import type { NotificationRecord, TraceDetail, TraceSummary } from "../../shared/api/types";
import { formatDateTime } from "../../shared/time";

type OpsTab = "traces" | "notifications";

function messageOf(reason: unknown, fallback: string): string {
  return reason instanceof ApiError ? reason.message : fallback;
}

export function OpsPanel({ tenantId }: { tenantId: string }) {
  const [tab, setTab] = useState<OpsTab>("traces");
  const [traces, setTraces] = useState<TraceSummary[]>([]);
  const [traceDetail, setTraceDetail] = useState<TraceDetail | null>(null);
  const [traceQuery, setTraceQuery] = useState("");
  const [withSpans, setWithSpans] = useState(true);
  const [errorOnly, setErrorOnly] = useState(false);
  const [notifications, setNotifications] = useState<NotificationRecord[]>([]);
  const [notificationStatus, setNotificationStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function loadTraces() {
    try {
      setTraces(await listTraces(tenantId, {
        q: traceQuery.trim() || undefined, withSpans, errorOnly, limit: 100,
      }));
      setError("");
    } catch (reason) {
      setError(messageOf(reason, "无法加载链路追踪列表。"));
    }
  }

  async function loadNotifications() {
    try {
      setNotifications(await listNotifications(tenantId, { status: notificationStatus || undefined, limit: 80 }));
      setError("");
    } catch (reason) {
      setError(messageOf(reason, "无法加载通知队列。"));
    }
  }

  useEffect(() => { if (tab === "traces") void loadTraces(); else void loadNotifications(); }, [tab, tenantId, errorOnly, notificationStatus]);

  async function openTrace(traceId: string) {
    try {
      setTraceDetail(await getTrace(tenantId, traceId));
      setError("");
    } catch (reason) {
      setError(messageOf(reason, "无法读取 trace 详情。"));
    }
  }

  async function dispatchAll() {
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await dispatchNotifications(tenantId);
      setNotice(`已处理通知：发送 ${result.sent} 条，失败 ${result.failed} 条。`);
      await loadNotifications();
    } catch (reason) {
      setError(messageOf(reason, "通知派发失败。"));
    } finally { setBusy(false); }
  }

  async function retryOne(id: string) {
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await retryNotification(tenantId, id);
      setNotice(result.status === "sent" ? "通知已补发成功。" : `补发仍失败：${result.last_error ?? "未知错误"}`);
      await loadNotifications();
    } catch (reason) {
      setError(messageOf(reason, "补发通知失败。"));
    } finally { setBusy(false); }
  }

  return <section className="ops-panel" aria-labelledby="ops-title">
    <div className="queue-heading">
      <div>
        <p className="section-kicker">可观测与通知</p>
        <h2 id="ops-title">链路追踪与通知队列</h2>
      </div>
      <div className="button-row">
        <button className={tab === "traces" ? "quiet-button active-tab" : "quiet-button"} onClick={() => setTab("traces")}>链路追踪</button>
        <button className={tab === "notifications" ? "quiet-button active-tab" : "quiet-button"} onClick={() => setTab("notifications")}>通知队列</button>
      </div>
    </div>
    {error && <p className="run-error ops-note" role="alert">{error}</p>}
    {notice && <p className="success-note ops-note" role="status">{notice}</p>}

    {tab === "traces" && <>
      <div className="ops-filters">
        <input aria-label="搜索路径、工单号或 trace_id" value={traceQuery} onChange={(event) => setTraceQuery(event.target.value)} placeholder="搜索路径 / 工单号 / trace_id，例如 cdcd2651 或 diagnose" />
        <button type="button" className="quiet-button" onClick={() => void loadTraces()}>查询</button>
        <label className="ops-check"><input type="checkbox" checked={withSpans} onChange={(event) => setWithSpans(event.target.checked)} /> 仅看业务链路（含 span）</label>
        <label className="ops-check"><input type="checkbox" checked={errorOnly} onChange={(event) => setErrorOnly(event.target.checked)} /> 仅看错误 / 4xx / 5xx</label>
        <span className="queue-count">{traces.length} 条请求</span>
      </div>
      <div className="ops-grid">
        <div className="ops-list">
          {traces.length === 0 && <p className="queue-message">{withSpans ? "当前没有含业务 span 的链路。可取消勾选「仅看业务链路」查看全部 HTTP 请求，或点击查询刷新。" : "暂无追踪记录。发送一条消息、运行 AI 诊断或提交工单后会出现在这里。"}</p>}
          {traces.map((item) => (
            <button key={item.trace_id} type="button" className={`trace-row ${traceDetail?.trace_id === item.trace_id ? "active" : ""}`} onClick={() => void openTrace(item.trace_id)}>
              <span className={`trace-status status-${item.status_code >= 400 ? "fail" : "ok"}`}>{item.status_code}</span>
              <span className="trace-main">
                <strong>{item.method} {item.path}</strong>
                <small>{formatDateTime(item.created_at)} · {item.duration_ms.toFixed(1)} ms · {item.span_count} spans {item.error_count > 0 ? `· ${item.error_count} errors` : ""}</small>
              </span>
            </button>
          ))}
        </div>
        <div className="trace-detail">
          {!traceDetail && <p className="queue-message">点击左侧任意请求查看 span 耗时与错误。</p>}
          {traceDetail && <>
            <h3>{traceDetail.method} {traceDetail.route ?? traceDetail.path}</h3>
            <p className="draft-meta">trace {traceDetail.trace_id} · {traceDetail.status_code} · {traceDetail.duration_ms.toFixed(1)} ms · tenant {traceDetail.tenant_id ?? "—"}</p>
            {traceDetail.errors.length > 0 && <div className="trace-errors"><strong>错误</strong>{traceDetail.errors.map((item, index) => <code key={index}>{JSON.stringify(item)}</code>)}</div>}
            <ol className="span-list">
              {traceDetail.spans.map((span, index) => (
                <li key={`${span.span}-${index}`}>
                  <strong>{span.span}</strong>
                  <span>{span.duration_ms} ms</span>
                  <code>{JSON.stringify(Object.fromEntries(Object.entries(span).filter(([key]) => key !== "span" && key !== "duration_ms")))}</code>
                </li>
              ))}
            </ol>
            {traceDetail.spans.length === 0 && <p className="draft-meta">该请求没有业务 span（例如健康检查或纯 CRUD 请求）。</p>}
          </>}
        </div>
      </div>
    </>}

    {tab === "notifications" && <>
      <div className="ops-filters">
        <select aria-label="按通知状态筛选" value={notificationStatus} onChange={(event) => setNotificationStatus(event.target.value)}>
          <option value="">全部状态</option><option value="pending">待发送 pending</option><option value="sent">已发送 sent</option><option value="failed">失败 failed</option>
        </select>
        <button type="button" className="primary-button" disabled={busy} onClick={() => void dispatchAll()}>{busy ? "派发中…" : "派发待发送通知"}</button>
        <span className="queue-count">{notifications.length} 条通知</span>
      </div>
      {notifications.length === 0 && <p className="queue-message">暂无通知记录。创建工单、回复或评价后会自动入队。</p>}
      <ul className="notification-list">
        {notifications.map((item) => (
          <li key={item.id} className={`notification-item notif-${item.status}`}>
            <div>
              <strong>{item.subject}</strong>
              <span>{item.event} · {item.channel} · 收件人 {item.recipient ?? "未指定（演示模式）"} · 尝试 {item.attempts} 次 · {formatDateTime(item.created_at)}</span>
              {item.trace_id && <span>trace {item.trace_id} · ticket {item.ticket_id ?? "—"}</span>}
              {item.last_error && <span className="notif-error">失败原因：{item.last_error}</span>}
            </div>
            <div className="button-row">
              <span className={`ticket-status notif-badge-${item.status}`}>{item.status === "sent" ? "已发送" : item.status === "failed" ? "失败" : "待发送"}</span>
              <button type="button" className="quiet-button" disabled={busy || item.status === "sent"} onClick={() => void retryOne(item.id)}>{item.status === "failed" ? "重试" : "立即发送"}</button>
            </div>
          </li>
        ))}
      </ul>
    </>}
  </section>;
}
