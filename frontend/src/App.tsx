import { useEffect, useState } from "react";
import { ChatPanel } from "./features/chat/ChatPanel";
import { ConversationContext } from "./features/tickets/ConversationContext";
import { InternalHandling } from "./features/tickets/InternalHandling";
import { EvaluationPanel } from "./features/evaluations/EvaluationPanel";
import { AgentRunPanel } from "./features/agent-runs/AgentRunPanel";
import { KnowledgeGapPanel } from "./features/knowledge/KnowledgeGapPanel";
import { KnowledgeDocsPanel } from "./features/knowledge/KnowledgeDocsPanel";
import { TicketQueue } from "./features/tickets/TicketQueue";
import { TicketStatsPanel } from "./features/dashboard/TicketStatsPanel";
import { MyTicketsPanel } from "./features/tickets/MyTicketsPanel";
import { PublicTrackingPage } from "./features/public/PublicTrackingPage";
import { LoginPage } from "./features/auth/LoginPage";
import { OpsPanel } from "./features/ops/OpsPanel";
import { formatDateTime } from "./shared/time";
import { clearAuthToken, fetchMe, getAuthToken } from "./shared/api/client";
import type { AuthUser, Ticket } from "./shared/api/types";

const statusLabel = (status: Ticket["status"]) => ({
  open: "待处理", in_progress: "处理中", waiting_for_applicant: "等待补充",
  waiting_approval: "等待审批", resolved: "已解决", escalated: "已转交",
}[status] ?? status);

const roleLabels: Record<string, string> = {
  applicant: "申请人", support: "支持处理员", knowledge_admin: "知识管理员", admin: "管理员",
};

type Tab = "chat" | "my-tickets" | "support" | "gaps" | "docs" | "evaluation" | "ops";

