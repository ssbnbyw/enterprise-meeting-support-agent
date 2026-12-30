import { useEffect, useState } from "react";
import { compareEvaluationRuns, listEvaluationRuns, runEvaluation } from "../../shared/api/client";
import type { EvaluationRun } from "../../shared/api/types";

export function EvaluationPanel({ tenantId }: { tenantId: string }) {
  const [result, setResult] = useState<EvaluationRun | null>(null);
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [baselineId, setBaselineId] = useState("");
  const [comparison, setComparison] = useState<Awaited<ReturnType<typeof compareEvaluationRuns>> | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { listEvaluationRuns().then(setRuns).catch(() => setError("无法读取评测运行历史。")); }, []);
  async function run() {
    setError("");
    try {
      const next = await runEvaluation(tenantId);
      setResult(next);
      const history = await listEvaluationRuns();
      setRuns(history);
      if (history.length > 1) setBaselineId(history.find((item) => item.id !== next.id)?.id ?? "");
      setComparison(null);
    }
    catch { setError("评测运行失败，请检查后端服务与知识库初始化状态。"); }
  }
  async function compare() {
    if (!result || !baselineId) return;
    try { setComparison(await compareEvaluationRuns(result.id, baselineId)); setError(""); }
    catch { setError("评测基线比较失败。"); }
  }
  function exportCsv() {
    if (!result) return;
    const rows = result.report.per_case;
    const csv = [Object.keys(rows[0] ?? {}).join(","), ...rows.map((row) => Object.values(row).map((value) => JSON.stringify(value ?? "")).join(","))].join("\n");
    const link = document.createElement("a"); link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    link.download = `${result.dataset_version}-retrieval.csv`; link.click(); URL.revokeObjectURL(link.href);
  }
  function exportJson() {
    if (!result) return;
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }));
    link.download = `${result.dataset_version}-evaluation.json`; link.click(); URL.revokeObjectURL(link.href);
  }
  return <section className="chat-card"><p className="section-kicker">质量评测</p><h2>固定集检索评测</h2>
    <p>运行环境：合成案例、当前模型与确定性意图基线；未执行的质量门禁明确标记未测。</p>
    <div className="button-row"><button className="primary-button" onClick={run}>运行 60 条评测</button><button className="quiet-button" disabled={!result} onClick={exportCsv}>导出逐例 CSV</button><button className="quiet-button" disabled={!result} onClick={exportJson}>导出 JSON</button>
      <label>基线运行 <select value={baselineId} onChange={(event) => setBaselineId(event.target.value)}><option value="">选择运行</option>{runs.filter((item) => item.id !== result?.id).map((item) => <option key={item.id} value={item.id}>{item.dataset_version} · {item.created_at ?? item.run_at ?? item.id}</option>)}</select></label>
      <button className="quiet-button" disabled={!result || !baselineId} onClick={compare}>比较基线</button>
    </div>
    {runs.length > 0 && <p>历史运行：{runs.map((item) => `${item.dataset_version} ${item.created_at ?? item.run_at ?? item.id}`).join("；")}</p>}
    {error && <p className="run-error">{error}</p>}
    {result && <><p>数据集 {result.dataset_version} · {result.report.sample_count} 例 · {result.model_provider} · 运行于 {result.run_at} · Prompt {result.prompt_version}</p>
      <p>Recall@5：{result.report.retrieval_recall_at_5?.toFixed(3) ?? "未测"} · MRR@5：{result.report.mrr_at_5?.toFixed(3) ?? "未测"}</p>
      <p>Intent accuracy / macro-F1：{result.report.intent_accuracy?.toFixed(3) ?? "未测"} / {result.report.intent_macro_f1?.toFixed(3) ?? "未测"} · Abstention：{result.report.abstention_accuracy?.toFixed(3) ?? "未测"}</p>
      <p>Citation support：{result.report.citation_support_rate?.toFixed(3) ?? "未测"} · 字段精确率：{result.report.field_exact_rate?.toFixed(3) ?? "未测"}</p>
      <p>确认违规 / 重复创建 / 租户泄漏：{result.report.confirmation_gate_violations ?? "未测"} / {result.report.duplicate_creates ?? "未测"} / {result.report.tenant_leaks ?? "未测"} · 延迟 P50/P95：{result.report.latency_ms_p50?.toFixed(2) ?? "未测"}/{result.report.latency_ms_p95?.toFixed(2) ?? "未测"} ms</p>
      <p>未测：{result.report.unmeasured.join("、")}</p>
      {comparison && <p>基线差异：{Object.entries(comparison.metrics).map(([key, value]) => `${key} ${value.baseline?.toFixed(3) ?? "未测"} → ${value.current?.toFixed(3) ?? "未测"}（Δ ${value.delta?.toFixed(3) ?? "未测"}）`).join("；")}</p>}
      <div className="eval-cases">{result.report.per_case.map((row) => <article key={String(row.case_id)}>
        <strong>{String(row.case_id)}</strong> · {String(row.suite)} · 检索@5：{row.retrieval_hit === null ? "不适用" : row.retrieval_hit ? "通过" : "失败"}
        · 意图：{String(row.expected_intent ?? "—")} → {String(row.predicted_intent ?? "未测")}（{row.intent_correct === null ? "未测" : row.intent_correct ? "通过" : "失败"}）
        · 拒答：{row.abstained_correctly === null ? "不适用" : row.abstained_correctly ? "通过" : "失败"}
        · 引用：{row.citation_supported === null ? "未测" : row.citation_supported ? "通过" : "失败"}
        · 字段：{row.fields_valid === null ? "未测" : row.fields_valid ? "通过" : "失败"}
        · 门禁/重复/泄漏：{row.confirmation_gate_violation === null ? "未测" : row.confirmation_gate_violation ? "违规" : "通过"}/{row.duplicate_create === null ? "未测" : row.duplicate_create ? "重复" : "通过"}/{row.tenant_leak === null ? "未测" : row.tenant_leak ? "泄漏" : "通过"}
        · 延迟：{String(row.latency_ms)} ms
      </article>)}</div>
    </>}
  </section>;
}
