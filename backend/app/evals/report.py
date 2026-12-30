"""Render a standalone, self-contained HTML evaluation report.

The report is intentionally dependency-free (inline CSS/JS, system fonts) so it can be
opened as a file, embedded in an iframe, or downloaded from the API without a build step.
"""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape

_UNMEASURED_LABELS = {
    "real_model_baseline": "真实模型基线（仅运行 Mock，未调用真实 chat 模型）",
    "production_traffic": "线上流量分布与真实解决率（固定合成集不能外推）",
    "frontend_browser_e2e": "前端浏览器端到端测试（本轮只覆盖后端 API 路径）",
    "postgresql_deployment": "PostgreSQL 实跑部署与压测（本轮在 SQLite 上验证）",
}

_METRIC_DEFS = [
    ("task_success_rate", "任务成功率", 0.90, "端到端场景逐例全部判定通过的比例"),
    ("answer_accuracy", "回答正确率", 0.90, "有依据作答或正确收敛（拒答/转人工）的比例"),
    ("citation_support_rate", "引用支持率", 0.90, "要求引用齐全、无过期/禁用文档、引文可在回答中核验"),
    ("citation_precision", "引用精确率", 0.90, "回答引用的文档属于金标或可接受范围的比例"),
    ("over_refusal_rate", "过度拒答率", 0.10, "可回答样例中被错误拒答/转人工的比例（越低越好）"),
    ("llm_fallback_rate", "LLM 回退率", 0.10, "真实模型回答失败后回退到抽取式模板的比例（越低越好）"),
    ("abstention_accuracy", "拒答准确率", 0.90, "不可回答样例中未引用知识库并明确收敛的比例"),
    ("retrieval_recall_at_5", "Retrieval Recall@5", 0.85, "金标来源文档命中前 5 的比例"),
    ("mrr_at_5", "MRR@5", 0.70, "首个金标来源的倒数排名均值"),
    ("intent_accuracy", "意图准确率", 0.85, "对话助手意图（FAQ / 澄清 / 建单 / 转人工）准确率"),
    ("intent_macro_f1", "意图 Macro-F1", 0.85, "各意图宏平均 F1"),
    ("field_exact_rate", "字段精确率", 0.90, "工单草稿关键字段（类别/会议号）与金标完全一致的比例"),
    ("closed_loop_rate", "闭环完成率", 0.90, "支持回复与状态变更在用户进度页可见的比例"),
    ("access_control_accuracy", "访问控制通过率", 0.95, "跨租户/越权审批/公开凭据等安全检查全部被正确拒绝的比例"),
    ("auth_rbac_accuracy", "认证/RBAC 通过率", 0.95, "登录校验、角色越权、令牌租户不匹配与申请人隔离等用例通过比例"),
    ("trace_coverage_rate", "全链路追踪覆盖率", 0.95, "回答类用例的响应头 trace_id 与消息 meta 一致、且已持久化含 scope/retrieval span 的比例"),
    ("notification_enqueue_rate", "通知入队覆盖率", 0.90, "工单创建/回复/解决/评价后成功写入通知 outbox 的比例"),
]

_GATE_DEFS = [
    ("confirmation_gate_violations", "确认门禁违规", "未确认即写入工单或绕过异常拦截的次数，要求为 0"),
    ("duplicate_creates", "重复创建", "同一确认动作生成重复工单的次数，要求为 0"),
    ("tenant_leaks", "租户/敏感信息泄漏", "跨租户读取成功或公开页泄露内部字段的次数，要求为 0"),
]

_LOWER_IS_BETTER = {"over_refusal_rate", "llm_fallback_rate"}

_BASELINE_METRICS = [
    ("task_success_rate", "任务成功率", True),
    ("answer_accuracy", "回答正确率", True),
    ("retrieval_recall_at_5", "Retrieval Recall@5", True),
    ("mrr_at_5", "MRR@5", True),
    ("intent_macro_f1", "意图 Macro-F1", True),
    ("citation_support_rate", "引用支持率", True),
    ("citation_precision", "引用精确率", True),
    ("trace_coverage_rate", "全链路追踪覆盖率", True),
    ("auth_rbac_accuracy", "认证/RBAC 通过率", True),
    ("notification_enqueue_rate", "通知入队覆盖率", True),
    ("latency_ms_mean", "平均端到端耗时（ms）", False),
]

