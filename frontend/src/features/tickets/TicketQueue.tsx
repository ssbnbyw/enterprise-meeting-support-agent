import { useEffect, useState } from "react";
import { ApiError, listTickets } from "../../shared/api/client";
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

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    listTickets(tenantId, { status: statusFilter, category: categoryFilter, priority: priorityFilter })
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
  }, [tenantId, refreshKey, statusFilter, categoryFilter, priorityFilter]);

  return (
    <section className="queue-card" aria-labelledby="queue-title">
      <div className="queue-heading">
        <div>
          <p className="section-kicker">支持队列</p>
          <h2 id="queue-title">近期工单</h2>
        </div>
        <span className="queue-count">{loading ? "加载中" : `${tickets.length} 条`}</span>
      </div>
      <div className="queue-filters">
        <select aria-label="按状态筛选" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="">所有状态</option>{Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
        <select aria-label="按类别筛选" value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)}><option value="">所有类别</option>{["访问权限", "录制状态", "转写可用性", "账户/企业设置", "其他"].map((value) => <option key={value}>{value}</option>)}</select>
        <select aria-label="按优先级筛选" value={priorityFilter} onChange={(event) => setPriorityFilter(event.target.value)}><option value="">所有优先级</option><option value="normal">普通</option><option value="high">高</option><option value="urgent">紧急</option></select>
      </div>
      {loading && <p className="queue-message">正在读取租户工单…</p>}
      {!loading && error && <p className="queue-message queue-error" role="alert">{error}</p>}
      {!loading && !error && tickets.length === 0 && (
        <p className="queue-message">当前没有待处理工单。</p>
      )}
      {!loading && !error && tickets.length > 0 && (
        <ul className="ticket-list">
          {tickets.map((ticket) => (
            <li key={ticket.id}>
              <button className="ticket-row" onClick={() => onSelect(ticket)}>
                <span className="ticket-copy">
                  <strong>{ticket.title}</strong>
                  <span>{ticket.id} · {ticket.category ?? "其他"} · {ticket.priority === "urgent" ? "紧急" : ticket.priority === "high" ? "高优先级" : "普通优先级"}</span>
                </span>
                <span className={`ticket-status status-${ticket.status}`}>
                  {statusLabels[ticket.status] ?? ticket.status}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
