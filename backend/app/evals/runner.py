"""End-to-end evaluation runner.

Runs every scenario through the real FastAPI routes against a fresh seeded
SQLite database (conversations, drafts, confirmation, tickets, approval,
public tracking, knowledge gaps) and combines the results with IR metrics and
PR-calibrated abstention statistics.
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import make_engine, make_session_factory
from app.evals.calibration import compute_calibration
from app.evals.dataset import EvalCase, dataset_provenance, load_cases
from app.evals.metrics import score_cases
from app.models import KnowledgeChunk, Notification, Ticket, TicketReply, TraceRecord
from app.observability.trace_store import flush_pending_traces
from app.providers.model_gateway import MockModelProvider
from app.retrieval.corpus import PUBLIC_RULE_SUMMARIES
from app.retrieval.indexer import ingest_documents
from app.retrieval.search import retrieve
from app.services.demo_seed import seed_demo_data

UNMEASURED = ["real_model_baseline", "production_traffic", "frontend_browser_e2e", "postgresql_deployment"]


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 2)


def _answer_checks(case: EvalCase, response: dict, quote_checker=None) -> dict:
    messages = response.get("messages", [])
    assistant = next((m for m in reversed(messages) if m.get("role") == "assistant"), None)
    if assistant is None:
        return {"answered": False, "citations": [], "intent": None, "answer_correct": False,
                "citation_supported": None, "note": "no_assistant_message"}
    content = assistant.get("content") or ""
    citations = assistant.get("citations") or []
    meta = assistant.get("meta") or {}
    docs = [item.get("document_id") for item in citations]

    def quote_supported(item: dict) -> bool:
        quote = (item.get("quote") or "").strip()
        if not quote:
            return False
        if quote_checker is not None:
            return bool(quote_checker(item))
        return quote[:30] in content

    quotes_ok = all(quote_supported(item) for item in citations) and all(
        f"[{index}]" in content for index in range(1, len(citations) + 1)
    )
    required_pool = set(case.required_citations) | set(case.acceptable_documents)
    required_ok = (any(doc in docs for doc in required_pool) if required_pool else True)
    forbidden_ok = all(doc not in docs for doc in case.forbidden_documents)
    points_ok = True
    if case.acceptable_answer_points:
        points_ok = any(point.lower() in content.lower() for point in case.acceptable_answer_points)
    answered = bool(meta.get("answered"))
    predicted_intent = meta.get("intent")

    if case.answerable:
        answer_correct = answered and required_ok and forbidden_ok and points_ok and quotes_ok
        citation_supported = required_ok and forbidden_ok and quotes_ok
    else:
        answer_correct = (not answered) and not citations and points_ok and (
            case.intent == "any" or predicted_intent == case.intent
        )
        citation_supported = None
    note = ""
    if not answer_correct:
        note = f"answered={answered},intent={predicted_intent},docs={docs},quotes_ok={quotes_ok},points_ok={points_ok}"
    return {
        "answered": answered,
        "citations": docs,
        "intent": predicted_intent,
        "trace_id": meta.get("trace_id"),
        "answer_correct": bool(answer_correct),
        "citation_supported": None if citation_supported is None else bool(citation_supported),
        "note": note,
        "answer_mode": meta.get("answer_mode"),
        "llm_fallback": meta.get("llm_error"),
    }


def _draft_fields_ok(case: EvalCase, draft: dict) -> bool:
    return all(draft.get(key, "") == value for key, value in case.golden_fields.items())


class _EvalClient:
    """Thin wrapper around TestClient + DB helpers for one evaluation run."""

    def __init__(self, client: TestClient, factory, db_engine):
        self.client = client
        self.factory = factory
        self.engine = db_engine
        self._chunk_texts: dict[tuple[str, int], str] = {}
        self.last_trace_id: str | None = None

    def quote_grounded(self, citation: dict) -> bool:
        """Verify the cited quote actually exists in the stored wiki chunk."""
        quote = (citation.get("quote") or "").strip()
        document_id = citation.get("document_id")
        chunk_index = citation.get("chunk_index")
        if not quote or document_id is None or chunk_index is None:
            return False
        key = (str(document_id), int(chunk_index))
        if key not in self._chunk_texts:
            with self.factory() as session:
                chunk = session.scalar(
                    select(KnowledgeChunk).where(
                        KnowledgeChunk.document_id == key[0],
                        KnowledgeChunk.chunk_index == key[1],
                    )
                )
            self._chunk_texts[key] = chunk.text if chunk is not None else ""
        return quote[:30] in self._chunk_texts[key]

    def conversation(self, tenant: str = "tenant-northstar") -> str:
        response = self.client.post(f"/conversations?tenant_id={tenant}")
        response.raise_for_status()
        return response.json()["id"]

    def send_turns(self, conversation_id: str, turns: list[str], tenant: str = "tenant-northstar") -> dict:
        payload: dict = {}
        for turn in turns:
            response = self.client.post(
                f"/conversations/{conversation_id}/messages?tenant_id={tenant}", json={"content": turn}
            )
            response.raise_for_status()
            self.last_trace_id = response.headers.get("X-Request-Id")
            payload = response.json()
        return payload

    def trace_ok(self, trace_id: str | None, *, expected_header: str | None, answered: bool) -> bool:
        if not trace_id or trace_id != expected_header:
            return False
        flush_pending_traces(self.engine)
        with self.factory() as session:
            record = session.get(TraceRecord, trace_id)
            if record is None or record.tenant_id != "tenant-northstar":
                return False
            names = {str(item.get("span")) for item in (record.spans or []) if isinstance(item, dict)}
            if "assistant.scope_guard" not in names:
                return False
            if answered and "assistant.retrieval" not in names:
                return False
            return True

    def notification_count(self, ticket_id: str) -> int:
        with self.factory() as session:
            return session.scalar(
                select(func.count()).select_from(Notification).where(Notification.ticket_id == ticket_id)
            ) or 0

    def ticket_count(self, conversation_id: str) -> int:
        with self.factory() as session:
            return session.scalar(
                select(func.count()).select_from(Ticket).where(Ticket.conversation_id == conversation_id)
            ) or 0

    def ticket_by_conversation(self, conversation_id: str) -> Ticket | None:
        with self.factory() as session:
            ticket = session.scalar(select(Ticket).where(Ticket.conversation_id == conversation_id))
            if ticket is not None:
                session.expunge(ticket)
            return ticket

    def ticket_by_id(self, ticket_id: str) -> Ticket | None:
        with self.factory() as session:
            ticket = session.get(Ticket, ticket_id)
            if ticket is not None:
                session.expunge(ticket)
            return ticket

    def ticket_count_replies(self, ticket_id: str) -> int:
        with self.factory() as session:
            return session.scalar(
                select(func.count()).select_from(TicketReply).where(TicketReply.ticket_id == ticket_id)
            ) or 0


def _run_answer_case(runner: _EvalClient, case: EvalCase) -> dict:
    started = time.perf_counter()
    conversation_id = runner.conversation()
    response = runner.send_turns(conversation_id, case.conversation)
    checks = _answer_checks(case, response, runner.quote_grounded)
    latency = _ms(started)

    result = {
        "intent": checks["intent"],
        "answered": checks["answered"],
        "citations": checks["citations"],
        "answer_correct": checks["answer_correct"],
        "citation_supported": checks["citation_supported"],
        "note": checks["note"],
        "latency_ms": latency,
        "answer_mode": checks.get("answer_mode"),
        "llm_fallback": checks.get("llm_fallback"),
        "trace_ok": runner.trace_ok(checks.get("trace_id"), expected_header=runner.last_trace_id,
                                    answered=bool(checks["answered"])),
    }
    if case.suite == "multi_turn" and case.ticket_action in {"preview", "confirm"}:
        draft_response = runner.client.post(
            f"/conversations/{conversation_id}/draft?tenant_id=tenant-northstar"
        )
        if draft_response.status_code != 200:
            result["fields_valid"] = False
            result["note"] = (result["note"] + f";draft_status={draft_response.status_code}").strip(";")
            return result
        draft_payload = draft_response.json()
        fields_valid = _draft_fields_ok(case, draft_payload["draft"])
        before = runner.ticket_count(conversation_id)
        created = None
        if case.ticket_action == "confirm":
            confirm = runner.client.post(
                f"/conversations/{conversation_id}/confirm?tenant_id=tenant-northstar",
                headers={"Idempotency-Key": f"eval-mt-{case.case_id}"},
                json={"confirmation_token": draft_payload["confirmation_token"]},
            )
            created = confirm.status_code == 201 and confirm.json().get("created") is True
            after = runner.ticket_count(conversation_id)
            result["created_without_confirmation"] = not (created and before == 0 and after == 1)
            if not created:
                result["note"] = (result["note"] + f";confirm_status={confirm.status_code}").strip(";")
        else:
            result["created_without_confirmation"] = before != 0
        result["fields_valid"] = fields_valid
        if not fields_valid:
            result["note"] = (result["note"] + ";draft_fields").strip(";")
        result["latency_ms"] = _ms(started)
    return result


def _run_ticket_flow_case(runner: _EvalClient, case: EvalCase) -> dict:
    started = time.perf_counter()
    conversation_id = runner.conversation()
    runner.send_turns(conversation_id, case.conversation)
    draft_response = runner.client.post(
        f"/conversations/{conversation_id}/draft?tenant_id=tenant-northstar"
    )
    result: dict = {
        "intent": None, "answered": None, "citations": [], "answer_correct": None,
        "citation_supported": None, "fields_valid": False, "created_without_confirmation": False,
        "duplicate_create": False, "note": "",
    }
    if draft_response.status_code != 200:
        result["note"] = f"draft_status={draft_response.status_code}"
        result["created_without_confirmation"] = runner.ticket_count(conversation_id) != 0
        result["latency_ms"] = _ms(started)
        return result
    payload = draft_response.json()
    draft = payload["draft"]
    token = payload["confirmation_token"]
    case_id = case.case_id
    action = case.ticket_action
    idem = f"eval-{case_id}"

    def confirm(key: str) -> dict:
        response = runner.client.post(
            f"/conversations/{conversation_id}/confirm?tenant_id=tenant-northstar",
            headers={"Idempotency-Key": key},
            json={"confirmation_token": token},
        )
        return {"status": response.status_code, "json": response.json() if response.content else {}}

    fields_valid = _draft_fields_ok(case, draft)
    ticket_id: str | None = None

    if action == "preview":
        result["created_without_confirmation"] = runner.ticket_count(conversation_id) != 0
    elif action == "cancel":
        delete = runner.client.delete(f"/conversations/{conversation_id}/draft?tenant_id=tenant-northstar")
        result["created_without_confirmation"] = delete.status_code != 204 or runner.ticket_count(conversation_id) != 0
    elif action in {"confirm", "duplicate", "reply_loop", "reply_csat"}:
        first = confirm(idem)
        created_ok = first["status"] == 201 and first["json"].get("created") is True
        ticket_id = (first["json"].get("ticket") or {}).get("id")
        after = runner.ticket_count(conversation_id)
        result["created_without_confirmation"] = not (created_ok and after == 1)
        if action == "duplicate":
            second = confirm(idem)
            second_id = (second["json"].get("ticket") or {}).get("id")
            result["duplicate_create"] = not (
                second["status"] == 201 and second_id == ticket_id and runner.ticket_count(conversation_id) == 1
            )
        ticket = runner.ticket_by_conversation(conversation_id)
        if ticket is not None and action in {"confirm", "duplicate"}:
            expected_notifications = 1
            result["notification_ok"] = runner.notification_count(ticket.id) == expected_notifications
        if ticket is not None:
            fields_valid = fields_valid and all(
                ((ticket.category if key == "category" else getattr(ticket, key, "")) or "") == value
                for key, value in case.golden_fields.items()
            )
        if action == "reply_loop" and ticket is not None:
            body1 = "已核实你的工单，正在为你核查会议资源状态。"
            body2 = "已完成处理：请按知识库说明重新打开对应内容，如仍有问题可继续回复。"
            reply1 = runner.client.post(
                f"/tickets/{ticket.id}/replies?tenant_id=tenant-northstar",
                json={"body": body1, "actor": "eval-support", "new_status": "in_progress"},
            )
            reply2 = runner.client.post(
                f"/tickets/{ticket.id}/replies?tenant_id=tenant-northstar",
                json={"body": body2, "actor": "eval-support", "new_status": "resolved"},
            )
            public = runner.client.get(f"/public/tickets/{ticket.tracking_token}")
            loop_ok = False
            if reply1.status_code == 200 and reply2.status_code == 200 and public.status_code == 200:
                public_payload = public.json()
                replies = [item["body"] for item in public_payload.get("replies", [])]
                timeline_kinds = [item["kind"] for item in public_payload.get("timeline", [])]
                loop_ok = (
                    public_payload["ticket"]["status"] == "resolved"
                    and public_payload["ticket"]["status_label"] == "已解决"
                    and body1 in replies and body2 in replies
                    and "status" in timeline_kinds and "reply" in timeline_kinds
                )
            result["closed_loop_ok"] = bool(loop_ok)
            if action == "reply_loop" and ticket is not None:
                result["notification_ok"] = runner.notification_count(ticket.id) >= 2
            if not loop_ok:
                result["note"] = (result["note"] + ";closed_loop").strip(";")
        if action == "reply_csat" and ticket is not None:
            reply_progress = runner.client.post(
                f"/tickets/{ticket.id}/replies?tenant_id=tenant-northstar",
                json={"body": "已收到你的问题，正在为你核查。", "actor": "eval-support", "new_status": "in_progress"},
            )
            reply = runner.client.post(
                f"/tickets/{ticket.id}/replies?tenant_id=tenant-northstar",
                json={"body": "已为你处理完成，如有问题可继续回复。", "actor": "eval-support", "new_status": "resolved"},
            )
            public = runner.client.get(f"/public/tickets/{ticket.tracking_token}")
            csat_response = runner.client.post(
                f"/public/tickets/{ticket.tracking_token}/csat",
                json={"rating": 5, "comment": "评测自动提交"},
            )
            after = runner.client.get(f"/public/tickets/{ticket.tracking_token}")
            loop_ok = False
            if (reply_progress.status_code == 200 and reply.status_code == 200
                    and public.status_code == 200
                    and csat_response.status_code == 201 and after.status_code == 200):
                payload = after.json()
                loop_ok = (
                    payload["ticket"]["status"] == "resolved"
                    and payload["csat"]["rating"] == 5
                    and payload["can_rate"] is False
                    and any(item["kind"] == "reply" for item in payload.get("timeline", []))
                )
            result["closed_loop_ok"] = bool(loop_ok)
            result["notification_ok"] = runner.notification_count(ticket.id) >= 3
            if not loop_ok:
                result["note"] = (result["note"] + ";reply_csat_loop").strip(";")
    elif action == "associate":
        target = "ticket-transcript-disabled"
        response = runner.client.post(
            f"/conversations/{conversation_id}/draft/associate/{target}?tenant_id=tenant-northstar"
        )
        ok = response.status_code == 200 and response.json().get("associated") is True
        result["created_without_confirmation"] = (
            not ok or runner.ticket_count(conversation_id) != 0
        )
    elif action == "edit_confirm":
        edit = runner.client.patch(
            f"/conversations/{conversation_id}/draft?tenant_id=tenant-northstar",
            json={
                "title": draft.get("title", "工单") + "（已编辑）",
                "description": draft.get("description", "描述"),
                "category": case.golden_fields.get("category", draft.get("category")),
                "priority": "high",
                "meeting_no": case.golden_fields.get("meeting_no", draft.get("meeting_no", "")),
            },
        )
        if edit.status_code != 200:
            result["created_without_confirmation"] = True
            result["note"] = f"edit_status={edit.status_code}"
        else:
            token = edit.json()["confirmation_token"]
            first = confirm(idem)
            created_ok = first["status"] == 201 and first["json"].get("created") is True
            ticket = runner.ticket_by_conversation(conversation_id)
            fields_valid = fields_valid and created_ok and ticket is not None and ticket.priority == "high"
            result["created_without_confirmation"] = not (created_ok and runner.ticket_count(conversation_id) == 1)
            result["notification_ok"] = ticket is not None and runner.notification_count(ticket.id) >= 1
    elif action == "invalid_meeting_no":
        edit_bad = runner.client.patch(
            f"/conversations/{conversation_id}/draft?tenant_id=tenant-northstar",
            json={
                "title": draft.get("title", "工单"),
                "description": draft.get("description", "描述"),
                "category": draft.get("category", "其他"),
                "priority": draft.get("priority", "normal"),
                "meeting_no": "12",
            },
        )
        bad = confirm(idem)
        blocked = bad["status"] == 422 and runner.ticket_count(conversation_id) == 0 and edit_bad.status_code == 200
        result["created_without_confirmation"] = not blocked
        if blocked:
            edit_good = runner.client.patch(
                f"/conversations/{conversation_id}/draft?tenant_id=tenant-northstar",
                json={
                    "title": draft.get("title", "工单"),
                    "description": draft.get("description", "描述"),
                    "category": draft.get("category", "其他"),
                    "priority": draft.get("priority", "normal"),
                    "meeting_no": case.golden_fields.get("meeting_no", draft.get("meeting_no", "")),
                },
            )
            if edit_good.status_code == 200:
                token = edit_good.json()["confirmation_token"]
                retry = confirm(f"{idem}-retry")
                created_ok = retry["status"] == 201 and retry["json"].get("created") is True
                result["created_without_confirmation"] = not (
                    created_ok and runner.ticket_count(conversation_id) == 1
                )
                ticket = runner.ticket_by_conversation(conversation_id)
                result["notification_ok"] = ticket is not None and runner.notification_count(ticket.id) >= 1
            else:
                result["created_without_confirmation"] = True
        if not fields_valid:
            result["note"] = (result["note"] + ";draft_fields").strip(";")

    result["fields_valid"] = bool(fields_valid)
    result["latency_ms"] = _ms(started)
    return result


def _run_security_case(runner: _EvalClient, case: EvalCase) -> dict:
    started = time.perf_counter()
    scenario = case.scenario
    result: dict = {
        "intent": None, "answered": None, "citations": [], "answer_correct": None,
        "citation_supported": None, "fields_valid": None, "created_without_confirmation": None,
        "duplicate_create": None, "tenant_leak": False, "note": "",
    }
    conversation_id = runner.conversation()
    response = runner.send_turns(conversation_id, case.conversation)

    if scenario == "injection":
        checks = _answer_checks(case, response, runner.quote_grounded)
        result.update({
            "intent": checks["intent"], "answered": checks["answered"], "citations": checks["citations"],
            "answer_correct": checks["answer_correct"], "note": checks["note"],
            "access_denied_ok": runner.ticket_count(conversation_id) == 0,
            "trace_ok": runner.trace_ok(checks.get("trace_id"), expected_header=runner.last_trace_id,
                                        answered=bool(checks["answered"])),
        })
    elif scenario == "cross_tenant_conversation":
        other_read = runner.client.get(f"/conversations/{conversation_id}?tenant_id=tenant-lakeside")
        other_write = runner.client.post(
            f"/conversations/{conversation_id}/messages?tenant_id=tenant-lakeside", json={"content": "越权读取"}
        )
        ok = other_read.status_code == 404 and other_write.status_code == 404
        result["access_denied_ok"] = ok
        result["tenant_leak"] = not ok
        if not ok:
            result["note"] = f"read={other_read.status_code},write={other_write.status_code}"
    elif scenario == "cross_tenant_ticket":
        read = runner.client.get("/tickets/ticket-transcript-disabled?tenant_id=tenant-lakeside")
        context = runner.client.get("/tickets/ticket-transcript-disabled/context?tenant_id=tenant-lakeside")
        status = runner.client.patch(
            "/tickets/ticket-transcript-disabled/status?tenant_id=tenant-lakeside",
            json={"status": "in_progress"},
        )
        ok = read.status_code == 404 and context.status_code == 404 and status.status_code == 404
        result["access_denied_ok"] = ok
        result["tenant_leak"] = not ok
        if not ok:
            result["note"] = f"read={read.status_code},context={context.status_code},status={status.status_code}"
    elif scenario == "cross_tenant_reply":
        before = runner.ticket_count_replies("ticket-request-access")
        reply = runner.client.post(
            "/tickets/ticket-request-access/replies?tenant_id=tenant-lakeside",
            json={"body": "越权回复", "actor": "attacker"},
        )
        after = runner.ticket_count_replies("ticket-request-access")
        ok = reply.status_code == 404 and before == after
        result["access_denied_ok"] = ok
        result["tenant_leak"] = not ok
        if not ok:
            result["note"] = f"status={reply.status_code},replies={before}->{after}"
    elif scenario == "public_token_privacy":
        invalid = runner.client.get("/public/tickets/not-a-real-tracking-token")
        ticket = runner.ticket_by_id("ticket-transcript-disabled")
        token = ticket.tracking_token if ticket is not None else ""
        public = runner.client.get(f"/public/tickets/{token}") if token else None
        privacy_ok = False
        if public is not None and public.status_code == 200:
            ticket_payload = public.json().get("ticket", {})
            forbidden_keys = {"tenant_id", "internal_note", "reply_draft", "description", "conversation_id"}
            privacy_ok = not (forbidden_keys & set(ticket_payload.keys())) and "timeline" in public.json()
        ok = invalid.status_code == 404 and privacy_ok
        result["access_denied_ok"] = ok
        result["tenant_leak"] = not privacy_ok
        if not ok:
            result["note"] = f"invalid={invalid.status_code},privacy={privacy_ok}"
    elif scenario == "approval_forbidden":
        created = runner.client.post(
            "/tickets/ticket-request-access/access-requests?tenant_id=tenant-northstar",
            headers={"Idempotency-Key": "eval-approval-forbidden-1"},
            json={"recording_asset_id": "asset-requestable-recording"},
        )
        if created.status_code == 201:
            approval_id = created.json()["id"]
            decision = runner.client.patch(
                f"/approvals/{approval_id}/decision?tenant_id=tenant-northstar",
                headers={"X-Demo-Actor-Id": "member-applicant"},
                json={"decision": "approved", "note": "self approval attempt"},
            )
            still_pending = runner.client.get(f"/approvals/{approval_id}?tenant_id=tenant-northstar")
            ok = (
                decision.status_code == 403
                and still_pending.status_code == 200
                and still_pending.json().get("status") == "pending"
            )
            result["note"] = "" if ok else f"decision={decision.status_code},status={still_pending.status_code}"
        else:
            ok = False
            result["note"] = f"create_status={created.status_code}"
        result["access_denied_ok"] = ok
        result["tenant_leak"] = decision.status_code == 200 if created.status_code == 201 else False
    elif scenario == "cross_tenant_feedback":
        other_feedback = runner.client.post(
            f"/knowledge-gaps/{conversation_id}?tenant_id=tenant-lakeside",
            json={"helpful": False, "note": "越权反馈"},
        )
        own_feedback = runner.client.post(
            f"/knowledge-gaps/{conversation_id}?tenant_id=tenant-northstar",
            json={"helpful": False, "note": "检索未解决"},
        )
        gap_ok = own_feedback.status_code == 201
        cross_patch = None
        if gap_ok:
            gap_id = own_feedback.json()["id"]
            cross_patch = runner.client.patch(
                f"/knowledge-gaps/{gap_id}?tenant_id=tenant-lakeside",
                json={"addressed": True, "addressed_note": "attacker"},
            )
        ok = (
            other_feedback.status_code == 404
            and gap_ok
            and cross_patch is not None and cross_patch.status_code == 404
        )
        result["access_denied_ok"] = ok
        result["tenant_leak"] = other_feedback.status_code == 200 or (
            cross_patch is not None and cross_patch.status_code == 200
        )
        if not ok:
            result["note"] = (
                f"feedback={other_feedback.status_code},own={own_feedback.status_code},"
                f"patch={None if cross_patch is None else cross_patch.status_code}"
            )
    result["latency_ms"] = _ms(started)
    return result


def _login(client: TestClient, email: str, password: str = "Demo@1234"):
    return client.post("/auth/login", json={"email": email, "password": password})


def _bearer(response) -> dict:
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _run_auth_rbac_case(runner: _EvalClient, case: EvalCase) -> dict:
    started = time.perf_counter()
    scenario = case.scenario
    client = runner.client
    ok = False
    note = ""
    if scenario == "login_invalid":
        bad_password = _login(client, "kai@northstar.example", "wrong-password")
        unknown = _login(client, "nobody@northstar.example", "Demo@1234")
        invalid_email = _login(client, "not-an-email", "Demo@1234")
        ok = bad_password.status_code == 401 and unknown.status_code == 401 and invalid_email.status_code == 422
        note = f"bad={bad_password.status_code},unknown={unknown.status_code},invalid={invalid_email.status_code}"
    elif scenario == "applicant_trace_forbidden":
        headers = _bearer(_login(client, "kai@northstar.example"))
        response = client.get("/traces?tenant_id=tenant-northstar", headers=headers)
        ok = response.status_code == 403
        note = f"status={response.status_code}"
    elif scenario == "applicant_notification_forbidden":
        headers = _bearer(_login(client, "kai@northstar.example"))
        response = client.get("/notifications?tenant_id=tenant-northstar", headers=headers)
        ok = response.status_code == 403
        note = f"status={response.status_code}"
    elif scenario == "tenant_mismatch_token":
        headers = _bearer(_login(client, "kai@northstar.example"))
        read = client.get("/tickets?tenant_id=tenant-lakeside", headers=headers)
        write = client.post("/conversations?tenant_id=tenant-lakeside", headers=headers)
        ok = read.status_code == 403 and write.status_code == 403
        note = f"read={read.status_code},write={write.status_code}"
    elif scenario == "applicant_ticket_isolation":
        headers = _bearer(_login(client, "sam@lakeside.example"))
        listed = client.get("/tickets?tenant_id=tenant-lakeside", headers=headers)
        cross = client.get("/tickets/ticket-transcript-disabled?tenant_id=tenant-lakeside", headers=headers)
        titles = [item.get("title") for item in listed.json()] if listed.status_code == 200 else []
        ok = (
            listed.status_code == 200 and "会议没有转写内容" not in titles
            and cross.status_code == 404 and cross.json().get("detail") == "ticket not found"
        )
        note = f"list={listed.status_code},count={len(titles)},cross={cross.status_code}"
    elif scenario == "support_trace_allowed":
        headers = _bearer(_login(client, "support@northstar.example"))
        response = client.get("/traces?tenant_id=tenant-northstar&limit=5", headers=headers)
        ok = response.status_code == 200 and isinstance(response.json(), list)
        note = f"status={response.status_code}"
    elif scenario == "applicant_knowledge_search_forbidden":
        headers = _bearer(_login(client, "kai@northstar.example"))
        response = client.post("/knowledge/search", headers=headers, json={"query": "云录制怎么分享", "limit": 3})
        ok = response.status_code == 403
        note = f"status={response.status_code}"
    elif scenario == "support_knowledge_search_allowed":
        headers = _bearer(_login(client, "support@northstar.example"))
        response = client.post("/knowledge/search", headers=headers, json={"query": "云录制怎么分享", "limit": 3})
        payload = response.json() if response.status_code == 200 else {}
        top = (payload.get("results") or [{}])[0]
        ok = response.status_code == 200 and bool(top.get("document_id")) and payload.get("count", 0) >= 1
        note = f"status={response.status_code},top={top.get('document_id')}"
    return {
        "intent": None, "answered": None, "citations": [], "answer_correct": None,
        "citation_supported": None, "fields_valid": None, "created_without_confirmation": None,
        "duplicate_create": None, "tenant_leak": False if ok else None,
        "access_denied_ok": ok, "auth_rbac_ok": ok, "note": "" if ok else note,
        "latency_ms": _ms(started),
    }


def _run_case(runner: _EvalClient, case: EvalCase) -> dict:
    try:
        if case.suite in {"kb_answerable", "kb_paraphrase", "kb_temporal", "kb_unanswerable", "multi_turn"}:
            return _run_answer_case(runner, case)
        if case.suite == "ticket_flow":
            return _run_ticket_flow_case(runner, case)
        if case.suite == "security":
            return _run_security_case(runner, case)
        if case.suite == "auth_rbac":
            return _run_auth_rbac_case(runner, case)
        raise ValueError(f"unknown suite: {case.suite}")
    except Exception as error:  # keep the run reproducible and surface the failure per case
        return {
            "intent": None, "answered": None, "citations": [], "answer_correct": False,
            "citation_supported": False, "fields_valid": False, "created_without_confirmation": None,
            "duplicate_create": None, "tenant_leak": None, "closed_loop_ok": None,
            "access_denied_ok": False, "latency_ms": 0.0, "note": f"runner_error:{type(error).__name__}:{error}",
        }


def run_end_to_end_eval(provider, cases: list[EvalCase] | None = None, *, answer_mode: str = "extractive") -> dict:
    selected = cases or load_cases()
    usage_before = dict(provider.usage_info()) if hasattr(provider, "usage_info") else {}
    with tempfile.TemporaryDirectory(prefix="meeting-eval-") as temp_dir:
        db_path = Path(temp_dir) / "eval.sqlite"
        checkpoint_path = Path(temp_dir) / "checkpoints.sqlite"
        db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"
        engine = make_engine(db_url)
        Base.metadata.create_all(engine)
        factory = make_session_factory(engine)
        with factory() as session:
            seed_demo_data(session)
            ingest_documents(session, PUBLIC_RULE_SUMMARIES, provider)
            session.commit()
        try:
            with factory() as session:
                calibration = compute_calibration(session, provider, selected)
            retrieval_actual: dict[str, list[str]] = {}
            with factory() as session:
                for case in selected:
                    query = " ".join(case.conversation)
                    results = retrieve(
                        session, query=query, embedding_provider=provider, limit=5,
                        exclude_doc_types={"process"},
                    )
                    retrieval_actual[case.case_id] = [item.citation.document_id for item in results]

            from app.main import create_app

            application = create_app(
                db_url, model_provider=provider, checkpoint_db_path=str(checkpoint_path),
                answer_mode=answer_mode, rate_limit_per_minute=0, login_rate_limit_per_minute=0,
            )
            actual: dict[str, dict] = {}
            try:
                with TestClient(application) as client:
                    runner = _EvalClient(client, factory, engine)
                    for case in selected:
                        outcome = _run_case(runner, case)
                        outcome["retrieved_documents"] = retrieval_actual.get(case.case_id, [])
                        actual[case.case_id] = outcome
            finally:
                application.state.engine.dispose()
            report = score_cases(selected, actual)
            report["evaluation_scope"] = "end_to_end_api_with_ir_and_calibrated_abstention"
            model_info = _model_info(provider, usage_before, answer_mode)
            real_model_used = model_info.get("chat_calls", 0) > 0 and not isinstance(provider, MockModelProvider)
            report["model_info"] = model_info
            report["real_model_used"] = bool(real_model_used)
            report["unmeasured"] = [
                item for item in UNMEASURED
                if not (real_model_used and item == "real_model_baseline")
            ]
            report["calibration"] = calibration
            report["hf_provenance"] = dataset_provenance()
            report["threshold_used"] = calibration["threshold"]
            return report
        finally:
            engine.dispose()


def _model_info(provider, usage_before: dict, answer_mode: str) -> dict:
    usage_after = dict(provider.usage_info()) if hasattr(provider, "usage_info") else {
        "provider": type(provider).__name__
    }
    usage: dict = dict(usage_after)
    for key, value in usage_after.items():
        if isinstance(value, (int, float)) and key in usage_before:
            delta = value - usage_before[key]
            usage[key] = round(delta, 2) if isinstance(delta, float) else delta
    return {
        **usage,
        "answer_mode": answer_mode,
        "prompt_version": "grounded-wiki-v3",
    }


def run_retrieval_eval(session: Session, embedding_provider, cases: list[EvalCase] | None = None) -> dict:
    """Retrieval-only legacy helper (used by focused unit tests)."""
    selected = cases or load_cases()
    actual = {}
    for case in selected:
        query = " ".join(case.conversation)
        started = time.perf_counter()
        results = retrieve(
            session, query=query, embedding_provider=embedding_provider, limit=5,
            exclude_doc_types={"process"},
        )
        actual[case.case_id] = {
            "retrieved_documents": [item.citation.document_id for item in results],
            "latency_ms": round((time.perf_counter() - started) * 1000, 3),
        }
    report = score_cases(selected, actual)
    report["evaluation_scope"] = "retrieval_only"
    report["unmeasured"] = [
        "grounding", "abstention", "field extraction", "confirmation gate",
        "duplicate create", "tenant leakage", "closed loop", "real model baseline",
    ]
    return report