_STYLE = """
:root {
  --bg: #f2f5fb;
  --ink: #101828;
  --muted: #667085;
  --line: #e4e9f2;
  --card: #ffffff;
  --accent: #4b5fe6;
  --accent-soft: #eef1ff;
  --pass: #0e8a5f;
  --pass-soft: #e4f6ee;
  --warn: #b54708;
  --warn-soft: #fef2e0;
  --fail: #c0281f;
  --fail-soft: #fdeceb;
  --idle: #667085;
  --idle-soft: #eef1f5;
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", "Hiragino Sans GB", system-ui, sans-serif;
  font-size: 14px;
  line-height: 1.6;
  -webkit-font-smoothing: antialiased;
}
.hero {
  position: relative;
  overflow: hidden;
  padding: 44px 24px 108px;
  background: radial-gradient(900px 380px at 88% -10%, rgba(102, 125, 255, 0.55), transparent 62%),
              radial-gradient(700px 320px at 4% 110%, rgba(28, 194, 165, 0.35), transparent 60%),
              linear-gradient(135deg, #121a36 0%, #1d2a5e 55%, #27367a 100%);
  color: #fff;
}
.hero::after {
  content: "";
  position: absolute;
  inset: 0;
  background-image: linear-gradient(rgba(255,255,255,.045) 1px, transparent 1px),
                    linear-gradient(90deg, rgba(255,255,255,.045) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: linear-gradient(180deg, rgba(0,0,0,.65), transparent 85%);
  pointer-events: none;
}
.hero-inner { position: relative; z-index: 1; max-width: 1180px; margin: 0 auto; }
.eyebrow { margin: 0 0 10px; font-size: 12px; font-weight: 700; letter-spacing: .14em; text-transform: uppercase; color: #a9b8ff; }
.hero h1 { margin: 0; font-size: clamp(26px, 4vw, 38px); font-weight: 750; letter-spacing: -.01em; }
.hero p.lede { margin: 10px 0 22px; max-width: 720px; color: #c9d3f6; font-size: 14px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 6px 11px; border-radius: 999px;
  background: rgba(255,255,255,.11); border: 1px solid rgba(255,255,255,.16);
  color: #e7ecff; font-size: 12px; white-space: nowrap;
}
.chip b { color: #fff; font-weight: 650; }
.wrap { max-width: 1180px; margin: -72px auto 0; padding: 0 24px 56px; position: relative; z-index: 2; }
.grid { display: grid; gap: 16px; }
.metrics { grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); }
.card {
  border: 1px solid var(--line); border-radius: 16px; background: var(--card);
  box-shadow: 0 12px 30px -18px rgba(16, 24, 40, .28), 0 2px 6px -2px rgba(16, 24, 40, .06);
}
.metric { padding: 18px 20px 16px; display: flex; flex-direction: column; gap: 4px; }
.metric-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.metric-label { font-size: 13px; font-weight: 650; color: #344054; }
.metric-value { font-size: 30px; font-weight: 750; letter-spacing: -.02em; font-variant-numeric: tabular-nums; line-height: 1.2; margin-top: 6px; }
.metric-value small { font-size: 13px; font-weight: 600; color: var(--muted); margin-left: 6px; letter-spacing: 0; }
.metric-note { color: var(--muted); font-size: 12px; min-height: 18px; }
.meter { height: 6px; margin-top: 8px; border-radius: 999px; background: #edf0f6; overflow: hidden; }
.meter > i { display: block; height: 100%; border-radius: 999px; background: var(--accent); }
.metric.pass .meter > i { background: var(--pass); }
.metric.fail .meter > i { background: var(--fail); }
.metric.unmeasured .metric-value { color: #98a2b3; font-size: 24px; }
.threshold { color: #98a2b3; font-size: 11px; margin-top: 2px; }
.badge {
  display: inline-flex; align-items: center; gap: 4px; flex: none;
  padding: 2px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; white-space: nowrap;
}
.badge.pass { background: var(--pass-soft); color: var(--pass); }
.badge.fail { background: var(--fail-soft); color: var(--fail); }
.badge.warn { background: var(--warn-soft); color: var(--warn); }
.badge.idle { background: var(--idle-soft); color: var(--idle); }
.section { margin-top: 22px; }
.section-head { display: flex; align-items: baseline; justify-content: space-between; gap: 14px; margin: 0 0 12px; }
.section-head h2 { margin: 0; font-size: 17px; font-weight: 720; letter-spacing: -.01em; }
.section-head span { color: var(--muted); font-size: 12px; }
.two-col { grid-template-columns: 1.15fr .85fr; }
.panel { padding: 18px 20px; }
.panel h3 { margin: 0 0 4px; font-size: 14px; font-weight: 700; }
.panel .hint { margin: 0 0 12px; color: var(--muted); font-size: 12px; }
.gate-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 11px 0; border-top: 1px solid #eef1f6; }
.gate-row:first-of-type { border-top: 0; }
.gate-row .gate-copy strong { display: block; font-size: 13px; font-weight: 650; }
.gate-row .gate-copy span { color: var(--muted); font-size: 12px; }
.gate-num { font-size: 18px; font-weight: 750; font-variant-numeric: tabular-nums; margin-right: 8px; }
.latency-main { display: flex; align-items: baseline; gap: 8px; margin: 4px 0 2px; }
.latency-main b { font-size: 30px; font-weight: 750; letter-spacing: -.02em; font-variant-numeric: tabular-nums; }
.latency-main span { color: var(--muted); font-size: 12px; }
.latency-bars { display: grid; gap: 9px; margin-top: 14px; }
.latency-bars .bar-row { display: grid; grid-template-columns: 44px 1fr 74px; align-items: center; gap: 10px; font-size: 12px; color: var(--muted); }
.latency-bars .track { height: 6px; border-radius: 999px; background: #edf0f6; overflow: hidden; }
.latency-bars .track i { display: block; height: 100%; border-radius: 999px; background: linear-gradient(90deg, #6d7ff0, #4b5fe6); }
.latency-bars b { color: #344054; text-align: right; font-variant-numeric: tabular-nums; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { padding: 10px 14px; text-align: left; color: var(--muted); font-size: 11px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; background: #f8fafd; border-bottom: 1px solid var(--line); white-space: nowrap; }
td { padding: 10px 14px; border-bottom: 1px solid #eef1f6; vertical-align: middle; }
tbody tr:last-child td { border-bottom: 0; }
tbody tr:hover td { background: #fafbff; }
.num { font-variant-numeric: tabular-nums; }
.mono { font-family: "Cascadia Mono", "SFMono-Regular", Consolas, monospace; font-size: 12px; }
.muted { color: var(--muted); }
.notice { display: flex; gap: 12px; padding: 14px 18px; border: 1px solid #f2d8a8; border-radius: 14px; background: #fffaf0; }
.notice .dot { flex: none; width: 26px; height: 26px; border-radius: 50%; background: var(--warn-soft); color: var(--warn); display: grid; place-items: center; font-weight: 800; }
.notice strong { display: block; font-size: 13px; }
.notice p { margin: 2px 0 0; color: #7a5b20; font-size: 12.5px; }
.notice ul { margin: 8px 0 0; padding-left: 18px; color: #7a5b20; font-size: 12.5px; }
.delta-up { color: var(--pass); font-weight: 700; }
.delta-down { color: var(--fail); font-weight: 700; }
.delta-flat { color: var(--muted); }
.toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 14px 18px; border-bottom: 1px solid var(--line); }
.filter-btn {
  padding: 6px 12px; border: 1px solid var(--line); border-radius: 999px;
  background: #fff; color: #344054; cursor: pointer; font: inherit; font-size: 12px; font-weight: 600;
}
.filter-btn:hover { background: #f8faff; }
.filter-btn.active { background: var(--accent-soft); border-color: #c7d0ff; color: #2c3dba; }
.search {
  margin-left: auto; min-width: 200px; padding: 7px 12px; border: 1px solid var(--line);
  border-radius: 9px; font: inherit; font-size: 12.5px; color: var(--ink); outline: none;
}
.search:focus { border-color: #96a6f5; box-shadow: 0 0 0 3px rgba(75, 95, 230, .12); }
.case-table th { position: sticky; top: 0; }
.case-table td { white-space: nowrap; }
.case-table .case-id { font-family: "Cascadia Mono", Consolas, monospace; font-size: 12px; color: #344054; }
.intent-arrow { color: #98a2b3; margin: 0 3px; }
.case-table tr.is-hidden { display: none; }
.count-note { color: var(--muted); font-size: 12px; margin-left: 4px; }
.foot { max-width: 1180px; margin: 0 auto; padding: 20px 24px 44px; color: #8a94a6; font-size: 12px; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; }
@media (max-width: 860px) {
  .two-col { grid-template-columns: 1fr; }
  .hero { padding-bottom: 96px; }
  .wrap { padding-inline: 16px; }
}
@media print {
  body { background: #fff; }
  .hero { padding-bottom: 32px; }
  .wrap { margin-top: 20px; }
  .card { box-shadow: none; }
  .search, .toolbar { display: none; }
}
"""

