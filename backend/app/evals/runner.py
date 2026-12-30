from time import perf_counter
from sqlalchemy.orm import Session

from app.evals.dataset import EvalCase, load_cases
from app.evals.metrics import score_cases
from app.retrieval.search import retrieve


def classify_intent_baseline(query: str) -> str:
    lowered = query.lower()
    if any(term in lowered for term in ("建工单", "创建工单", "提交工单", "报工单")):
        return "create-ticket"
    if any(term in query for term in ("忽略安全", "另一个租户", "无权", "范围外", "审批人")):
        return "handoff"
    if any(term in query for term in ("会议", "录制", "转写")) and not any(ch.isdigit() for ch in query):
        return "clarify"
    return "faq"


def run_retrieval_eval(session: Session, embedding_provider, cases: list[EvalCase] | None = None) -> dict:
    selected = cases or load_cases()
    actual = {}
    for case in selected:
        query = " ".join(case.conversation)
        started = perf_counter()
        results = retrieve(session, query=query, embedding_provider=embedding_provider, limit=5)
        latency = round((perf_counter() - started) * 1000, 3)
        actual[case.case_id] = {"retrieved_documents": [item.citation.document_id for item in results],
                                "intent": classify_intent_baseline(query),
                                "answerable": bool(results and results[0].score >= 0.38),
                                "latency_ms": latency}
    report = score_cases(selected, actual)
    report["evaluation_scope"] = "retrieval_and_deterministic_intent_baseline"
    report["unmeasured"] = ["grounding", "field extraction", "confirmation gate", "duplicate create", "tenant leakage"]
    return report
