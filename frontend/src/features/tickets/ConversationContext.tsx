import { useEffect, useState } from "react";
import { getConversation } from "../../shared/api/client";
import type { Conversation } from "../../shared/api/types";

export function ConversationContext({ tenantId, conversationId }: { tenantId: string; conversationId: string }) {
  const [conversation, setConversation] = useState<Conversation | null>(null);
  useEffect(() => { getConversation(tenantId, conversationId).then(setConversation).catch(() => setConversation(null)); }, [tenantId, conversationId]);
  return <section className="conversation-context"><p className="section-kicker">用户对话上下文</p>
    {!conversation ? <p>读取原始对话中…</p> : conversation.messages.map((message) =>
      <article key={message.id} className="context-message"><strong>{message.role === "user" ? "用户" : "Agent"}</strong><p>{message.content}</p>
        {message.citations.map((citation, index) => <a key={`${citation.document_id}-${index}`} href={citation.source_url} target="_blank" rel="noreferrer">{citation.title}（{citation.source_version}）</a>)}
      </article>)}</section>;
}
