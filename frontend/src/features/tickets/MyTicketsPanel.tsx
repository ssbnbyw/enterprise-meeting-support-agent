import { useEffect, useState } from "react";
import { ApiError, listTickets } from "../../shared/api/client";
import type { Ticket } from "../../shared/api/types";
import { formatDateTime } from "../../shared/time";
import { TicketTrackingCard } from "./TicketTrackingCard";

const statusLabels: Record<Ticket["status"], string> = {
  open: "待处理", in_progress: "处理中", waiting_for_applicant: "等待补充",
  waiting_approval: "等待审批", resolved: "已解决", escalated: "已转交",
};

export function MyTicketsPanel({ tenantId, refreshKey }: { tenantId: string; refreshKey: number }) {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [selectedToken, setSelectedToken] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    listTickets(tenantId)
      .then((items) => { if (active) { setTickets(items); setError(""); } })
      .catch((reason: unknown) => { if (active) setError(reason instanceof ApiError ? reason.message : "无法加载我的工单。"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [tenantId, refreshKey]);

  return (
    <section className="queue-card" aria-labelledby="my-tickets-title">
      <div className="queue-heading">
        <div>
          <p className="section-kicker">我的工单</p>
          <h2 id="my-tickets-title">我提交的工单与进度</h2>
        </div>
        <span className="queue-count">{loading ? "加载中" : `${tickets.length} 条`}</span>
      </div>
      {error && <p className="queue-message queue-error" role="alert">{error}</p>}
      {!loading && !error && tickets.length === 0 && <p className="queue-message">还没有工单。回到「用户自助」描述问题，仍未解决时可以生成并确认工单。</p>}
      <ul className="ticket-list">
        {tickets.map((ticket) => (
          <li key={ticket.id}>
            <button className="ticket-row" onClick={() => setSelectedToken(ticket.tracking_token ?? "")}>
              <span className="ticket-copy">
                <strong>{ticket.title}</strong>
                <span>{ticket.id} · {ticket.category ?? "其他"} · {formatDateTime(ticket.created_at)}</span>
                <span>{ticket.assignee ? `处理人 ${ticket.assignee}` : "等待分派"}{ticket.sla_breached ? " · ⚠ 已超过期望处理时间" : ""}</span>
              </span>
              <span className={`ticket-status status-${ticket.status}`}>{statusLabels[ticket.status] ?? ticket.status}</span>
            </button>
          </li>
        ))}
      </ul>
      {selectedToken && <div className="my-ticket-tracking"><TicketTrackingCard token={selectedToken} onClear={() => setSelectedToken("")} /></div>}
    </section>
  );
}
