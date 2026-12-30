from datetime import datetime, timezone
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.evals.dataset import DATASET_VERSION, load_cases
from app.evals.runner import run_retrieval_eval
from app.models import EvaluationLabel, EvaluationLabelRevision, EvaluationRun
from sqlalchemy import select

router = APIRouter(prefix="/evaluations", tags=["evaluations"])
SessionDependency = Annotated[Session, Depends(get_session)]


class LabelRevisionInput(BaseModel):
    payload: dict
    note: str = Field(min_length=1, max_length=2000)


def _cases_with_overrides(session: Session) -> list:
    cases = load_cases()
    overrides = {item.case_id: item.payload for item in session.query(EvaluationLabel).all()}
    return [type(case).model_validate(overrides[case.case_id]) if case.case_id in overrides else case for case in cases]


@router.get("/dataset")
def dataset_info(session: SessionDependency) -> dict:
    cases = _cases_with_overrides(session)
    return {"version": DATASET_VERSION, "sample_count": len(cases),
            "cases": [case.model_dump() for case in cases]}


@router.patch("/cases/{case_id}")
def revise_case_label(case_id: str, payload: LabelRevisionInput, session: SessionDependency) -> dict:
    original = next((case for case in load_cases() if case.case_id == case_id), None)
    if original is None:
        raise HTTPException(status_code=404, detail="evaluation case not found")
    current = session.get(EvaluationLabel, case_id)
    previous = current.payload if current else original.model_dump()
    merged = {**previous, **payload.payload}
    merged["case_id"] = case_id
    if merged.get("suite") != original.suite:
        raise HTTPException(status_code=422, detail="case suite is immutable")
    try:
        validated = type(original).model_validate(merged)
    except Exception as error:
        raise HTTPException(status_code=422, detail="evaluation label does not match schema") from error
    revision = (current.revision + 1) if current else 2
    if current is None:
        current = EvaluationLabel(case_id=case_id, revision=revision, payload=validated.model_dump())
        session.add(current)
    else:
        current.revision = revision
        current.payload = validated.model_dump()
    session.add(EvaluationLabelRevision(case_id=case_id, revision=revision, previous_payload=previous,
                                        payload=validated.model_dump(), note=payload.note))
    session.flush()
    return {"case_id": case_id, "revision": revision, "payload": validated.model_dump()}


@router.get("/cases/{case_id}/revisions")
def case_revisions(case_id: str, session: SessionDependency) -> list[dict]:
    rows = session.query(EvaluationLabelRevision).filter_by(case_id=case_id).order_by(EvaluationLabelRevision.revision).all()
    return [{"revision": row.revision, "previous_payload": row.previous_payload, "payload": row.payload,
             "note": row.note, "created_at": row.created_at} for row in rows]


@router.post("/run")
def run_evaluation(request: Request, session: SessionDependency,
                   tenant_id: Annotated[str, Query(min_length=1)] = "tenant-northstar") -> dict:
    provider = getattr(request.app.state, "model_provider", None)
    if provider is None:
        raise HTTPException(status_code=503, detail="embedding provider unavailable")
    report = run_retrieval_eval(session, provider, cases=_cases_with_overrides(session))
    run_at = datetime.now(timezone.utc)
    config = {"tenant_id": tenant_id, "model_provider": type(provider).__name__,
              "prompt_version": "not-used-deterministic-baseline", "scope": report["evaluation_scope"]}
    record = EvaluationRun(dataset_version=DATASET_VERSION, config=config, report=report, created_at=run_at)
    session.add(record)
    session.flush()
    return {"id": record.id, "dataset_version": DATASET_VERSION, "run_at": run_at.isoformat(),
            **config, "report": report}


@router.get("/runs")
def list_runs(session: SessionDependency) -> list[dict]:
    records = session.scalars(select(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(20)).all()
    return [{"id": row.id, "dataset_version": row.dataset_version, "config": row.config,
             "report": row.report, "created_at": row.created_at} for row in records]


@router.get("/runs/{run_id}/compare/{baseline_id}")
def compare_runs(run_id: str, baseline_id: str, session: SessionDependency) -> dict:
    current, baseline = session.get(EvaluationRun, run_id), session.get(EvaluationRun, baseline_id)
    if current is None or baseline is None:
        raise HTTPException(status_code=404, detail="evaluation run not found")
    keys = ("retrieval_recall_at_5", "mrr_at_5", "intent_macro_f1", "latency_ms_mean")
    return {"current_run_id": current.id, "baseline_run_id": baseline.id,
            "metrics": {key: {"baseline": baseline.report.get(key), "current": current.report.get(key),
                              "delta": (current.report[key] - baseline.report[key])
                              if isinstance(current.report.get(key), (int, float)) and isinstance(baseline.report.get(key), (int, float)) else None}
                        for key in keys}}
