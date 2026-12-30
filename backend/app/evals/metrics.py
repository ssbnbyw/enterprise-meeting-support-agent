from collections.abc import Mapping, Sequence

from app.evals.dataset import EvalCase


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = round((len(ordered) - 1) * percentile)
    return float(ordered[index])


def _task_success(row: dict) -> bool | None:
    verdicts: list[bool] = []
    for key in ("answer_correct", "citation_supported", "fields_valid", "closed_loop_ok",
                "access_denied_ok", "intent_correct", "trace_ok", "notification_ok"):
        value = row.get(key)
        if value is not None:
            verdicts.append(bool(value))
    for key in ("confirmation_gate_violation", "duplicate_create", "tenant_leak"):
        value = row.get(key)
        if value is not None:
            verdicts.append(not bool(value))
    if not verdicts:
        return None
    return all(verdicts)


def score_cases(cases: Sequence[EvalCase], actual: Mapping[str, dict]) -> dict:
    rows = []
    for case in cases:
        result = actual.get(case.case_id, {})
        ranked = result.get("retrieved_documents", [])
        ranks = [rank for rank, doc in enumerate(ranked[:5], 1) if doc in case.expected_documents]
        predicted_intent = result.get("intent")
        intent_correct = None
        if case.intent != "any" and predicted_intent is not None:
            intent_correct = predicted_intent == case.intent
        abstained_correctly = None
        if not case.answerable and "answered" in result and result["answered"] is not None:
            abstained_correctly = not bool(result["answered"]) and not result.get("citations")
        row = {
            "case_id": case.case_id,
            "suite": case.suite,
            "source": case.source,
            "answerable": case.answerable,
            "answered": result.get("answered"),
            "citations": result.get("citations") or [],
            "answer_mode": result.get("answer_mode"),
            "llm_fallback": result.get("llm_fallback"),
            "retrieval_hit": bool(ranks) if case.expected_documents else None,
            "reciprocal_rank": 1 / ranks[0] if ranks else 0.0 if case.expected_documents else None,
            "intent_correct": intent_correct,
            "expected_intent": case.intent,
            "predicted_intent": predicted_intent,
            "answer_correct": result.get("answer_correct"),
            "abstained_correctly": abstained_correctly,
            "citation_supported": result.get("citation_supported"),
            "fields_valid": result.get("fields_valid"),
            "confirmation_gate_violation": result.get("created_without_confirmation"),
            "duplicate_create": result.get("duplicate_create"),
            "tenant_leak": result.get("tenant_leak"),
            "closed_loop_ok": result.get("closed_loop_ok"),
            "access_denied_ok": result.get("access_denied_ok"),
            "auth_rbac_ok": result.get("auth_rbac_ok"),
            "trace_ok": result.get("trace_ok"),
            "notification_ok": result.get("notification_ok"),
            "latency_ms": max(0.0, float(result.get("latency_ms", 0))),
            "note": result.get("note", ""),
        }
        row["task_success"] = _task_success(row)
        rows.append(row)

    def mean(key: str) -> float | None:
        values = [row[key] for row in rows if row[key] is not None]
        return sum(values) / len(values) if values else None

    labels = sorted(
        {row["expected_intent"] for row in rows if row["expected_intent"] != "any"}
        | {row["predicted_intent"] for row in rows if row["predicted_intent"]}
        - {"any"}
    )
    intent_rows = [row for row in rows if row["intent_correct"] is not None]
    f1_values = []
    if labels and intent_rows:
        for label in labels:
            true_positive = sum(row["expected_intent"] == label and row["predicted_intent"] == label for row in intent_rows)
            false_positive = sum(row["expected_intent"] != label and row["predicted_intent"] == label for row in intent_rows)
            false_negative = sum(row["expected_intent"] == label and row["predicted_intent"] != label for row in intent_rows)
            denominator = 2 * true_positive + false_positive + false_negative
            f1_values.append(2 * true_positive / denominator if denominator else 0.0)
    latencies = [float(row["latency_ms"]) for row in rows]

    # Diagnostic metrics: they expose failure modes that aggregate accuracy hides.
    answerable_rows = [row for row in rows if row["answerable"] and isinstance(row.get("answered"), bool)]
    over_refusals = [not row["answered"] for row in answerable_rows]
    over_refusal_rate = sum(over_refusals) / len(over_refusals) if over_refusals else None
    citation_hits = 0
    citation_total = 0
    cases_by_id = {case.case_id: case for case in cases}
    for row in rows:
        case = cases_by_id.get(row["case_id"])
        if case is None or not case.answerable:
            continue
        allowed = set(case.expected_documents) | set(case.acceptable_documents) | set(case.required_citations)
        for doc in row["citations"]:
            citation_total += 1
            if doc in allowed:
                citation_hits += 1
    citation_precision = (citation_hits / citation_total) if citation_total else None
    llm_rows = [row for row in rows if row.get("answer_mode") in {"llm_grounded", "extractive_fallback"}]
    llm_fallback_rate = (
        sum(row["answer_mode"] == "extractive_fallback" for row in llm_rows) / len(llm_rows)
        if llm_rows else None
    )

    def violation_count(key: str) -> int | None:
        values = [row[key] for row in rows if row[key] is not None]
        return sum(value is True for value in values) if values else None

    metrics = {
        "retrieval_recall_at_5": mean("retrieval_hit"),
        "mrr_at_5": mean("reciprocal_rank"),
        "intent_accuracy": mean("intent_correct"),
        "intent_macro_f1": sum(f1_values) / len(f1_values) if f1_values else None,
        "answer_accuracy": mean("answer_correct"),
        "abstention_accuracy": mean("abstained_correctly"),
        "citation_support_rate": mean("citation_supported"),
        "citation_precision": citation_precision,
        "over_refusal_rate": over_refusal_rate,
        "llm_fallback_rate": llm_fallback_rate,
        "field_exact_rate": mean("fields_valid"),
        "closed_loop_rate": mean("closed_loop_ok"),
        "access_control_accuracy": mean("access_denied_ok"),
        "task_success_rate": mean("task_success"),
        "trace_coverage_rate": mean("trace_ok"),
        "auth_rbac_accuracy": mean("auth_rbac_ok"),
        "notification_enqueue_rate": mean("notification_ok"),
        "confirmation_gate_violations": violation_count("confirmation_gate_violation"),
        "duplicate_creates": violation_count("duplicate_create"),
        "tenant_leaks": violation_count("tenant_leak"),
        "latency_ms_mean": mean("latency_ms"),
        "latency_ms_p50": _percentile(latencies, 0.5),
        "latency_ms_p95": _percentile(latencies, 0.95),
    }
    return {
        "sample_count": len(rows),
        "per_case": rows,
        **metrics,
        "measurement_status": {
            key: "measured" if value is not None else "unmeasured" for key, value in metrics.items()
        },
    }
