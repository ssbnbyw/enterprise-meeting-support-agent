import { useState } from "react";
import { AgentRunPanel } from "./features/agent-runs/AgentRunPanel";
import { TicketQueue } from "./features/tickets/TicketQueue";
import type { Ticket } from "./shared/api/types";

export function App() {
  const [selectedTicket, setSelectedTicket] = useState<Ticket | null>(null);
  const [queueRefreshKey, setQueueRefreshKey] = useState(0);

  const handleTicketUpdated = (ticket: Ticket) => {
    setSelectedTicket(ticket);
    setQueueRefreshKey((key) => key + 1);
  };

  return (
    <main className="shell">
      <p className="eyebrow">独立模拟项目 · 企业会议 SaaS</p>
      <h1>会议支持工单工作台</h1>
      <p className="intro">从工单受理开始，核对会议和录制上下文，检索规则证据，再追问、审批或整理回复建议。</p>
      <section className="status-card" aria-label="项目状态">
        <span className="status-dot" />
        <span>演示环境在线 · 本地数据库 · Mock 模型</span>
      </section>
      <TicketQueue
        tenantId="tenant-northstar"
        refreshKey={queueRefreshKey}
        onSelect={setSelectedTicket}
      />
      {selectedTicket && (
        <>
          <section className="selected-ticket" aria-live="polite">
            <p className="section-kicker">已选工单</p>
            <strong>{selectedTicket.title}</strong>
            <p>{selectedTicket.description}</p>
          </section>
          <AgentRunPanel
            tenantId="tenant-northstar"
            ticket={selectedTicket}
            onTicketUpdated={handleTicketUpdated}
          />
        </>
      )}
    </main>
  );
}

