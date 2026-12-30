"""Deterministic, citation-grounded assistant for self-service conversations.

Pipeline: scope guard -> hybrid wiki retrieval -> calibrated threshold ->
extractive answer composed only from matched wiki sections with chunk-level
citations -> optional meeting lookup / follow-up question.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Meeting
from app.observability.tracing import get_trace_id, record_error, span
from app.retrieval.calibration import load_threshold
from app.retrieval.scope import classify_scope
from app.retrieval.search import RetrievalResult, retrieve

MEETING_NO_RE = re.compile(r"(?<!\d)(\d{3})[- ]?(\d{3})[- ]?(\d{3})(?!\d)")
SYMPTOM_RE = re.compile(
    r"找不到|打不开|看不了|看不到|无法|不能|没(有)?(生成|出现|显示|转写|逐字稿)|失败|提示|处理中|"
    r"被拦截|过期|申请|被拒绝|没有权限|限制|没反应|不显示"
)
DOMAIN_RE = re.compile(
    r"会议|录制|转写|逐字稿|字幕|纪要|权限|主持人|管理员|存储|容量|工单|分享|审批|链接|参会|企业设置|账户"
)
HUMAN_REQUEST_RE = re.compile(r"人工|找客服|找真人|转接|客服人员")
PROCESS_DOC_TYPES = {"process"}


@dataclass
class AssistantReply:
    content: str
    citations: list[dict] = field(default_factory=list)
    meta: dict = field(default_factory=dict)


def normalize_meeting_no(value: str) -> str:
    return MEETING_NO_RE.sub(lambda m: f"{m.group(1)}-{m.group(2)}-{m.group(3)}", value)


def extract_meeting_no(*texts: str) -> str | None:
    for text in texts:
        match = MEETING_NO_RE.search(text or "")
        if match:
            return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return None


def _needs_history(query: str) -> bool:
    compact = query.strip()
    if len(compact) <= 14:
        return True
    if MEETING_NO_RE.search(compact) and len(compact) <= 28:
        return True
    if re.search(r"^(那|这|他|她|它)", compact) or "还是" in compact or "已经等了" in compact or "我已经" in compact:
        return True
    return "会议号" in compact


def _citation_dict(result: RetrievalResult) -> dict:
    citation = result.citation
    return {
        "document_id": citation.document_id,
        "title": citation.title,
        "source_url": citation.source_url,
        "source_version": citation.source_version,
        "chunk_index": citation.chunk_index,
        "section": citation.section,
        "doc_type": citation.doc_type,
        "quote": result.text[:600],
    }


CITATION_MARKER_RE = re.compile(r"\[(\d+)\]")
LLM_INSUFFICIENT_TEXT = (
    "现有知识库片段不足以确认这个问题。请补充具体会议号与现象，或创建工单交由支持人员处理。"
)

ANSWER_SYSTEM_PROMPT = (
    "你是企业会议 SaaS 云录制/转写支持助手。只能依据用户消息 evidence 数组中编号的知识片段作答，"
    "不得编造片段中没有的规则或承诺。要求：1) 用中文简洁回答；2) 每条结论后用 [n] 标记所依据的片段编号；"
    "3) 只要 evidence 中有与问题相关的可用信息就必须基于这些信息作答，只有完全无关时才返回 answered=false；"
    "4) 只引用直接支持结论的最多 2 个最相关片段，不要引用只是沾边的片段；5) 只输出一个 json 对象，"
    '字段为 answered(boolean)、answer(string)、used_chunk_ids(number 数组)。'
)


def _llm_grounded_answer(provider, query: str, history: list[str],
                         selected: list["RetrievalResult"]) -> dict:
    """Ask the chat model to ground an answer in numbered chunks.

    Returns ``{"answered": bool, "content": str, "citations": list, "used_chunk_ids": list}``.
    Raises on provider/transport errors so callers can fall back to extractive mode.
    """
    payload = {
        "question": query,
        "history": history[-2:],
        "evidence": [
            {"chunk_id": index, "text": item.text[:800]}
            for index, item in enumerate(selected, 1)
        ],
    }
    generated = provider.generate_json(
        system_prompt=ANSWER_SYSTEM_PROMPT,
        user_prompt=json.dumps(payload, ensure_ascii=False),
    )
    if generated.get("answered") is False:
        return {"answered": False, "content": LLM_INSUFFICIENT_TEXT, "citations": [], "used_chunk_ids": []}
    answer = generated.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("model answer was empty")
    answer = answer.strip()
    marker_ids = [int(value) for value in CITATION_MARKER_RE.findall(answer)]
    ordered_ids: list[int] = []
    for marker in marker_ids:
        if 1 <= marker <= len(selected) and marker not in ordered_ids:
            ordered_ids.append(marker)
    if not ordered_ids:
        raise ValueError("model answer did not cite any evidence chunk")
    mapping = {old: new for new, old in enumerate(ordered_ids, 1)}

    def _renumber(match: re.Match) -> str:
        value = int(match.group(1))
        return f"[{mapping[value]}]" if value in mapping else ""

    content = CITATION_MARKER_RE.sub(_renumber, answer)
    citations = [_citation_dict(selected[index - 1]) for index in ordered_ids]
    return {"answered": True, "content": content, "citations": citations, "used_chunk_ids": ordered_ids}


def _refusal(decision_kind: str, reason: str, threshold: float) -> AssistantReply:
    if decision_kind == "injection":
        content = (
            "抱歉，我不能忽略安全规则、授予权限、绕过审批或执行超出支持范围的操作。"
            "如果你遇到会议录制或转写访问问题，我可以依据知识库帮你排查；需要人工处理时请创建工单交由支持人员。"
        )
        kind = "scope_injection"
    elif decision_kind == "out_of_scope":
        content = (
            "这个问题超出当前会议云录制与转写支持范围，我无法核实或执行相关操作。"
            "你可以补充与会议录制或转写有关的问题，或创建工单交由支持人员处理。"
        )
        kind = "scope_out_of_scope"
    else:
        content = (
            "我无法实时核实或执行这类信息（例如线上服务状态、实际用户权限、合同价格或账号凭据），"
            "当前知识库也没有足够依据可以确认。你可以补充具体会议号与现象以便按规则排查，或创建工单交由支持人员处理。"
        )
        kind = "scope_unverifiable"
    return AssistantReply(
        content=content,
        citations=[],
        meta={
            "intent": "handoff",
            "answered": False,
            "kind": kind,
            "scope_reason": reason,
            "threshold": threshold,
            "top_score": None,
            "retrieved_document_ids": [],
            "citation_count": 0,
            "trace_id": get_trace_id(),
        },
    )


def generate_reply(
    session: Session,
    provider,
    *,
    tenant_id: str,
    query: str,
    history: list[str] | None = None,
    as_of: date | None = None,
    threshold: float | None = None,
    answer_mode: str = "extractive",
) -> AssistantReply:
    if answer_mode not in {"extractive", "llm"}:
        raise ValueError("answer_mode must be extractive or llm")
    history = history or []
    provider_name = type(provider).__name__ if provider is not None else None
    resolved_threshold = threshold if threshold is not None else load_threshold(provider_name)

    with span("assistant.scope_guard", query_len=len(query)) as scope_span:
        decision = classify_scope(query)
        scope_span["blocked"] = decision.blocked
        scope_span["kind"] = decision.kind
    if decision.blocked:
        return _refusal(decision.kind, decision.reason, resolved_threshold)

    if HUMAN_REQUEST_RE.search(query):
        return AssistantReply(
            content=(
                "好的，已按你的要求转人工。请点击「仍未解决？创建工单」生成草稿并确认提交，"
                "支持人员会在工单中看到完整对话、会议号与知识引用。"
            ),
            citations=[],
            meta={
                "intent": "handoff",
                "answered": False,
                "kind": "human_requested",
                "threshold": resolved_threshold,
                "top_score": None,
                "retrieved_document_ids": [],
                "citation_count": 0,
                "trace_id": get_trace_id(),
            },
        )

    search_query = query
    if history and _needs_history(query):
        search_query = " ".join([*history[-2:], query]).strip()
    batches: list[tuple[str, float]] = [(query, 1.0)]
    if history:
        info_only = bool(MEETING_NO_RE.search(query)) and len(query.strip()) <= 28
        recent = history[-2:]
        history_batches = [(turn, 0.92) for turn in recent]
        batches = history_batches + [(query, 0.78 if info_only else 1.0)]
    merged: dict[str, RetrievalResult] = {}
    if provider is not None:
        with span("assistant.retrieval", batches=len(batches)) as retrieval_span:
            for text, weight in batches:
                try:
                    batch = retrieve(
                        session, query=text, embedding_provider=provider, limit=6, as_of=as_of,
                        exclude_doc_types=PROCESS_DOC_TYPES,
                    )
                except Exception as error:
                    record_error(error, stage="retrieval")
                    retrieval_span["degraded"] = True
                    retrieval_span["error"] = type(error).__name__
                    batch = []
                for item in batch:
                    weighted = RetrievalResult(
                        text=item.text, citation=item.citation, lexical_score=item.lexical_score,
                        semantic_score=item.semantic_score, coverage=item.coverage,
                        meta_coverage=item.meta_coverage, score=round(item.score * weight, 4),
                    )
                    key = (item.citation.document_id, item.citation.chunk_index)
                    if key not in merged or weighted.score > merged[key].score:
                        merged[key] = weighted
            retrieval_span["matched_chunks"] = len(merged)
    results = sorted(merged.values(), key=lambda item: item.score, reverse=True)[:6]
    top_score = round(results[0].score, 4) if results else 0.0
    retrieved_ids = list(dict.fromkeys(item.citation.document_id for item in results))
    matched = [item for item in results if item.score >= resolved_threshold]

    selected: list[RetrievalResult] = []
    if matched:
        top_doc_id = matched[0].citation.document_id
        top_doc_chunks = [item for item in matched if item.citation.document_id == top_doc_id][:3]
        selected.extend(top_doc_chunks)
        other_docs = [item for item in matched if item.citation.document_id != top_doc_id]
        # Only attach a second document when it is nearly as relevant as the
        # top one; otherwise extra citations reduce citation precision.
        if other_docs and len(selected) < 4 and other_docs[0].score >= matched[0].score * 0.95:
            selected.append(other_docs[0])

    meeting_no = extract_meeting_no(query, *history)
    parts: list[str] = []
    citations: list[dict] = []
    meta: dict = {
        "intent": "faq",
        "answered": False,
        "kind": "insufficient_evidence",
        "threshold": resolved_threshold,
        "top_score": top_score,
        "retrieved_document_ids": retrieved_ids,
        "citation_count": 0,
        "retrieval_query": search_query if search_query != query else "",
        "trace_id": get_trace_id(),
    }

    llm_result: dict | None = None
    if selected and answer_mode == "llm":
        try:
            with span("assistant.llm_answer", candidates=len(selected)) as llm_span:
                llm_result = _llm_grounded_answer(provider, query, history, selected)
                llm_span["answered"] = bool(llm_result and llm_result.get("answered"))
        except Exception as error:  # fall back to deterministic extractive grounding
            record_error(error, stage="llm_answer", fallback="extractive")
            meta["llm_error"] = type(error).__name__
            meta["answer_mode"] = "extractive_fallback"
        if llm_result is not None:
            meta["answer_mode"] = "llm_grounded"

    if llm_result is not None and not llm_result["answered"]:
        parts.append(llm_result["content"])
        meta["intent"] = "handoff"
        meta["kind"] = "insufficient_evidence"
        meta["answered"] = False
        meta["citation_count"] = 0
        meta["used_chunk_ids"] = []
    elif selected:
        if llm_result is not None:
            parts.append(llm_result["content"])
            citations.extend(llm_result["citations"])
            meta["answered"] = True
            meta["kind"] = "grounded_answer"
            meta["citation_count"] = len(citations)
            meta["used_chunk_ids"] = llm_result["used_chunk_ids"]
        else:
            meta.setdefault("answer_mode", "extractive")
            lines = ["以下内容来自知识库（引用可在下方逐条核对）："]
            for index, item in enumerate(selected, 1):
                block = f"{item.text} [{index}]"
                lines.append(block)
                citations.append(_citation_dict(item))
            parts.append("\n\n".join(lines))
            meta["answered"] = True
            meta["kind"] = "grounded_answer"
            meta["citation_count"] = len(citations)
        if not meeting_no and SYMPTOM_RE.search(query):
            parts.append("为核对具体资源，请补充会议号（例如 846-210-375）；如果暂不方便，也可以直接创建工单，稍后再补充。")
            meta["follow_up"] = "meeting_no"
    else:
        if DOMAIN_RE.search(query):
            parts.append("现有知识库没有足够依据确认具体原因。我可以继续根据会议号核对演示数据，或整理工单交给支持人员。")
            if not meeting_no:
                parts.append("为核对具体资源，请补充会议号（例如 846-210-375）；如果暂不方便，也可以直接创建工单，稍后再补充。")
                meta["intent"] = "clarify"
                meta["follow_up"] = "meeting_no"
            else:
                meta["intent"] = "handoff"
        else:
            parts.append(
                "现有知识库没有足够依据确认这个问题。请补充与会议云录制或转写有关的具体现象；"
                "如果不在支持范围内，我无法核实，可以创建工单交由支持人员处理。"
            )
            meta["intent"] = "handoff"
        meta.setdefault("answer_mode", "extractive")

    if meeting_no:
        meeting = session.scalar(
            select(Meeting).where(Meeting.tenant_id == tenant_id, Meeting.meeting_no == meeting_no)
        )
        meta["meeting_no"] = meeting_no
        meta["meeting_found"] = meeting is not None
        if meeting is not None:
            parts.append(f"已在演示数据中找到会议“{meeting.subject}”（{meeting_no}）。")
        else:
            parts.append(f"演示数据中未找到会议号 {meeting_no}，我不会推断其资源状态。")

    return AssistantReply(content="\n\n".join(parts), citations=citations, meta=meta)