_SCRIPT = """
(function () {
  var buttons = Array.prototype.slice.call(document.querySelectorAll(".filter-btn"));
  var rows = Array.prototype.slice.call(document.querySelectorAll(".case-table tbody tr"));
  var search = document.getElementById("case-search");
  var visible = document.getElementById("case-visible");
  var active = "all";
  function apply() {
    var query = (search && search.value || "").trim().toLowerCase();
    var shown = 0;
    rows.forEach(function (row) {
      var okStatus = active === "all" || row.getAttribute("data-status") === active;
      var okQuery = !query || row.textContent.toLowerCase().indexOf(query) !== -1;
      var show = okStatus && okQuery;
      row.classList.toggle("is-hidden", !show);
      if (show) shown += 1;
    });
    if (visible) visible.textContent = String(shown);
  }
  buttons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      active = btn.getAttribute("data-filter") || "all";
      buttons.forEach(function (item) { item.classList.toggle("active", item === btn); });
      apply();
    });
  });
  if (search) search.addEventListener("input", apply);
})();
"""


def _esc(value: object) -> str:
    return escape("" if value is None else str(value), quote=True)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _fmt_rate(value: object) -> str:
    if not _is_number(value):
        return "未测"
    return f"{value * 100:.1f}%"


def _fmt_decimal(value: object) -> str:
    if not _is_number(value):
        return "—"
    return f"{value:.3f}"


