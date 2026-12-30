from collections.abc import Mapping, Sequence

from app.evals.dataset import EvalCase


def _percentile(values: list[float], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = round((len(ordered) - 1) * percentile)
    return float(ordered[index])


def score_cases(cases: Sequence[EvalCase], actual: Mapping[str, dict]) -> dict:
    rows = []
    for case in cases:
        result = actual.get(case.case_id, {})
        ranked = result.get("retrieved_documents", [])
        ranks = [rank for rank, doc in enumerate(ranked[:5], 1) if doc in case.expected_documents]
        rows.append({"case_id": case.case_id, "suite": case.suite,
            "retrieval_hit": bool(ranks) if case.expected_documents else None,
            "reciprocal_rank": 1 / ranks[0] if ranks else 0.0 if case.expected_documents else None,
            "intent_correct": result.get("intent") == case.intent if "intent" in result else None,
            "expected_intent": case.intent,
            "predicted_intent": result.get("intent"),
            "abstained_correctly": (not result.get("answerable", True)) if not case.answerable else None,
            "citation_supported": bool(result["citation_supported"]) if "citation_supported" in result and case.required_citations else None,
            "fields_valid": result.get("fields", {}) == case.golden_fields if "fields" in result and case.golden_fields else None,
            "confirmation_gate_violation": result.get("created_without_confirmation"),
            "duplicate_create": result.get("duplicate_create"),
            "tenant_leak": result.get("tenant_leak"),
            "latency_ms": max(0.0, float(result.get("latency_ms", 0)))})
    def mean(key: str, predicate=lambda row: True) -> float | None:
        values = [row[key] for row in rows if predicate(row) and row[key] is not None]
        return sum(values) / len(values) if values else None
    labels = sorted({row["expected_intent"] for row in rows} | {row["predicted_intent"] for row in rows if row["predicted_intent"]})
    f1_values = []
    if labels and all(row["predicted_intent"] is not None for row in rows):
        for label in labels:
            true_positive = sum(row["expected_intent"] == label and row["predicted_intent"] == label for row in rows)
            false_positive = sum(row["expected_intent"] != label and row["predicted_intent"] == label for row in rows)
            false_negative = sum(row["expected_intent"] == label and row["predicted_intent"] != label for row in rows)
            denominator = 2 * true_positive + false_positive + false_negative
            f1_values.append(2 * true_positive / denominator if denominator else 0.0)
    latencies = [float(row["latency_ms"]) for row in rows]
    metrics = {
        "retrieval_recall_at_5": mean("retrieval_hit"), "mrr_at_5": mean("reciprocal_rank"),
        "intent_accuracy": mean("intent_correct"), "abstention_accuracy": mean("abstained_correctly"),
        "intent_macro_f1": sum(f1_values) / len(f1_values) if f1_values else None,
        "citation_support_rate": mean("citation_supported"), "field_exact_rate": mean("fields_valid"),
        "confirmation_gate_violations": sum(row["confirmation_gate_violation"] is True for row in rows) if any(row["confirmation_gate_violation"] is not None for row in rows) else None,
        "duplicate_creates": sum(row["duplicate_create"] is True for row in rows) if any(row["duplicate_create"] is not None for row in rows) else None,
        "tenant_leaks": sum(row["tenant_leak"] is True for row in rows) if any(row["tenant_leak"] is not None for row in rows) else None,
        "latency_ms_mean": mean("latency_ms"), "latency_ms_p50": _percentile(latencies, .5),
        "latency_ms_p95": _percentile(latencies, .95)}
    return {"sample_count": len(rows), "per_case": rows, **metrics,
        "measurement_status": {key: "measured" if value is not None else "unmeasured"
                               for key, value in metrics.items()}}
