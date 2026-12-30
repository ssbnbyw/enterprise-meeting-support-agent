from types import SimpleNamespace
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.api.evaluations import LabelRevisionInput, case_revisions, compare_runs, dataset_info, list_runs, revise_case_label, run_evaluation
from app.db.base import Base
from app.db.session import make_engine
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents


def test_eval_api_reports_version_run_configuration_and_sixty_cases() -> None:
    engine = make_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    provider = MockModelProvider()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(model_provider=provider)))
    with Session(engine) as session:
        ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
        info = dataset_info(session)
        result = run_evaluation(request, session, tenant_id="tenant-northstar")
        second = run_evaluation(request, session, tenant_id="tenant-northstar")
        assert info["sample_count"] == 60
        assert result["dataset_version"] == info["version"]
        assert result["run_at"] and result["prompt_version"] and result["model_provider"]
        assert result["report"]["sample_count"] == 60
        assert len(list_runs(session)) == 2
        comparison = compare_runs(second["id"], result["id"], session)
        assert comparison["baseline_run_id"] == result["id"]
        assert "retrieval_recall_at_5" in comparison["metrics"]
        case = info["cases"][0]
        revised = revise_case_label(case["case_id"], LabelRevisionInput(
            payload={"acceptable_answer_points": ["清楚引用来源"]}, note="澄清验收要点"), session)
        assert revised["revision"] == 2
        assert case_revisions(case["case_id"], session)[0]["note"] == "澄清验收要点"
    engine.dispose()