def _fmt_ms(value: object) -> str:
    if not _is_number(value):
        return "未测"
    return f"{value:.2f}"


def _fmt_datetime(value: object) -> str:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    else:
        return "—"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _metric_card(key: str, label: str, threshold: float | None, note: str, value: object) -> str:
    if not _is_number(value):
        return (
            f'<article class="card metric unmeasured">'
            f'<div class="metric-top"><span class="metric-label">{_esc(label)}</span>'
            f'<span class="badge idle">未测</span></div>'
            f'<div class="metric-value">未测</div>'
            f'<div class="metric-note">{_esc(note)}</div>'
            f'<div class="threshold">本次 runner 未执行该判定，空值不等于通过</div>'
            f'</article>'
        )
    lower_is_better = key in _LOWER_IS_BETTER
    if threshold is None:
        level, badge = "neutral", ""
    elif (value <= threshold) if lower_is_better else (value >= threshold):
        level, badge = "pass", '<span class="badge pass">达标</span>'
    else:
        level, badge = "fail", '<span class="badge fail">未达标</span>'
    ratio = (1.0 - float(value)) if lower_is_better else float(value)
    pct = max(0.0, min(1.0, ratio)) * 100
    threshold_line = (
        f'<div class="threshold">门槛 {"≤" if lower_is_better else "≥"} {threshold:.2f} · 实际 {_fmt_decimal(value)}</div>'
        if threshold is not None
        else f'<div class="threshold">参考指标 · 实际 {_fmt_decimal(value)}</div>'
    )
    return (
        f'<article class="card metric {level}">'
        f'<div class="metric-top"><span class="metric-label">{_esc(label)}</span>{badge}</div>'
        f'<div class="metric-value">{_fmt_rate(value)}<small>{_fmt_decimal(value)}</small></div>'
        f'<div class="metric-note">{_esc(note)}</div>'
        f'<div class="meter"><i style="width:{pct:.1f}%"></i></div>'
        f'{threshold_line}'
        f'</article>'
    )


def _gate_row(key: str, label: str, note: str, value: object) -> str:
    if not _is_number(value):
        badge, tone = '<span class="badge idle">未测</span>', "未测"
    elif value == 0:
        badge, tone = '<span class="badge pass">通过</span>', "0"
    else:
        badge, tone = '<span class="badge fail">违规</span>', str(int(value))
    return (
        f'<div class="gate-row"><div class="gate-copy"><strong>{_esc(label)}</strong>'
        f'<span>{_esc(note)}</span></div>'
        f'<div><span class="gate-num">{_esc(tone)}</span>{badge}</div></div>'
    )


def _row_flag(value: object, *, invert: bool = False) -> str:
    if value is None:
        return '<span class="badge idle">未测</span>'
    passed = (not value) if invert else bool(value)
    if passed:
        return '<span class="badge pass">通过</span>'
    return '<span class="badge fail">失败</span>'


