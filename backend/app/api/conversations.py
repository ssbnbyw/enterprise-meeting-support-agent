import re
import secrets
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas.conversations import (
    ConfirmCreate, ConversationRead, DraftRead, DraftUpdate, MessageCreate, MessageRead,
)
from app.api.schemas.tickets import TicketRead
from app.models import Conversation, ConversationMessage, Meeting, Ticket
from app.retrieval.search import retrieve

router = APIRouter(prefix="/conversations", tags=["conversations"])
SessionDependency = Annotated[Session, Depends(get_session)]
DEFAULT_TENANT = "tenant-northstar"


def _sse(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"


def _get_conversation(session: Session, tenant_id: str, conversation_id: str) -> Conversation:
    conversation = session.scalar(select(Conversation).where(
        Conversation.id == conversation_id, Conversation.tenant_id == tenant_id
    ))
    if conversation is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    return conversation


def _read(session: Session, conversation: Conversation) -> dict:
    messages = session.scalars(select(ConversationMessage).where(
        ConversationMessage.conversation_id == conversation.id
    ).order_by(ConversationMessage.created_at, ConversationMessage.id)).all()
    return {"id": conversation.id, "tenant_id": conversation.tenant_id,
            "status": conversation.status, "messages": messages}


@router.post("", response_model=ConversationRead, status_code=201)
def create_conversation(session: SessionDependency, tenant_id: str = DEFAULT_TENANT) -> dict:
    conversation = Conversation(tenant_id=tenant_id)
    session.add(conversation)
    session.flush()
    return _read(session, conversation)


@router.get("/{conversation_id}", response_model=ConversationRead)
def read_conversation(conversation_id: str, session: SessionDependency,
                      tenant_id: str = DEFAULT_TENANT) -> dict:
    return _read(session, _get_conversation(session, tenant_id, conversation_id))


@router.post("/{conversation_id}/messages", response_model=ConversationRead)
def send_message(conversation_id: str, payload: MessageCreate, request: Request, session: SessionDependency,
                 tenant_id: str = DEFAULT_TENANT) -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    if conversation.status == "submitted":
        raise HTTPException(status_code=409, detail="ticket already submitted")
    user_message = ConversationMessage(conversation_id=conversation.id, role="user", content=payload.content)
    session.add(user_message)
    session.flush()
    graph = getattr(request.app.state, "conversation_graph", None)
    if graph is not None:
        graph.invoke({"tenant_id": tenant_id, "conversation_id": conversation.id,
                      "history": [payload.content]},
                     {"configurable": {"thread_id": f"{tenant_id}:{conversation.id}"}})
    meeting_no = re.search(r"\b\d{3}[- ]?\d{3}[- ]?\d{3}\b", payload.content)
    earlier = session.scalars(select(ConversationMessage).where(
        ConversationMessage.conversation_id == conversation.id,
        ConversationMessage.role == "user")).all()
    if not meeting_no:
        for message in earlier:
            meeting_no = re.search(r"\b\d{3}[- ]?\d{3}[- ]?\d{3}\b", message.content)
            if meeting_no:
                break
    provider = getattr(request.app.state, "model_provider", None)
    citations: list[dict] = []
    in_scope = any(word in payload.content for word in ("会议", "录制", "转写", "工单", "权限", "分享"))
    answer = "我可以协助排查会议云录制和转写的访问与可用性。请描述遇到的问题；如果涉及具体会议，请提供会议号或大致时间。"
    if not in_scope:
        answer = "这个问题超出当前会议云录制与转写支持范围，我无法核实或执行相关操作。你可以补充与会议录制/转写有关的问题，或创建工单交由支持人员处理。"
    elif provider is not None:
        try:
            results = retrieve(session, query=payload.content, embedding_provider=provider, limit=3)
        except Exception:
            results = []
        relevant = [item for item in results if item.score >= 0.38]
        if relevant:
            answer = "根据当前知识库，" + "；".join(item.text for item in relevant[:2])
            citations = [{"document_id": item.citation.document_id, "title": item.citation.title,
                          "source_url": item.citation.source_url,
                          "source_version": item.citation.source_version,
                          "chunk_index": item.citation.chunk_index} for item in relevant]
            answer += "\n\n若仍未解决，可以创建工单，我会把这段对话和引用一并带入草稿。"
        else:
            answer = "现有知识库没有足够依据确认具体原因。我可以继续根据会议号核对合成演示数据，或整理工单交给支持人员。"
    if in_scope and any(word in payload.content for word in ("会议", "转写", "录制", "工单")) and not meeting_no:
        answer += "\n\n为核对具体资源，请补充会议号（例如 846-210-375）；你也可以直接创建工单，稍后再补充。"
    elif meeting_no:
        normalized_no = meeting_no.group(0).replace(" ", "-")
        meeting = session.scalar(select(Meeting).where(Meeting.tenant_id == tenant_id,
                                                       Meeting.meeting_no == normalized_no))
        answer += (f"\n\n已在演示数据中找到会议“{meeting.subject}”（{normalized_no}）。" if meeting
                   else f"\n\n演示数据中未找到会议号 {normalized_no}，我不会推断其资源状态。")
    session.add(ConversationMessage(conversation_id=conversation.id, role="assistant",
                                    content=answer, citations=citations))
    return _read(session, conversation)


@router.post("/{conversation_id}/messages/stream", response_class=StreamingResponse)
def stream_message(conversation_id: str, payload: MessageCreate, request: Request,
                   session: SessionDependency, tenant_id: str = DEFAULT_TENANT) -> StreamingResponse:
    def events():
        yield _sse("status", {"status": "retrieving", "conversation_id": conversation_id})
        try:
            result = send_message(conversation_id, payload, request, session, tenant_id)
            session.commit()
            messages = [MessageRead.model_validate(item).model_dump(mode="json") for item in result["messages"]]
            yield _sse("message", {"messages": messages})
            yield _sse("completed", {"status": result["status"], "conversation_id": conversation_id})
        except HTTPException as error:
            session.rollback()
            yield _sse("error", {"code": f"conversation_http_{error.status_code}"})
        except Exception:
            session.rollback()
            yield _sse("error", {"code": "conversation_processing_failed"})

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.post("/{conversation_id}/draft", response_model=DraftRead)
def create_draft(conversation_id: str, session: SessionDependency,
                 tenant_id: str = DEFAULT_TENANT) -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    if conversation.status == "submitted":
        raise HTTPException(status_code=409, detail="ticket already submitted")
    messages = session.scalars(select(ConversationMessage).where(
        ConversationMessage.conversation_id == conversation.id,
        ConversationMessage.role == "user").order_by(ConversationMessage.created_at)).all()
    if not messages:
        raise HTTPException(status_code=422, detail="请先描述遇到的问题")
    description = "\n".join(f"用户：{item.content}" for item in messages)
    last = messages[-1].content
    meeting_no_match = re.search(r"\b\d{3}[- ]?\d{3}[- ]?\d{3}\b", description)
    category = "转写可用性" if "转写" in description else "录制状态" if "录制" in description else "访问权限"
    draft = {"title": last[:60], "description": description, "category": category,
             "priority": "normal", "meeting_no": meeting_no_match.group(0).replace(" ", "-") if meeting_no_match else "",
             "meeting_no_source": "用户原话" if meeting_no_match else "待补充",
             "resource": "转写" if "转写" in description else "云录制",
             "tried_steps": "", "category_source": "Agent 建议，待用户确认",
             "citations": [citation for item in session.scalars(select(ConversationMessage).where(
                 ConversationMessage.conversation_id == conversation.id)) for citation in item.citations],
             "conversation_id": conversation.id}
    related_statement = select(Ticket).where(
        Ticket.tenant_id == tenant_id,
        Ticket.status.not_in(["resolved"]),
        or_(Ticket.conversation_id == conversation.id,
            Ticket.meeting_id == session.scalar(select(Meeting.id).where(
                Meeting.tenant_id == tenant_id,
                Meeting.meeting_no == meeting_no_match.group(0).replace(" ", "-")
            )) if meeting_no_match else False),
    )
    draft["related_tickets"] = [{"id": ticket.id, "title": ticket.title, "status": ticket.status}
                                for ticket in session.scalars(related_statement).all()]
    conversation.draft = draft
    conversation.confirmation_token = secrets.token_urlsafe(24)
    conversation.status = "draft"
    session.flush()
    return {"draft": draft, "confirmation_token": conversation.confirmation_token}


@router.patch("/{conversation_id}/draft", response_model=DraftRead)
def edit_draft(conversation_id: str, payload: DraftUpdate, session: SessionDependency,
               tenant_id: str = DEFAULT_TENANT) -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    if not conversation.draft or conversation.status == "submitted":
        raise HTTPException(status_code=409, detail="draft is not editable")
    conversation.draft = {**conversation.draft, **payload.model_dump()}
    session.flush()
    return {"draft": conversation.draft, "confirmation_token": conversation.confirmation_token}


@router.delete("/{conversation_id}/draft", status_code=204)
def cancel_draft(conversation_id: str, session: SessionDependency,
                 tenant_id: str = DEFAULT_TENANT) -> None:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    if conversation.status == "submitted":
        raise HTTPException(status_code=409, detail="submitted ticket cannot be cancelled")
    conversation.draft = None
    conversation.confirmation_token = None
    conversation.status = "active"


@router.post("/{conversation_id}/draft/associate/{ticket_id}")
def associate_related_ticket(conversation_id: str, ticket_id: str, session: SessionDependency,
                             tenant_id: str = DEFAULT_TENANT) -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    ticket = session.scalar(select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == tenant_id))
    if ticket is None:
        raise HTTPException(status_code=404, detail="ticket not found")
    if ticket.status == "resolved":
        raise HTTPException(status_code=409, detail="resolved ticket cannot be associated")
    if not conversation.draft:
        raise HTTPException(status_code=409, detail="draft is not available")
    conversation.draft = {**conversation.draft, "ticket_id": ticket.id}
    conversation.status = "submitted"
    return {"ticket": TicketRead.model_validate(ticket), "associated": True}


