import { useEffect, useRef, useState } from "react";
import { compareEvaluationRuns, fetchEvaluationReportHtml, listEvaluationRuns, runEvaluation } from "../../shared/api/client";
import type { EvaluationRun } from "../../shared/api/types";
import { formatDateTime } from "../../shared/time";

export function EvaluationPanel({ tenantId }: { tenantId: string }) {
  const [result, setResult] = useState<EvaluationRun | null>(null);
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [baselineId, setBaselineId] = useState("");
  const [comparison, setComparison] = useState<Awaited<ReturnType<typeof compareEvaluationRuns>> | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const [reportRunId, setReportRunId] = useState<string | null>(null);
  const [reportBaselineId, setReportBaselineId] = useState("");
  const [reportHtml, setReportHtml] = useState("");
  const [reportLoading, setReportLoading] = useState(false);
  const reportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => { listEvaluationRuns().then(setRuns).catch(() => setError("无法读取评测运行历史。")); }, []);
  useEffect(() => {
    if (reportRunId) reportRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [reportRunId]);
  useEffect(() => {
    if (!reportRunId) { setReportHtml(""); return; }
    let active = true;
    setReportLoading(true);
    fetchEvaluationReportHtml(reportRunId, { baselineId: reportBaselineId || undefined })
      .then((html) => { if (active) { setReportHtml(html); setError(""); } })
      .catch(() => { if (active) setError("HTML 评测报告加载失败。"); })
      .finally(() => { if (active) setReportLoading(false); });
    return () => { active = false; };
  }, [reportRunId, reportBaselineId]);

  async function run() {
    setError(""); setRunning(true);
    try {
      const next = await runEvaluation(tenantId);
      setResult(next);
      setReportRunId(next.id);
      setReportBaselineId("");
      const history = await listEvaluationRuns();
      setRuns(history);
      if (history.length > 1) setBaselineId(history.find((item) => item.id !== next.id)?.id ?? "");
      setComparison(null);
    }
    catch { setError("评测运行失败，请检查后端服务与知识库初始化状态。"); }
    finally { setRunning(false); }
  }
  async function compare() {
    if (!result || !baselineId) return;
    try {
      setComparison(await compareEvaluationRuns(result.id, baselineId));
      setReportBaselineId(baselineId);
      setError("");
    }
    catch { setError("评测基线比较失败。"); }
  }
  function exportCsv() {
    if (!result) return;
    const rows = result.report.per_case;
    const csv = [Object.keys(rows[0] ?? {}).join(","), ...rows.map((row) => Object.values(row).map((value) => JSON.stringify(value ?? "")).join(","))].join("\n");
    downloadBlob(csv, "text/csv", `${result.dataset_version}-retrieval.csv`);
  }
  function exportJson() {
    if (!result) return;
    downloadBlob(JSON.stringify(result, null, 2), "application/json", `${result.dataset_version}-evaluation.json`);
  }
  function openReport() {
    if (!reportHtml) return;
    const url = URL.createObjectURL(new Blob([reportHtml], { type: "text/html" }));
    window.open(url, "_blank", "noreferrer");
  }
  function downloadReport() {
    if (!reportHtml) return;
    downloadBlob(reportHtml, "text/html", `evaluation-report-${reportRunId}.html`);
  }

  return <section className="chat-card"><p className="section-kicker">质量评测</p><h2>端到端场景评测</h2>
    <p>131 条固定场景经真实 API 路径执行：64 篇 Wiki 知识问答与版本过滤、独立改写集、PR 校准拒答（含 24 条 Hugging Face 领域外客服话语）、多轮上下文、草稿字段、确认门禁与幂等、租户/审批隔离、认证/RBAC、用户进度页与 CSAT 闭环、通知入队与全链路 trace 覆盖。未测项（真实模型基线、线上流量、浏览器 E2E、PostgreSQL 部署）在报告中单列。</p>
    <p>指标口径：知识类 ≥0.90，检索类 Recall@5 ≥0.85 / MRR@5 ≥0.70，引用精确率 ≥0.90，过度拒答率与 LLM 回退率 ≤0.10，认证/RBAC 与追踪覆盖率 ≥0.95，确认门禁违规 / 重复创建 / 租户泄漏必须为 0。</p>
    <div className="button-row eval-actions">
      <button className="primary-button" aria-busy={running} disabled={running} onClick={run}>{running ? "正在运行 131 条端到端评测…" : "运行 131 条端到端评测"}</button>
      <button className="quiet-button" disabled={!result} onClick={exportCsv}>导出逐例 CSV</button>
      <button className="quiet-button" disabled={!result} onClick={exportJson}>导出 JSON</button>
      <label className="eval-baseline">基线运行 <select value={baselineId} onChange={(event) => setBaselineId(event.target.value)}>
        <option value="">选择运行</option>
        {runs.filter((item) => item.id !== result?.id).map((item) => <option key={item.id} value={item.id}>{item.dataset_version} · {formatDateTime(item.created_at ?? item.run_at)}</option>)}
      </select></label>
      <button className="quiet-button" disabled={!result || !baselineId} onClick={compare}>比较基线</button>
    </div>
    {runs.length > 0 && <div className="eval-history"><span>历史运行：</span>{runs.map((item) => <button key={item.id} type="button" className={`history-link ${reportRunId === item.id ? "active" : ""}`} onClick={() => { setReportRunId(item.id); setReportBaselineId(""); }}>{item.dataset_version} · {formatDateTime(item.created_at ?? item.run_at)}</button>)}</div>}
    {error && <p className="run-error" role="alert">{error}</p>}
    {result && <>
      <p className="eval-meta">最近运行：数据集 {result.dataset_version} · {result.report.sample_count} 例 · {result.model_provider} · {formatDateTime(result.run_at)} · Prompt {result.prompt_version}</p>
      <div className="eval-metric-grid">
        {([
          ["任务成功率", result.report.task_success_rate],
          ["回答正确率", result.report.answer_accuracy],
          ["引用支持率", result.report.citation_support_rate],
          ["引用精确率", result.report.citation_precision],
          ["拒答准确率", result.report.abstention_accuracy],
          ["检索 Recall@5", result.report.retrieval_recall_at_5],
          ["MRR@5", result.report.mrr_at_5],
          ["认证/RBAC", result.report.auth_rbac_accuracy],
          ["追踪覆盖率", result.report.trace_coverage_rate],
          ["通知入队率", result.report.notification_enqueue_rate],
        ] as Array<[string, number | null | undefined]>).map(([label, value]) => (
          <div key={label} className="eval-metric"><span>{label}</span><strong>{typeof value === "number" ? `${(value * 100).toFixed(1)}%` : "未测"}</strong></div>
        ))}
      </div>
    </>}
    {comparison && <p className="eval-meta">基线差异：{Object.entries(comparison.metrics).map(([key, value]) => `${key} ${value.baseline?.toFixed(3) ?? "未测"} → ${value.current?.toFixed(3) ?? "未测"}（Δ ${value.delta?.toFixed(3) ?? "未测"}）`).join("；")}</p>}
    {reportRunId && <div className="report-frame-card" ref={reportRef}>
      <div className="report-frame-bar">
        <div><strong>HTML 评测报告</strong><span>已在下方生成，可直接阅读、筛选逐例明细或在新窗口打开</span></div>
        <div className="button-row">
          <button className="primary-button" type="button" disabled={!reportHtml} onClick={openReport}>新窗口打开</button>
          <button className="quiet-button" type="button" disabled={!reportHtml} onClick={downloadReport}>下载 HTML</button>
        </div>
      </div>
      {reportLoading ? <p className="queue-message">正在加载报告…</p> : <iframe className="report-frame" title="HTML 评测报告" srcDoc={reportHtml} />}
    </div>}
  </section>;
}

function downloadBlob(content: string, mime: string, filename: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([content], { type: mime }));
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}
