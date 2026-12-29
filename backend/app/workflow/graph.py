import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from app.workflow.state import SupportState

ContextLoader = Callable[[SupportState], dict[str, Any]]
EvidenceRetriever = Callable[[str], list[dict[str, Any]]]
JsonGenerator = Callable[..., dict[str, Any]]


@dataclass(frozen=True)
class WorkflowDependencies:
    load_context: ContextLoader
    retrieve_evidence: EvidenceRetriever
    generate_json: JsonGenerator


class InvalidResumeInput(ValueError):
    pass


class InvalidApprovalResume(PermissionError):
    pass


def build_support_graph(dependencies: WorkflowDependencies, checkpointer: Any):
    def load_context(state: SupportState) -> dict[str, Any]:
        loaded = dependencies.load_context(state)
        missing_fields = list(loaded.get("missing_fields", []))
        return {**loaded, "missing_fields": missing_fields}

    def request_missing_info(state: SupportState) -> dict[str, Any]:
        answers = interrupt(
            {
                "kind": "request_information",
                "ticket_id": state.get("ticket_id"),
                "missing_fields": state.get("missing_fields", []),
            }
        )
        if not isinstance(answers, dict):
            raise InvalidResumeInput("resume input must be an object")
        allowed_fields = {
            "applicant_member_id",
            "meeting_no",
            "recording_asset_id",
            "requested_asset_type",
        }
        unexpected = set(answers) - allowed_fields
        if unexpected:
            raise InvalidResumeInput("resume input contained unsupported fields")
        return {**answers, "status": "information_received"}

    def retrieve_rules(state: SupportState) -> dict[str, Any]:
        query = " ".join(
            part
            for part in (
                state.get("description", ""),
                state.get("policy_outcome", ""),
                state.get("reason_code", ""),
            )
            if part
        )
        evidence = dependencies.retrieve_evidence(query)
        return {"evidence": evidence, "status": "rules_retrieved"}

    def diagnose(state: SupportState) -> dict[str, Any]:
        payload = {
            "description": state.get("description", ""),
            "policy_outcome": state.get("policy_outcome", "context_required"),
            "reason_code": state.get("reason_code", "unknown"),
            "evidence": state.get("evidence", []),
        }
        generated = dependencies.generate_json(
            system_prompt=(
                "Draft a concise support reply using only supplied facts and evidence. "
                "Do not grant access, promise an operation, or override the policy outcome. "
                "Return a JSON object with a reply_draft string."
            ),
            user_prompt=json.dumps(payload, ensure_ascii=False),
        )
        reply_draft = generated.get("reply_draft")
        if not isinstance(reply_draft, str) or not reply_draft.strip():
            reply_draft = "已完成初步核查，客服将根据当前权限和资源状态继续处理。"
        policy_outcome = state.get("policy_outcome", "context_required")
        diagnosis, status = _policy_result(policy_outcome)
        return {
            "diagnosis": diagnosis,
            "status": status,
            "reply_draft": reply_draft[:3000],
        }

    def wait_for_approval(state: SupportState) -> dict[str, Any]:
        approver_id = state.get("eligible_approver_ids", [])
        if not approver_id:
            return {"status": "escalated", "approval_decision": "no_eligible_approver"}
        decision = interrupt(
            {
                "kind": "recording_access_approval",
                "ticket_id": state.get("ticket_id"),
                "recording_asset_id": state.get("recording_asset_id"),
                "eligible_approver_ids": approver_id,
                "reason_code": state.get("reason_code", "same_company_request_allowed"),
                "evidence": state.get("evidence", []),
            }
        )
        if not isinstance(decision, dict):
            raise InvalidResumeInput("approval resume input must be an object")
        actor_id = decision.get("actor_member_id")
        action = decision.get("decision")
        if actor_id not in approver_id:
            raise InvalidApprovalResume("actor is not an eligible approver")
        if action not in {"approved", "rejected"}:
            raise InvalidResumeInput("approval decision must be approved or rejected")
        return {
            "approval_decision": action,
            "status": "access_granted" if action == "approved" else "approval_rejected",
        }

    def finalize(state: SupportState) -> dict[str, Any]:
        status = state.get("status", "needs_review")
        if status == "access_granted":
            next_action = "reply_with_access_granted"
        elif status in {"approval_rejected", "escalated"}:
            next_action = "reply_and_escalate"
        else:
            next_action = "review_reply_draft"
        return {"next_action": next_action}

    def route_context(state: SupportState) -> str:
        return "request_info" if state.get("missing_fields") else "retrieve_rules"

    def route_after_diagnosis(state: SupportState) -> str:
        return "approval" if state.get("policy_outcome") == "approval_required" else "finalize"

    builder = StateGraph(SupportState)
    builder.add_node("load_context", load_context)
    builder.add_node("request_missing_info", request_missing_info)
    builder.add_node("retrieve_rules", retrieve_rules)
    builder.add_node("diagnose", diagnose)
    builder.add_node("wait_for_approval", wait_for_approval)
    builder.add_node("finalize", finalize)
    builder.add_edge(START, "load_context")
    builder.add_conditional_edges(
        "load_context",
        route_context,
        {"request_info": "request_missing_info", "retrieve_rules": "retrieve_rules"},
    )
    builder.add_edge("request_missing_info", "load_context")
    builder.add_edge("retrieve_rules", "diagnose")
    builder.add_conditional_edges(
        "diagnose",
        route_after_diagnosis,
        {"approval": "wait_for_approval", "finalize": "finalize"},
    )
    builder.add_edge("wait_for_approval", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)


def _policy_result(outcome: str) -> tuple[str, str]:
    mapping = {
        "allowed": ("access_allowed", "ready_to_reply"),
        "approval_required": ("approval_required", "waiting_approval"),
        "owner_action_required": ("owner_action_required", "escalated"),
        "outside_tenant": ("outside_tenant", "escalated"),
        "asset_processing": ("asset_processing", "ready_to_reply"),
        "asset_failed": ("asset_failed", "escalated"),
        "asset_unavailable": ("asset_unavailable", "ready_to_reply"),
        "account_restricted": ("account_restricted", "escalated"),
        "context_required": ("context_required", "escalated"),
        "resource_not_found": ("resource_not_found", "escalated"),
    }
    return mapping.get(outcome, ("context_required", "escalated"))

