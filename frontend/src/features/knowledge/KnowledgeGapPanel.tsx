import { useEffect, useState } from "react";
import { listKnowledgeGaps, updateKnowledgeGap } from "../../shared/api/client";
import type { KnowledgeGap } from "../../shared/api/types";
import { formatDateTime } from "../../shared/time";

export function KnowledgeGapPanel({ tenantId, refreshKey }: { tenantId: string; refreshKey: number }) {
  const [gaps, setGaps] = useState<KnowledgeGap[]>([]);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState("");

  async function load() {
    try {
      setGaps(await listKnowledgeGaps(tenantId));
      setError("");
    } catch {
      setError("无法读取知识缺口列表。");
    }
  }

  useEffect(() => { void load(); }, [tenantId, refreshKey]);

  async function toggle(gap: KnowledgeGap) {
    setBusyId(gap.id);
    try {
      await updateKnowledgeGap(tenantId, gap.id, !gap.addressed, gap.addressed ? undefined : "已在知识库复核并补充");
      await load();
    } catch {
      setError("更新知识缺口状态失败，请重试。");
    } finally {
      setBusyId("");
    }
  }

  return (
    <section className="gap-panel" aria-labelledby="gap-title">
      <div className="queue-heading">
        <div>
          <p className="section-kicker">知识维护</p>
          <h2 id="gap-title">用户反馈「没解决」的会话</h2>
        </div>
        <span className="queue-count">{gaps.filter((gap) => !gap.addressed).length} 条待处理</span>
      </div>
      {error && <p className="run-error" role="alert">{error}</p>}
      {gaps.length === 0 && !error && <p className="queue-message">暂无知识缺口反馈。</p>}
      {gaps.length > 0 && (
        <ul className="gap-list">
          {gaps.map((gap) => (
            <li key={gap.id} className={gap.addressed ? "gap-item gap-addressed" : "gap-item"}>
              <div className="gap-copy">
                <span className="gap-meta">
                  {gap.addressed ? "已处理" : "待处理"} · {formatDateTime(gap.created_at)}
                  {gap.note ? ` · 用户备注：${gap.note}` : ""}
                </span>
                <p>{gap.messages.slice(-2).join(" / ") || "（无消息）"}</p>
                {gap.addressed && gap.addressed_note && <small>处理说明：{gap.addressed_note}</small>}
              </div>
              <button type="button" className="quiet-button" disabled={busyId === gap.id} onClick={() => toggle(gap)}>
                {gap.addressed ? "重新打开" : "标记已处理"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
