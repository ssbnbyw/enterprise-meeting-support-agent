"""Build an editable ticket draft from a conversation and its citations."""
from __future__ import annotations

import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Conversation, ConversationMessage, Meeting, Ticket
from app.services.assistant import MEETING_NO_RE, extract_meeting_no

CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("转写可用性", ("转写", "逐字稿", "字幕", "纪要")),
    ("访问权限", ("权限", "申请", "审批", "分享", "访问", "链接", "看不到", "打不开", "无法查看")),
    ("账户/企业设置", ("管理员", "企业设置", "锁定", "存储", "容量", "空间", "账户", "到期", "续费", "storage", "配额")),
    ("录制状态", ("处理中", "生成失败", "没生成", "没出现", "录制状态", "刚结束", "录制失败")),
)

TRIED_STEPS_RE = re.compile(r"[^。；;\n]*(?:已尝试|尝试过|试过|重试|重新登录|重新打开|退出|刷新|重新进入|换了|重启)[^。；;\n]*")


def classify_category(text: str) -> str:
    for category, keywords in CATEGORY_RULES:
        if any(keyword in text.lower() for keyword in keywords):
            return category
    return "其他"


def suggest_priority(text: str) -> str:
    if any(keyword in text for keyword in ("紧急", "正在进行", "马上开会", "立刻", "马上开始")):
        return "urgent"
    if any(keyword in text for keyword in ("全部", "所有", "整场", "整个企业", "全员")):
        return "high"
    return "normal"


def extract_tried_steps(text: str) -> str:
    matches: list[str] = []
    for match in TRIED_STEPS_RE.finditer(text):
        cleaned = match.group(0).strip(" ，,。；;")
        if cleaned and cleaned not in matches:
            matches.append(cleaned)
    return "；".join(matches)[:500]


def build_ticket_draft(session: Session, *, tenant_id: str, conversation: Conversation) -> dict:
    user_messages = session.scalars(
        select(ConversationMessage)
        .where(
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.role == "user",
        )
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
    ).all()
    if not user_messages:
        raise ValueError("请先描述遇到的问题")
    description = "\n".join(f"用户：{item.content}" for item in user_messages)
    combined = "\n".join(item.content for item in user_messages)
    last = user_messages[-1].content.strip()
    meeting_no_match = MEETING_NO_RE.search(combined)
    meeting_no = (
        f"{meeting_no_match.group(1)}-{meeting_no_match.group(2)}-{meeting_no_match.group(3)}"
        if meeting_no_match else ""
    )
    in_last = bool(MEETING_NO_RE.search(last))
    meeting_no_source = ("用户原话" if in_last else "对话上下文") if meeting_no else "待补充"

    title_candidates = [
        item.content.strip() for item in user_messages
        if len(item.content.strip()) > 4 and not MEETING_NO_RE.fullmatch(item.content.strip())
    ]
    title = (title_candidates[-1] if title_candidates else last)[:60]
    category = classify_category(combined)
    resource = "转写" if any(word in combined for word in ("转写", "逐字稿", "字幕", "纪要")) else (
        "云录制" if any(word in combined for word in ("录制", "回放", "视频")) else "会议资源"
    )
    all_messages = session.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.conversation_id == conversation.id)
        .order_by(ConversationMessage.created_at, ConversationMessage.id)
    ).all()
    citations: list[dict] = []
    seen: set[tuple] = set()
    for message in all_messages:
        for citation in message.citations or []:
            key = (citation.get("document_id"), citation.get("chunk_index"))
            if key not in seen:
                seen.add(key)
                citations.append(citation)

    meeting_id = None
    if meeting_no:
        meeting = session.scalar(
            select(Meeting).where(Meeting.tenant_id == tenant_id, Meeting.meeting_no == meeting_no)
        )
        meeting_id = meeting.id if meeting is not None else None
    related_statement = select(Ticket).where(
        Ticket.tenant_id == tenant_id,
        Ticket.status.not_in(["resolved"]),
        or_(
            Ticket.conversation_id == conversation.id,
            Ticket.meeting_id == meeting_id if meeting_id else False,
        ),
    )
    draft = {
        "title": title,
        "description": description,
        "category": category,
        "priority": suggest_priority(combined),
        "meeting_no": meeting_no,
        "meeting_no_source": meeting_no_source,
        "resource": resource,
        "tried_steps": extract_tried_steps(combined),
        "category_source": "Agent 建议，待用户确认",
        "citations": citations,
        "conversation_id": conversation.id,
        "related_tickets": [
            {"id": ticket.id, "title": ticket.title, "status": ticket.status}
            for ticket in session.scalars(related_statement).all()
        ],
    }
    return draft