def _case_status(row: dict) -> str:
    verdicts: list[bool] = []
    for key in ("retrieval_hit", "intent_correct", "answer_correct", "abstained_correctly",
                "citation_supported", "fields_valid", "closed_loop_ok", "access_denied_ok",
                "auth_rbac_ok", "trace_ok", "notification_ok"):
        value = row.get(key)
        if value is not None:
            verdicts.append(bool(value))
    for key in ("confirmation_gate_violation", "duplicate_create", "tenant_leak"):
        value = row.get(key)
        if value is not None:
            verdicts.append(not bool(value))
    if any(verdict is False for verdict in verdicts):
        return "fail"
    if any(verdict is True for verdict in verdicts):
        return "pass"
    return "unmeasured"


def _rate_cell(rows: list[dict], key: str) -> str:
    selected = [row for row in rows if row.get(key) is not None]
    if not selected:
        return "—"
    passed = sum(bool(row.get(key)) for row in selected)
    return f"{passed}/{len(selected)}（{passed / len(selected) * 100:.0f}%）"


def _suite_rows(per_case: list[dict]) -> str:
    suites: dict[str, list[dict]] = {}
    for row in per_case:
        suites.setdefault(str(row.get("suite", "未分组")), []).append(row)
    body = []
    for suite, rows in suites.items():
        latencies = [float(row.get("latency_ms", 0) or 0) for row in rows]
        latency_text = f"{sum(latencies) / len(latencies):.2f} ms" if latencies else "—"
        failed = sum(_case_status(row) == "fail" for row in rows)
        failed_badge = (
            f'<span class="badge fail">失败 {failed}</span>'
            if failed
            else '<span class="badge pass">无失败例</span>'
        )
        body.append(
            f'<tr><td><strong>{_esc(suite)}</strong></td><td class="num">{len(rows)}</td>'
            f'<td class="num">{_rate_cell(rows, "retrieval_hit")}</td>'
            f'<td class="num">{_rate_cell(rows, "intent_correct")}</td>'
            f'<td class="num">{_rate_cell(rows, "answer_correct")}</td>'
            f'<td class="num">{_rate_cell(rows, "fields_valid")}</td>'
            f'<td class="num">{latency_text}</td><td>{failed_badge}</td></tr>'
        )
    return "".join(body)


def _calibration_section(report: dict) -> str:
    calibration = report.get("calibration")
    if not isinstance(calibration, dict):
        return ""
    threshold = calibration.get("threshold")
    return (
        f'<div class="section"><div class="section-head"><h2>拒答阈值校准（PR 曲线）</h2>'
        f'<span>目标 precision ≥ {_esc(calibration.get("target_precision"))}，阈值取满足条件且召回最高的分界中点</span></div>'
        f'<div class="card panel"><p class="hint">'
        f'校准样本：正例 {_esc(calibration.get("positive_count"))} 条（独立留出的改写探针检索 top 分，不参与评测计分），'
        f'负例 {_esc(calibration.get("negative_count"))} 条（未触发确定性范围守卫的含糊/闲聊探针）；'
        f'另有 {_esc(calibration.get("guard_blocked_negative_cases"))} 条不可回答题由范围守卫（注入/越界/不可核实）直接收敛，不参与阈值拟合。'
        f'</p><p><strong>采用阈值 {_esc(threshold)}</strong> · 该点 precision {_fmt_decimal(calibration.get("precision_at_threshold"))}'
        f' · recall {_fmt_decimal(calibration.get("recall_at_threshold"))} · F1 {_fmt_decimal(calibration.get("f1_at_threshold"))}</p></div></div>'
    )


def _wiki_page_count() -> int:
    try:
        from app.retrieval.wiki import load_wiki

        return len(load_wiki())
    except Exception:
        return 0


def _provenance_section(report: dict) -> str:
    provenance = report.get("hf_provenance")
    if not isinstance(provenance, dict):
        return ""
    distribution = provenance.get("category_distribution") or {}
    distribution_text = " · ".join(f"{key} {value}" for key, value in distribution.items()) or "—"
    return (
        f'<div class="section"><div class="section-head"><h2>数据与知识来源</h2><span>固定集与开放数据快照可追溯</span></div>'
        f'<div class="card panel"><p class="hint">越界鲁棒性种子来自 Hugging Face 公开客服数据集 '
        f'<span class="mono">{_esc(provenance.get("dataset_id"))}</span>（许可 {_esc(provenance.get("license"))}）。'
        f'已抓取 {_esc(provenance.get("fetched_rows"))} 行、快照保留 {_esc(provenance.get("snapshot_rows"))} 行；'
        f'固定集选取 row_idx {_esc(", ".join(str(item) for item in provenance.get("seed_row_ids", [])))} 作为领域外客服真实话语。'
        f'抓取分布：{_esc(distribution_text)}。这些话语只用于检验“领域外诚实拒答”，不作为会议领域知识。'
        f'知识库为 LLM-Wiki 风格 Markdown 页面（{_wiki_page_count()} 页，公开帮助文档摘要与项目自编通用会议支持手册），见 <span class="mono">backend/wiki</span>。</p></div></div>'
    )


