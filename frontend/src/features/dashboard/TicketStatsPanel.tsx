import { useEffect, useState } from "react";
import { ApiError, getTicketStats } from "../../shared/api/client";
import type { TicketStats } from "../../shared/api/types";

const statusLabels: Record<string, string> = {
  open: "待处理",
  in_progress: "处理中",
  waiting_for_applicant: "等待补充",
  waiting_approval: "等待审批",
  resolved: "已解决",
  escalated: "已转交",
};

const priorityLabels: Record<string, string> = { urgent: "紧急", high: "高", normal: "普通", low: "低" };

export function TicketStatsPanel({ tenantId, refreshKey }: { tenantId: string; refreshKey: number }) {
  const [stats, setStats] = useState<TicketStats | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    getTicketStats(tenantId)
      .then((value) => { if (active) { setStats(value); setError(""); } })
      .catch((reason: unknown) => { if (active) setError(reason instanceof ApiError ? reason.message : "无法加载运营看板。"); });
    return () => { active = false; };
  }, [tenantId, refreshKey]);

  if (error && !stats) return <section className="stats-panel"><p className="run-error" role="alert">{error}</p></section>;
  if (!stats) return <section className="stats-panel"><p className="queue-message">正在加载运营看板…</p></section>;

  const maxDaily = Math.max(1, ...stats.daily.map((item) => Math.max(item.created, item.resolved)));

  return (
    <section className="stats-panel" aria-labelledby="stats-title">
      <div className="queue-heading">
        <div>
          <p className="section-kicker">运营看板</p>
          <h2 id="stats-title">支持服务概览</h2>
        </div>
        <span className="queue-count">SLA：紧急 {stats.sla_policy_hours.urgent}h / 高 {stats.sla_policy_hours.high}h / 普通 {stats.sla_policy_hours.normal}h</span>
      </div>
      <div className="stats-grid">
        <div className="stat-card"><span>全部工单</span><strong>{stats.total}</strong></div>
        <div className="stat-card"><span>未结工单</span><strong>{stats.unresolved}</strong></div>
        <div className={`stat-card ${stats.sla_breached > 0 ? "stat-alert" : ""}`}><span>SLA 超时</span><strong>{stats.sla_breached}</strong></div>
        <div className="stat-card"><span>平均首响</span><strong>{stats.avg_first_response_minutes === null ? "—" : `${stats.avg_first_response_minutes} 分钟`}</strong></div>
        <div className="stat-card"><span>平均解决时长</span><strong>{stats.avg_resolution_minutes === null ? "—" : `${stats.avg_resolution_minutes} 分钟`}</strong></div>
        <div className="stat-card"><span>满意度 CSAT</span><strong>{stats.csat_average === null ? "暂无" : `${stats.csat_average} / 5`}</strong><small>{stats.csat_count} 份评价 · 好评率 {stats.csat_satisfaction_rate === null ? "—" : `${Math.round(stats.csat_satisfaction_rate * 100)}%`}</small></div>
      </div>
      <div className="stats-columns">
        <div className="stats-block">
          <p className="section-kicker">状态分布</p>
          {Object.entries(statusLabels).map(([status, label]) => {
            const count = stats.by_status[status] ?? 0;
            const width = stats.total ? Math.round((count / stats.total) * 100) : 0;
            return (
              <div key={status} className="bar-row">
                <span>{label}</span>
                <div className="bar-track"><div className={`bar-fill bar-${status}`} style={{ width: `${width}%` }} /></div>
                <strong>{count}</strong>
              </div>
            );
          })}
          <p className="section-kicker stats-sub">优先级分布</p>
          <p className="stats-inline">
            {Object.entries(stats.by_priority).map(([priority, count]) => `${priorityLabels[priority] ?? priority} ${count}`).join(" · ") || "暂无数据"}
          </p>
          <p className="section-kicker stats-sub">类别分布</p>
          <p className="stats-inline">
            {Object.entries(stats.by_category).sort((a, b) => b[1] - a[1]).map(([category, count]) => `${category} ${count}`).join(" · ") || "暂无数据"}
          </p>
        </div>
        <div className="stats-block">
          <p className="section-kicker">近 7 天新建 / 已解决</p>
          <div className="daily-chart">
            {stats.daily.map((item) => (
              <div key={item.date} className="daily-col">
                <div className="daily-bars">
                  <div className="daily-bar daily-created" title={`新建 ${item.created}`} style={{ height: `${Math.round((item.created / maxDaily) * 100)}%` }} />
                  <div className="daily-bar daily-resolved" title={`已解决 ${item.resolved}`} style={{ height: `${Math.round((item.resolved / maxDaily) * 100)}%` }} />
                </div>
                <span>{item.date.slice(5)}</span>
              </div>
            ))}
          </div>
          <p className="stats-legend"><i className="legend-created" /> 新建 <i className="legend-resolved" /> 已解决</p>
        </div>
      </div>
    </section>
  );
}
