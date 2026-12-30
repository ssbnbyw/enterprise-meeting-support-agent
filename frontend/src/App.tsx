import { useState } from "react";
import { ChatPanel } from "./features/chat/ChatPanel";
import { ConversationContext } from "./features/tickets/ConversationContext";
import { InternalHandling } from "./features/tickets/InternalHandling";
import { EvaluationPanel } from "./features/evaluations/EvaluationPanel";
import { AgentRunPanel } from "./features/agent-runs/AgentRunPanel";
import { TicketQueue } from "./features/tickets/TicketQueue";
import type { Ticket } from "./shared/api/types";

export function App() {
  const [selectedTicket, setSelectedTicket] = useState<Ticket | null>(null);
  const [queueRefreshKey, setQueueRefreshKey] = useState(0);
  const [view, setView] = useState<"chat" | "support" | "evaluation">("chat");

  const handleTicketUpdated = (ticket: Ticket) => {
    setSelectedTicket(ticket);
    setQueueRefreshKey((key) => key + 1);
  };

  return (
    <main className="shell">
      <p className="eyebrow">独立模拟项目 · 企业会议 SaaS</p>
      <h1>会议自助支持</h1>
      <p className="intro">先根据有来源的知识排查问题；仍需人工处理时，确认工单草稿后交给支持团队。</p>
      <section className="status-card" aria-label="项目状态">
        <span className="status-dot" />
        <span>演示环境在线 · 本地数据库 · Mock 模型</span>
      </section>
      <nav className="view-switch" aria-label="产品界面">
        <button className={view === "chat" ? "active" : ""} onClick={() => setView("chat")}>用户自助</button>
        <button className={view === "support" ? "active" : ""} onClick={() => setView("support")}>支持工作台</button>
        <button className={view === "evaluation" ? "active" : ""} onClick={() => setView("evaluation")}>评测</button>
      </nav>
      {view === "chat" ? <ChatPanel tenantId="tenant-northstar" onTicketCreated={() => setQueueRefreshKey((key) => key + 1)} /> : view === "evaluation" ? <EvaluationPanel tenantId="tenant-northstar" /> : <>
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
          {selectedTicket.conversation_id && <ConversationContext tenantId="tenant-northstar" conversationId={selectedTicket.conversation_id} />}
          <InternalHandling tenantId="tenant-northstar" ticket={selectedTicket} onUpdated={handleTicketUpdated} />
          <AgentRunPanel
            tenantId="tenant-northstar"
            ticket={selectedTicket}
            onTicketUpdated={handleTicketUpdated}
          />
        </>
      )}
      </>}
    </main>
  );
}