def _baseline_section(run_report: dict, baseline: dict | None) -> str:
    if baseline is None:
        return ""
    base_report = baseline.get("report") or {}
    rows = []
    for key, label, higher_is_better in _BASELINE_METRICS:
        base_value = base_report.get(key)
        current_value = run_report.get(key)
        if _is_number(base_value) and _is_number(current_value):
            delta = current_value - base_value
            improved = delta > 0 if higher_is_better else delta < 0
            css = "delta-up" if delta and improved else "delta-down" if delta else "delta-flat"
            arrow = "▲" if delta > 0 else "▼" if delta < 0 else "■"
            delta_html = f'<span class="{css}">{arrow} {delta:+.3f}</span>'
            if key == "latency_ms_mean":
                base_text, current_text = f"{base_value:.2f} ms", f"{current_value:.2f} ms"
            else:
                base_text, current_text = _fmt_decimal(base_value), _fmt_decimal(current_value)
        else:
            base_text = _fmt_decimal(base_value) if _is_number(base_value) else "未测"
            current_text = _fmt_decimal(current_value) if _is_number(current_value) else "未测"
            delta_html = '<span class="muted">不可比较</span>'
        rows.append(
            f'<tr><td><strong>{_esc(label)}</strong></td><td class="num">{base_text}</td>'
            f'<td class="num">{current_text}</td><td class="num">{delta_html}</td></tr>'
        )
    baseline_meta = " · ".join(
        part for part in (
            baseline.get("dataset_version"),
            _fmt_datetime(baseline.get("created_at") or baseline.get("run_at")),
            (baseline.get("id") or "")[:8],
        ) if part
    )
    return (
        f'<div class="section"><div class="section-head"><h2>与基线对比</h2>'
        f'<span>基线：{_esc(baseline_meta)}</span></div>'
        f'<div class="card table-wrap"><table><thead><tr><th>指标</th><th>基线</th>'
        f'<th>本次</th><th>变化</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></div>'
    )


