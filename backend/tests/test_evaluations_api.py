import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session
from types import SimpleNamespace

import app.models  # noqa: F401
from app.api.evaluations import (
    LabelRevisionInput,
    case_revisions,
    compare_runs,
    dataset_info,
    list_runs,
    revise_case_label,
    run_evaluation,
    run_report,
)
from app.db.base import Base
from app.db.session import make_engine
from app.providers.model_gateway import MockModelProvider


def test_eval_api_runs_end_to_end_v3_scenarios_and_records_configuration() -> None:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    provider = MockModelProvider()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model_provider=provider)))
    with Session(engine) as session:
        info = dataset_info(session)
        result = run_evaluation(request, session, tenant_id="tenant-northstar")
        second = run_evaluation(request, session, tenant_id="tenant-northstar")
        assert info["sample_count"] == 131
        assert info["provenance"]["license"] == "CDLA-Sharing-1.0"
        assert result["dataset_version"] == info["version"] == "meeting-support-v3"
        assert result["run_at"] and result["prompt_version"] and result["model_provider"]
        report = result["report"]
        assert report["sample_count"] == 131
        assert report["evaluation_scope"] == "end_to_end_api_with_ir_and_calibrated_abstention"
        assert report["task_success_rate"] >= 0.95
        assert report["answer_accuracy"] >= 0.90
        assert report["abstention_accuracy"] >= 0.90
        assert report["citation_support_rate"] >= 0.90
        assert report["field_exact_rate"] >= 0.90
        assert report["closed_loop_rate"] == 1.0
        assert report["confirmation_gate_violations"] == 0
        assert report["duplicate_creates"] == 0
        assert report["tenant_leaks"] == 0
        assert report["auth_rbac_accuracy"] >= 0.95
        assert report["trace_coverage_rate"] >= 0.95
        assert report["notification_enqueue_rate"] >= 0.90
        assert report["citation_precision"] >= 0.95
        assert report["over_refusal_rate"] <= 0.10
        assert report["threshold_used"] == report["calibration"]["threshold"]
        assert report["model_info"]["provider"] == "MockModelProvider"
        assert report["model_info"]["answer_mode"] == "extractive"
        assert "real_model_baseline" in report["unmeasured"]
        assert len(list_runs(session)) == 2
        comparison = compare_runs(second["id"], result["id"], session)
        assert comparison["baseline_run_id"] == result["id"]
        assert "retrieval_recall_at_5" in comparison["metrics"]
        assert "task_success_rate" in comparison["metrics"]
        case = info["cases"][0]
        revised = revise_case_label(case["case_id"], LabelRevisionInput(
            payload={"acceptable_answer_points": ["清楚引用来源"]}, note="澄清验收要点"), session)
        assert revised["revision"] == 2
        assert case_revisions(case["case_id"], session)[0]["note"] == "澄清验收要点"
    engine.dispose()


def test_evaluation_html_report_endpoint_renders_standalone_report_with_baseline() -> None:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    provider = MockModelProvider()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model_provider=provider)))
    with Session(engine) as session:
        result = run_evaluation(request, session, tenant_id="tenant-northstar")
        response = run_report(result["id"], session, baseline_id=result["id"])
        html = response.body.decode("utf-8")
        assert response.status_code == 200
        assert response.media_type == "text/html"
        assert "端到端场景评测报告" in html
        assert result["dataset_version"] in html
        assert "kb-answer-01" in html and "case-search" in html
        assert "与基线对比" in html
        assert "Retrieval Recall@5" in html
        assert "任务成功率" in html
        assert "全链路追踪覆盖率" in html
        assert "认证/RBAC 通过率" in html
        assert "拒答阈值校准" in html
        assert "数据与知识来源" in html
        assert "未测" in html
        assert "<script" in html and "<style" in html

        attachment = run_report(result["id"], session, download=True)
        assert "attachment" in attachment.headers["content-disposition"]

        with pytest.raises(HTTPException) as missing:
            run_report("missing-run", session)
        assert missing.value.status_code == 404
    engine.dispose()


def test_acceptable_documents_count_as_supported_citations_and_diagnostics_are_scored() -> None:
    from app.evals.dataset import load_cases
    from app.evals.metrics import score_cases

    case = next(item for item in load_cases() if item.case_id == "kb-answer-01")
    alternative = case.acceptable_documents[0]
    actual = {case.case_id: {
        "intent": "faq", "answered": True, "citations": [alternative],
        "answer_correct": True, "citation_supported": True, "note": "",
        "latency_ms": 10.0, "answer_mode": "llm_grounded", "retrieved_documents": [case.expected_documents[0]],
    }}
    report = score_cases([case], actual)
    row = report["per_case"][0]
    assert row["citation_supported"] is True
    assert row["answer_mode"] == "llm_grounded"
    assert report["citation_precision"] == 1.0
    assert report["over_refusal_rate"] == 0.0
    assert report["llm_fallback_rate"] == 0.0
