import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, downloadTicketsCsv, listTickets } from "../../shared/api/client";
import type { Ticket } from "../../shared/api/types";

const statusLabels: Record<Ticket["status"], string> = {
  open: "待处理",
  in_progress: "处理中",
  waiting_for_applicant: "等待补充",
  waiting_approval: "等待审批",
  resolved: "已解决",
  escalated: "已转交",
};

interface TicketQueueProps {
  tenantId: string;
  refreshKey: number;
  onSelect: (ticket: Ticket) => void;
}

export function TicketQueue({ tenantId, refreshKey, onSelect }: TicketQueueProps) {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [sort, setSort] = useState("newest");
  const [keywordInput, setKeywordInput] = useState("");
  const [keyword, setKeyword] = useState("");
  const [exporting, setExporting] = useState(false);
  const [onlyOverdue, setOnlyOverdue] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    listTickets(tenantId, { status: statusFilter, category: categoryFilter, priority: priorityFilter, q: keyword, sort })
      .then((items) => {
        if (active) setTickets(items);
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setError(reason instanceof ApiError ? reason.message : "暂时无法加载工单，请检查服务状态。 ");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tenantId, refreshKey, statusFilter, categoryFilter, priorityFilter, keyword, sort]);

  function onSearch(event: FormEvent) {
    event.preventDefault();
    setKeyword(keywordInput.trim());
  }

  async function onExport() {
    setExporting(true);
    try {
      await downloadTicketsCsv(tenantId);
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : "导出 CSV 失败。");
    } finally {
      setExporting(false);
    }
  }

  return (
    <section className="queue-card" aria-labelledby="queue-title">
      <div className="queue-heading">
        <div>
          <p className="section-kicker">支持队列</p>
          <h2 id="queue-title">近期工单</h2>
        </div>
        <div className="button-row">
          <span className="queue-count">{loading ? "加载中" : `${onlyOverdue ? tickets.filter((ticket) => ticket.sla_breached).length : tickets.length} 条`}</span>
          <button type="button" className="quiet-button" disabled={exporting} onClick={() => void onExport()}>{exporting ? "导出中…" : "导出 CSV"}</button>
        </div>
      </div>
      <form className="queue-search" onSubmit={onSearch}>
        <input aria-label="搜索工单" value={keywordInput} onChange={(event) => setKeywordInput(event.target.value)} placeholder="搜索标题、描述、工单号、类别或处理人" maxLength={200} />
        <button type="submit" className="quiet-button">搜索</button>
        {keyword && <button type="button" className="quiet-button" onClick={() => { setKeyword(""); setKeywordInput(""); }}>清除搜索</button>}
      </form>
      <div className="queue-filters">
        <select aria-label="按状态筛选" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="">所有状态</option>{Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
        <select aria-label="按类别筛选" value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)}><option value="">所有类别</option>{["访问权限", "录制状态", "转写可用性", "账户/企业设置", "其他"].map((value) => <option key={value}>{value}</option>)}</select>
        <select aria-label="按优先级筛选" value={priorityFilter} onChange={(event) => setPriorityFilter(event.target.value)}><option value="">所有优先级</option><option value="normal">普通</option><option value="high">高</option><option value="urgent">紧急</option></select>
        <select aria-label="排序方式" value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="newest">最新创建</option>
          <option value="oldest">最早创建</option>
          <option value="priority">优先级最高优先</option>
          <option value="sla">SLA 到期时间优先</option>
        </select>
        <label className="ops-check"><input type="checkbox" checked={onlyOverdue} onChange={(event) => setOnlyOverdue(event.target.checked)} /> 仅看 SLA 超时</label>
      </div>
      {loading && <p className="queue-message">正在读取租户工单…</p>}
      {!loading && error && <p className="queue-message queue-error" role="alert">{error}</p>}
      {!loading && !error && tickets.filter((ticket) => !onlyOverdue || ticket.sla_breached).length === 0 && (
        <p className="queue-message">当前没有符合条件的工单。</p>
      )}
      {!loading && !error && tickets.filter((ticket) => !onlyOverdue || ticket.sla_breached).length > 0 && (
        <ul className="ticket-list">
          {tickets.filter((ticket) => !onlyOverdue || ticket.sla_breached).map((ticket) => (
            <li key={ticket.id}>
              <button className="ticket-row" onClick={() => onSelect(ticket)}>
                <span className="ticket-copy">
                  <strong>{ticket.title}</strong>
                  <span>{ticket.id} · {ticket.category ?? "其他"} · {ticket.priority === "urgent" ? "紧急" : ticket.priority === "high" ? "高优先级" : "普通优先级"}</span>
                  <span>{ticket.meeting_no ? `会议号 ${ticket.meeting_no}${ticket.meeting_subject ? ` · ${ticket.meeting_subject}` : ""}` : "未关联会议"}{ticket.assignee ? ` · 处理人 ${ticket.assignee}` : " · 未分派"}</span>
                </span>
                <span className="ticket-badges">
                  {ticket.sla_breached && <span className="sla-badge">SLA 超时</span>}
                  <span className={`ticket-status status-${ticket.status}`}>
                    {statusLabels[ticket.status] ?? ticket.status}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