@router.post("/{conversation_id}/confirm", status_code=201)
def confirm_draft(conversation_id: str, payload: ConfirmCreate, session: SessionDependency,
                  tenant_id: str = DEFAULT_TENANT,
                  idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=128)] = "") -> dict:
    conversation = _get_conversation(session, tenant_id, conversation_id)
    existing_ticket = session.scalar(select(Ticket).where(Ticket.conversation_id == conversation.id))
    if existing_ticket is not None:
        conversation.status = "submitted"
        conversation.draft = {**(conversation.draft or {}), "ticket_id": existing_ticket.id}
        return {"ticket": TicketRead.model_validate(existing_ticket), "created": False}
    if conversation.status == "submitted" and conversation.draft and conversation.draft.get("ticket_id"):
        ticket = session.get(Ticket, conversation.draft["ticket_id"])
        if ticket:
            return {"ticket": TicketRead.model_validate(ticket), "created": False}
    if conversation.status != "draft" or not secrets.compare_digest(conversation.confirmation_token or "", payload.confirmation_token):
        raise HTTPException(status_code=403, detail="有效的工单确认凭证是必需的")
    meeting_id = None
    meeting_no = conversation.draft.get("meeting_no", "").strip()
    if meeting_no and not re.fullmatch(r"\d{3}-\d{3}-\d{3}", meeting_no):
        raise HTTPException(status_code=422, detail="会议号格式应为 000-000-000")
    if meeting_no:
        meeting = session.scalar(select(Meeting).where(Meeting.tenant_id == tenant_id,
            Meeting.meeting_no == meeting_no))
        if meeting is None:
            raise HTTPException(status_code=422, detail="会议号未在当前租户演示数据中找到")
        meeting_id = meeting.id
    claimed = session.execute(update(Conversation).where(
        Conversation.id == conversation.id,
        Conversation.tenant_id == tenant_id,
        Conversation.status == "draft",
        Conversation.confirmation_token == payload.confirmation_token,
    ).values(status="creating"))
    if claimed.rowcount != 1:
        existing_ticket = session.scalar(select(Ticket).where(Ticket.conversation_id == conversation.id))
        if existing_ticket is not None:
            return {"ticket": TicketRead.model_validate(existing_ticket), "created": False}
        raise HTTPException(status_code=409, detail="工单草稿正在提交或已失效")
    ticket = Ticket(tenant_id=tenant_id, meeting_id=meeting_id, conversation_id=conversation.id,
                    title=conversation.draft["title"],
                    description=conversation.draft["description"], category=conversation.draft["category"],
                    priority=conversation.draft["priority"])
    session.add(ticket)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        existing_ticket = session.scalar(select(Ticket).where(Ticket.conversation_id == conversation_id))
        if existing_ticket is not None and existing_ticket.tenant_id == tenant_id:
            return {"ticket": TicketRead.model_validate(existing_ticket), "created": False}
        raise
    conversation.status = "submitted"
    conversation.draft = {**conversation.draft, "ticket_id": ticket.id, "idempotency_key": idempotency_key}
    return {"ticket": TicketRead.model_validate(ticket), "created": True}