export function App() {
  const publicMatch = window.location.pathname.match(/^\/track\/(.+)$/);
  const publicToken = publicMatch ? decodeURIComponent(publicMatch[1]) : "";
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authChecking, setAuthChecking] = useState(Boolean(!publicToken && getAuthToken()));
  const [selectedTicket, setSelectedTicket] = useState<Ticket | null>(null);
  const [queueRefreshKey, setQueueRefreshKey] = useState(0);
  const [view, setView] = useState<Tab>("chat");

  useEffect(() => {
    if (publicToken || !getAuthToken()) return;
    fetchMe()
      .then((me) => {
        setUser(me);
        setView(defaultTabFor(me));
      })
      .catch(() => { clearAuthToken(); setUser(null); })
      .finally(() => setAuthChecking(false));
  }, [publicToken]);

  function handleLoggedIn(nextUser: AuthUser) {
    setUser(nextUser);
    setSelectedTicket(null);
    setView(defaultTabFor(nextUser));
  }

  function logout() {
    clearAuthToken();
    setUser(null);
    setSelectedTicket(null);
  }

  if (publicToken) return <PublicTrackingPage token={publicToken} />;
  if (authChecking) return <main className="shell"><p className="queue-message">正在校验登录状态…</p></main>;
  if (!user) return <LoginPage onLoggedIn={handleLoggedIn} />;

  const isApplicant = user.role === "applicant";
  const canSupport = user.role === "support" || user.role === "admin";
  const canKnowledge = user.role === "knowledge_admin" || user.role === "admin";
  const tabs: Array<{ id: Tab; label: string }> = [];
  if (isApplicant) tabs.push({ id: "chat", label: "用户自助" }, { id: "my-tickets", label: "我的工单" });
  if (canSupport) tabs.push({ id: "support", label: "支持工作台" }, { id: "gaps", label: "知识缺口" }, { id: "ops", label: "链路与通知" });
  if (canKnowledge) {
    if (!canSupport) tabs.push({ id: "gaps", label: "知识缺口" });
    tabs.push({ id: "docs", label: "知识库" }, { id: "evaluation", label: "评测" });
  }
  const activeTab: Tab = tabs.some((tab) => tab.id === view) ? view : tabs[0]?.id ?? "chat";
  const tenantId = user.tenant_id;

  const handleTicketUpdated = (ticket: Ticket) => {
    setSelectedTicket(ticket);
    setQueueRefreshKey((key) => key + 1);
  };

  return (
    <main className="shell">
      <p className="eyebrow">企业会议 SaaS · 自助支持与工单工作台</p>
      <h1>{isApplicant ? "会议自助支持" : "支持工作台"}</h1>
      <p className="intro">
        {isApplicant
          ? "先根据有来源的知识排查问题；仍需人工处理时，确认工单草稿后交给支持团队，并随时查看进度与回复。"
          : "接手工单、查看用户完整对话与知识依据、运行诊断并按 SLA 跟进，直到问题解决与用户评价；可在「链路与通知」查看全链路 trace 与通知投递状态。"}
      </p>
      <section className="user-bar" aria-label="当前登录用户">
        <div>
          <strong>{user.display_name}</strong>
          <span>{roleLabels[user.role] ?? user.role} · {user.email} · 租户 {tenantId}</span>
        </div>
        <div className="button-row">
          <span className="status-dot" />
          <span className="user-bar-note">已登录</span>
          <button type="button" className="quiet-button" onClick={logout}>退出登录</button>
        </div>
      </section>
      <nav className="view-switch" aria-label="产品界面">
        {tabs.map((tab) => (
          <button key={tab.id} className={activeTab === tab.id ? "active" : ""} onClick={() => setView(tab.id)}>{tab.label}</button>
        ))}
      </nav>

      {activeTab === "chat" && <ChatPanel tenantId={tenantId} onTicketCreated={() => setQueueRefreshKey((key) => key + 1)} />}
      {activeTab === "my-tickets" && <MyTicketsPanel tenantId={tenantId} refreshKey={queueRefreshKey} />}
      {activeTab === "docs" && <KnowledgeDocsPanel />}
      {activeTab === "evaluation" && <EvaluationPanel tenantId={tenantId} />}
      {activeTab === "ops" && <OpsPanel tenantId={tenantId} />}
      {activeTab === "gaps" && <KnowledgeGapPanel tenantId={tenantId} refreshKey={queueRefreshKey} />}
      {activeTab === "support" && (
        <>
          <TicketStatsPanel tenantId={tenantId} refreshKey={queueRefreshKey} />
          <TicketQueue tenantId={tenantId} refreshKey={queueRefreshKey} onSelect={setSelectedTicket} />
          {selectedTicket && (
            <>
              <section className="selected-ticket" aria-live="polite">
                <p className="section-kicker">已选工单</p>
                <strong>{selectedTicket.title}</strong>
                <dl className="ticket-meta">
                  <div><dt>工单号</dt><dd>{selectedTicket.id}</dd></div>
                  <div><dt>状态</dt><dd>{statusLabel(selectedTicket.status)}</dd></div>
                  <div><dt>类别</dt><dd>{selectedTicket.category ?? "其他"}</dd></div>
                  <div><dt>紧急程度</dt><dd>{selectedTicket.priority === "urgent" ? "紧急" : selectedTicket.priority === "high" ? "高" : "普通"}</dd></div>
                  <div><dt>会议号</dt><dd>{selectedTicket.meeting_no ? selectedTicket.meeting_no : "未关联会议"}</dd></div>
                  <div><dt>会议主题</dt><dd>{selectedTicket.meeting_subject ?? "—"}</dd></div>
                  <div><dt>处理人</dt><dd>{selectedTicket.assignee ?? "未分派"}</dd></div>
                  <div><dt>SLA</dt><dd>{selectedTicket.sla_due_at ? `${formatDateTime(selectedTicket.sla_due_at)}${selectedTicket.sla_breached ? "（已超时）" : ""}` : "—"}</dd></div>
                </dl>
                <p>{selectedTicket.description}</p>
              </section>
              {selectedTicket.conversation_id && <ConversationContext tenantId={tenantId} conversationId={selectedTicket.conversation_id} />}
              <InternalHandling tenantId={tenantId} ticket={selectedTicket} onUpdated={handleTicketUpdated} />
              <AgentRunPanel tenantId={tenantId} ticket={selectedTicket} onTicketUpdated={handleTicketUpdated} />
            </>
          )}
        </>
      )}
    </main>
  );
}

function defaultTabFor(user: AuthUser): Tab {
  if (user.role === "applicant") return "chat";
  if (user.role === "knowledge_admin") return "gaps";
  return "support";
}
