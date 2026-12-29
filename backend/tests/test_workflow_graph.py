from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from app.workflow.graph import (
    InvalidApprovalResume,
    WorkflowDependencies,
    build_support_graph,
)


def make_dependencies(
    load_context: Callable,
    *,
    policy_outcome: str = "allowed",
    eligible_approver_ids: list[str] | None = None,
) -> WorkflowDependencies:
    def context_loader(state: dict[str, Any]) -> dict[str, Any]:
        result = load_context(state)
        result.setdefault("policy_outcome", policy_outcome)
        result.setdefault("reason_code", "same_company_request_allowed")
        result.setdefault("eligible_approver_ids", eligible_approver_ids or [])
        return result

    return WorkflowDependencies(
        load_context=context_loader,
        retrieve_evidence=lambda query: [
            {
                "text": "当前分享设置允许企业成员申请权限。",
                "citation": {"document_id": "same-company-access-request"},
            }
        ],
        generate_json=lambda **_: {"reply_draft": "客服已核对当前分享设置。"},
    )


def test_missing_information_interrupt_resumes_and_reloads_context(tmp_path: Path) -> None:
    checkpoint_path = tmp_path / "resume-info.sqlite"
    thread_config = {"configurable": {"thread_id": "ticket-needs-info"}}

    def load_context(state: dict[str, Any]) -> dict[str, Any]:
        missing = []
        if not state.get("applicant_member_id"):
            missing.append("applicant_member_id")
        if not state.get("recording_asset_id"):
            missing.append("recording_asset_id")
        return {"missing_fields": missing}

    dependencies = make_dependencies(load_context)
    with SqliteSaver.from_conn_string(str(checkpoint_path)) as first_checkpointer:
        graph = build_support_graph(dependencies, first_checkpointer)
        paused = graph.invoke(
            {"ticket_id": "ticket-needs-info", "description": "无法查看录制"},
            thread_config,
        )
        assert paused["__interrupt__"][0].value["missing_fields"] == [
            "applicant_member_id",
            "recording_asset_id",
        ]

    # Recreate both graph and checkpointer to model an application process restart.
    with SqliteSaver.from_conn_string(str(checkpoint_path)) as second_checkpointer:
        graph = build_support_graph(dependencies, second_checkpointer)
        completed = graph.invoke(
            Command(
                resume={
                    "applicant_member_id": "member-applicant",
                    "recording_asset_id": "asset-requestable-recording",
                }
            ),
            thread_config,
        )

    assert completed["diagnosis"] == "access_allowed"
    assert completed["status"] == "ready_to_reply"
    assert completed["reply_draft"] == "客服已核对当前分享设置。"


def test_approval_interrupt_resumes_only_for_eligible_approver(tmp_path: Path) -> None:
    checkpoint_path = tmp_path / "resume-approval.sqlite"
    config = {"configurable": {"thread_id": "ticket-request-access"}}
    dependencies = make_dependencies(
        lambda _: {"missing_fields": []},
        policy_outcome="approval_required",
        eligible_approver_ids=["member-creator", "member-host"],
    )
    with SqliteSaver.from_conn_string(str(checkpoint_path)) as checkpointer:
        graph = build_support_graph(dependencies, checkpointer)
        paused = graph.invoke(
            {
                "ticket_id": "ticket-request-access",
                "tenant_id": "tenant-northstar",
                "applicant_member_id": "member-applicant",
                "recording_asset_id": "asset-requestable-recording",
                "description": "申请查看录制",
            },
            config,
        )
        assert paused["__interrupt__"][0].value["kind"] == "recording_access_approval"

        with pytest.raises(InvalidApprovalResume):
            graph.invoke(
                Command(
                    resume={"actor_member_id": "member-applicant", "decision": "approved"}
                ),
                config,
            )


def test_approval_decision_resume_marks_pending_execution(tmp_path: Path) -> None:
    checkpoint_path = tmp_path / "approved.sqlite"
    config = {"configurable": {"thread_id": "ticket-approval"}}
    graph_dependencies = make_dependencies(
        lambda _: {"missing_fields": []},
        policy_outcome="approval_required",
        eligible_approver_ids=["member-creator"],
    )
    with SqliteSaver.from_conn_string(str(checkpoint_path)) as checkpointer:
        graph = build_support_graph(graph_dependencies, checkpointer)
        graph.invoke(
            {
                "ticket_id": "ticket-approval",
                "tenant_id": "tenant-northstar",
                "applicant_member_id": "member-applicant",
                "recording_asset_id": "asset-requestable-recording",
                "description": "申请查看录制",
            },
            config,
        )
        completed = graph.invoke(
            Command(
                resume={"actor_member_id": "member-creator", "decision": "approved"}
            ),
            config,
        )

    assert completed["approval_decision"] == "approved"
    assert completed["status"] == "access_granted"
    assert completed["next_action"] == "reply_with_access_granted"