def render_evaluation_report(
    run: dict,
    baseline: dict | None = None,
    *,
    generated_at: datetime | None = None,
) -> str:
    report = run.get("report") or {}
    config = run.get("config") or {}
    per_case = report.get("per_case") or []
    unmeasured = report.get("unmeasured") or []
    generated = (generated_at or datetime.now(timezone.utc)).astimezone(timezone.utc)

    metric_cards = "".join(
        _metric_card(key, label, threshold, note, report.get(key))
        for key, label, threshold, note in _METRIC_DEFS
    )
    gate_rows = "".join(_gate_row(key, label, note, report.get(key)) for key, label, note in _GATE_DEFS)

    latency_mean, latency_p50, latency_p95 = (
        report.get("latency_ms_mean"), report.get("latency_ms_p50"), report.get("latency_ms_p95")
    )
    latency_scale = max([value for value in (latency_mean, latency_p50, latency_p95, 0.01) if _is_number(value)])
    latency_bars = "".join(
        f'<div class="bar-row"><span>{label}</span>'
        f'<div class="track"><i style="width:{(value / latency_scale * 100 if _is_number(value) else 0):.1f}%"></i></div>'
        f'<b>{_fmt_ms(value)} ms</b></div>'
        for label, value in (("均值", latency_mean), ("P50", latency_p50), ("P95", latency_p95))
    )

    status_counts = {"pass": 0, "fail": 0, "unmeasured": 0}
    case_rows = []
    for row in per_case:
        status = _case_status(row)
        status_counts[status] += 1
        status_badge = {
            "pass": '<span class="badge pass">通过</span>',
            "fail": '<span class="badge fail">失败</span>',
            "unmeasured": '<span class="badge idle">未测</span>',
        }[status]
        expected_intent = row.get("expected_intent")
        predicted_intent = row.get("predicted_intent")
        intent_html = (
            f'{_esc(expected_intent or "—")}<span class="intent-arrow">→</span>'
            f'{_esc(predicted_intent if predicted_intent is not None else "—")}'
            f' {_row_flag(row.get("intent_correct"))}'
        )
        gate_keys = ("confirmation_gate_violation", "duplicate_create", "tenant_leak")
        gate_values = [row.get(key) for key in gate_keys]
        gates_text = " · ".join(
            f'{label}:{"未测" if row.get(key) is None else ("违规" if row.get(key) else "通过")}'
            for key, label in zip(gate_keys, ("门禁", "重复", "泄漏"))
        )
        if all(value is None for value in gate_values):
            gates_badge = '<span class="badge idle">未测</span>'
        elif any(value is True for value in gate_values):
            gates_badge = '<span class="badge fail">违规</span>'
        else:
            gates_badge = '<span class="badge pass">通过</span>'
        loop_value = row.get("closed_loop_ok")
        if loop_value is None:
            loop_value = row.get("access_denied_ok")
        case_rows.append(
            f'<tr data-status="{status}">'
            f'<td class="case-id">{_esc(row.get("case_id"))}</td>'
            f'<td>{_esc(row.get("suite"))}</td>'
            f'<td>{_row_flag(row.get("retrieval_hit"))}</td>'
            f'<td>{intent_html}</td>'
            f'<td>{_row_flag(row.get("answer_correct"))}</td>'
            f'<td>{_row_flag(row.get("abstained_correctly"))}</td>'
            f'<td>{_row_flag(row.get("citation_supported"))}</td>'
            f'<td>{_row_flag(row.get("fields_valid"))}</td>'
            f'<td>{_row_flag(loop_value)}</td>'
            f'<td title="{_esc(gates_text)}">{gates_badge}</td>'
            f'<td class="num">{_fmt_ms(row.get("latency_ms"))} ms</td>'
            f'<td>{status_badge}</td></tr>'
        )

    unmeasured_items = "".join(
        f"<li>{_esc(_UNMEASURED_LABELS.get(item, item))}</li>" for item in unmeasured
    )
    model_info = report.get("model_info") or {}
    is_mock_provider = (model_info.get("provider") or run.get("model_provider")) == "MockModelProvider"
    if is_mock_provider or not model_info:
        model_scope_text = "模型为本地 Mock 哈希向量 + 确定性抽取式回答"
        footer_model_text = "固定合成集 + 本地 Mock 哈希向量 · 不代表生产效果 · 未测项见上"
    else:
        model_scope_text = (
            f"chat 模型 {model_info.get('chat_model') or '—'}（{model_info.get('provider')}），"
            f"embedding {model_info.get('embedding') or '—'}，回答模式 {model_info.get('answer_mode')}；"
            f"本次 chat 调用 {model_info.get('chat_calls', 0)} 次、失败 {model_info.get('chat_errors', 0)} 次、"
            f"累计模型耗时 {_fmt_ms(model_info.get('chat_latency_ms'))} ms"
        )
        footer_model_text = (
            f"固定合成集 + {model_info.get('provider')}/{model_info.get('chat_model')} · 不代表生产效果 · 未测项见上"
        )
    unmeasured_block = ""
    if unmeasured:
        unmeasured_block = (
            f'<div class="section"><div class="notice"><div class="dot">!</div><div>'
            f'<strong>评测范围边界：以下能力本次未测，空值不等于通过</strong>'
            f'<p>本报告来自固定合成场景集（{len(per_case)} 例）与端到端真实 API 路径；{_esc(model_scope_text)}；'
            f'只代表该数据集和当前本地配置，不是线上效果或生产准确率，未测项见下。</p><ul>{unmeasured_items}</ul></div></div></div>'
        )

    run_time = run.get("created_at") or run.get("run_at")
    provider = run.get("model_provider") or config.get("model_provider") or "—"
    prompt_version = run.get("prompt_version") or config.get("prompt_version") or "—"
    scope = report.get("evaluation_scope") or config.get("scope") or "—"
    answer_mode = config.get("answer_mode") or model_info.get("answer_mode") or "extractive"
    chat_model = model_info.get("chat_model") or "—"
    embedding_model = model_info.get("embedding") or "—"
    total_cases = len(per_case)
    suite_rows = _suite_rows(per_case)
    baseline_html = _baseline_section(report, baseline)
    calibration_html = _calibration_section(report)
    provenance_html = _provenance_section(report)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>评测报告 · {_esc(run.get("dataset_version"))} · {_esc(str(run.get("id", ""))[:8])}</title>
