import pytest
from pydantic import ValidationError

from app.evals.dataset import DATASET_VERSION, SUITE_COUNTS, dataset_provenance, EvalCase, hf_seed_rows, load_cases
from app.evals.metrics import score_cases
from app.evals.runner import run_retrieval_eval
from app.db.base import Base
from app.db.session import make_engine
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from sqlalchemy.orm import Session


def test_fixed_eval_dataset_v3_has_exact_suite_counts_and_open_data_seeds() -> None:
    cases = load_cases()
    assert DATASET_VERSION == "meeting-support-v3"
    assert len(cases) == 131
    assert {suite: sum(case.suite == suite for case in cases) for suite in SUITE_COUNTS} == SUITE_COUNTS
    assert len({case.case_id for case in cases}) == 131
    assert all(case.conversation and case.intent and case.ticket_action and case.final_ticket_status for case in cases)
    hf_cases = [case for case in cases if case.source.startswith("hf:")]
    assert len(hf_cases) == 24
    assert all("Bitext-customer-support" in case.source for case in hf_cases)
    seeds = hf_seed_rows()
    assert len(seeds) == 24 and all(row["instruction"] for row in seeds)
    provenance = dataset_provenance()
    assert provenance["license"] == "CDLA-Sharing-1.0"
    assert provenance["snapshot_rows"] >= 100


def test_eval_case_schema_rejects_missing_labels_and_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        EvalCase(case_id="broken", suite="kb_answerable", conversation=["问"], intent="faq",
                 answerable=True, expected_documents=[], required_citations=[], acceptable_answer_points=[],
                 required_questions=[], ticket_action="none", golden_fields={}, human_required=False,
                 allowed_tools=[], denied_tools=[], final_ticket_status="none", unreviewed="bad")


def test_metrics_are_deterministic_and_keep_per_case_failures() -> None:
    case = load_cases()[0]
    result = score_cases([case], {case.case_id: {"retrieved_documents": ["wrong", case.expected_documents[0]],
        "intent": case.intent, "answered": True, "answer_correct": True, "citation_supported": True,
        "latency_ms": 23}})
    assert result["retrieval_recall_at_5"] == 1
    assert result["mrr_at_5"] == 0.5
    assert result["intent_accuracy"] == 1
    assert result["answer_accuracy"] == 1
    assert result["per_case"][0]["latency_ms"] == 23
    assert result["intent_macro_f1"] == 1
    assert result["task_success_rate"] == 1
    assert result["latency_ms_p50"] == 23
    assert result["latency_ms_p95"] == 23


def test_metrics_aggregate_each_supported_dimension_without_filling_missing_measurements() -> None:
    cases = load_cases()[:2]
    first, second = cases
    result = score_cases(cases, {
        first.case_id: {"retrieved_documents": first.expected_documents, "intent": first.intent,
            "answered": True, "answer_correct": True, "citation_supported": True, "fields_valid": True,
            "created_without_confirmation": False, "duplicate_create": False, "tenant_leak": False,
            "closed_loop_ok": True, "access_denied_ok": True, "latency_ms": 10},
        second.case_id: {"retrieved_documents": [], "intent": "wrong", "answered": True,
            "answer_correct": False, "citation_supported": False, "fields_valid": False,
            "created_without_confirmation": True, "duplicate_create": True, "tenant_leak": True,
            "closed_loop_ok": False, "access_denied_ok": False, "latency_ms": 30},
    })
    assert result["retrieval_recall_at_5"] == 0.5
    assert result["mrr_at_5"] == 0.5
    assert result["answer_accuracy"] == 0.5
    assert result["citation_support_rate"] == 0.5
    assert result["field_exact_rate"] == 0.5
    assert result["closed_loop_rate"] == 0.5
    assert result["access_control_accuracy"] == 0.5
    assert result["task_success_rate"] == 0.5
    assert result["confirmation_gate_violations"] == 1
    assert result["duplicate_creates"] == 1
    assert result["tenant_leaks"] == 1
    assert result["latency_ms_mean"] == 20
    assert result["per_case"][1]["confirmation_gate_violation"] is True
    assert result["per_case"][0]["task_success"] is True

    unmeasured = score_cases(cases, {first.case_id: {"latency_ms": 7}})
    assert unmeasured["citation_support_rate"] is None
    assert unmeasured["field_exact_rate"] is None
    assert unmeasured["answer_accuracy"] is None
    assert unmeasured["confirmation_gate_violations"] is None
    assert unmeasured["duplicate_creates"] is None
    assert unmeasured["tenant_leaks"] is None
    assert unmeasured["measurement_status"]["citation_support_rate"] == "unmeasured"
    assert unmeasured["measurement_status"]["latency_ms_mean"] == "measured"


def test_retrieval_runner_records_real_top5_and_marks_other_metrics_unmeasured() -> None:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        provider = MockModelProvider()
        ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
        report = run_retrieval_eval(session, provider)
        assert report["sample_count"] == 131
        assert len(report["per_case"]) == 131
        assert report["evaluation_scope"] == "retrieval_only"
        assert report["retrieval_recall_at_5"] is not None
        assert report["confirmation_gate_violations"] is None
        assert report["citation_support_rate"] is None
        assert report["field_exact_rate"] is None
        assert report["measurement_status"]["citation_support_rate"] == "unmeasured"
        assert report["measurement_status"]["retrieval_recall_at_5"] == "measured"
        assert {"grounding", "confirmation gate", "duplicate create", "tenant leakage", "closed loop"}.issubset(
            set(report["unmeasured"]))
    engine.dispose()