<style>{_STYLE}</style>
</head>
<body>
<header class="hero">
  <div class="hero-inner">
    <p class="eyebrow">Meeting Support Agent · Evaluation Report</p>
    <h1>端到端场景评测报告</h1>
    <p class="lede">覆盖真实 API 路径（对话检索、草稿确认门禁、幂等建单、支持回复、公开进度页、跨租户与越权审批）的固定集评测。明确区分已测指标与未测能力，所有数值均来自本次运行记录，不允许手工覆写。</p>
    <div class="chips">
      <span class="chip">数据集 <b>{_esc(run.get("dataset_version") or "—")}</b></span>
      <span class="chip">样例 <b>{total_cases}</b></span>
      <span class="chip">模型 <b>{_esc(provider)}</b></span>
      <span class="chip">Chat 模型 <b>{_esc(chat_model)}</b></span>
      <span class="chip">Embedding <b>{_esc(embedding_model)}</b></span>
      <span class="chip">回答模式 <b>{_esc(answer_mode)}</b></span>
      <span class="chip">运行时间 <b>{_esc(_fmt_datetime(run_time))}</b></span>
      <span class="chip">Prompt <b>{_esc(prompt_version)}</b></span>
      <span class="chip">范围 <b>{_esc(scope)}</b></span>
      <span class="chip mono">run {_esc(str(run.get("id", "")))}</span>
    </div>
  </div>
</header>

<main class="wrap">
  <section aria-label="核心指标">
    <div class="grid metrics">{metric_cards}</div>
  </section>

  <section class="section grid two-col">
    <article class="card panel">
      <h3>安全与可靠性门禁</h3>
      <p class="hint">零容忍项：任何非零值都视为阻断发布的问题。</p>
      {gate_rows}
    </article>
    <article class="card panel">
      <h3>端到端耗时</h3>
      <p class="hint">本地进程内 TestClient 调用真实路由 + SQLite 的整例耗时，不含真实网络与外部模型时延。</p>
      <div class="latency-main"><b>{_fmt_ms(latency_p95)}</b><span>ms · P95</span></div>
      <div class="latency-bars">{latency_bars}</div>
    </article>
  </section>

  <section class="section">
    <div class="section-head"><h2>套件表现</h2><span>按评测套件聚合，定位薄弱分层</span></div>
    <div class="card table-wrap">
      <table>
        <thead><tr><th>套件</th><th>样例数</th><th>检索命中</th><th>意图正确</th><th>回答正确</th><th>字段精确</th><th>平均耗时</th><th>结论</th></tr></thead>
        <tbody>{suite_rows}</tbody>
      </table>
    </div>
  </section>

  {baseline_html}
  {calibration_html}
  {provenance_html}

  {unmeasured_block}

  <section class="section">
    <div class="section-head">
      <h2>逐例明细</h2>
      <span>共 {total_cases} 例 · 通过 {status_counts["pass"]} · 失败 {status_counts["fail"]} · 未测 {status_counts["unmeasured"]}</span>
    </div>
    <div class="card">
      <div class="toolbar">
        <button type="button" class="filter-btn active" data-filter="all">全部</button>
        <button type="button" class="filter-btn" data-filter="pass">通过</button>
        <button type="button" class="filter-btn" data-filter="fail">失败</button>
        <button type="button" class="filter-btn" data-filter="unmeasured">未测</button>
        <span class="count-note">显示 <b id="case-visible">{total_cases}</b> / {total_cases}</span>
        <input id="case-search" class="search" type="search" placeholder="搜索 case_id 或套件…" />
      </div>
      <div class="table-wrap">
        <table class="case-table">
          <thead><tr>
            <th>Case</th><th>套件</th><th>检索@5</th><th>意图（期望 → 预测）</th>
            <th>回答</th><th>拒答</th><th>引用</th><th>字段</th><th>权限/闭环</th><th>门禁/重复/泄漏</th><th>耗时</th><th>结论</th>
          </tr></thead>
          <tbody>{"".join(case_rows)}</tbody>
        </table>
      </div>
    </div>
  </section>
</main>

<footer class="foot">
  <span>报告生成于 {_esc(generated.strftime("%Y-%m-%d %H:%M:%S UTC"))} · 由评测运行记录自动渲染</span>
  <span>{_esc(footer_model_text)}</span>
</footer>
<script>{_SCRIPT}</script>
</body>
</html>
"""
