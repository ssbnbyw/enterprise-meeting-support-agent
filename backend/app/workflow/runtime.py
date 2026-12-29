from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import Meeting, RecordingAsset, Ticket
from app.policies.recording_access import evaluate_recording_access
from app.providers.model_gateway import MockModelProvider, OpenAICompatibleModelProvider
from app.retrieval.search import retrieve
from app.workflow.graph import WorkflowDependencies, build_support_graph
from app.workflow.state import SupportState

ModelProvider = MockModelProvider | OpenAICompatibleModelProvider


def build_runtime_dependencies(
    session_factory: sessionmaker,
    model_provider: ModelProvider,
) -> WorkflowDependencies:
    def load_context(state: SupportState) -> dict[str, Any]:
        tenant_id = state.get("tenant_id", "")
        ticket_id = state.get("ticket_id", "")
        with session_factory() as session:
            ticket = session.scalar(
                select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == tenant_id)
            )
            if ticket is None:
                return {
                    "missing_fields": [],
                    "policy_outcome": "resource_not_found",
                    "reason_code": "ticket_not_found",
                }

            applicant_id = state.get("applicant_member_id") or ticket.applicant_member_id
            meeting_no = state.get("meeting_no")
            meeting_id = ticket.meeting_id
            asset_id = state.get("recording_asset_id") or ticket.recording_asset_id
            requested_type = state.get("requested_asset_type")
            if meeting_no:
                meeting = session.scalar(
                    select(Meeting).where(
                        Meeting.tenant_id == tenant_id,
                        Meeting.meeting_no == meeting_no,
                    )
                )
                meeting_id = meeting.id if meeting else None
            elif meeting_id:
                meeting = session.get(Meeting, meeting_id)
                if meeting is not None and meeting.tenant_id == tenant_id:
                    meeting_no = meeting.meeting_no

            missing_fields: list[str] = []
            if not applicant_id:
                missing_fields.append("applicant_member_id")
            if not meeting_no and not asset_id:
                missing_fields.append("meeting_no")
            if meeting_no and meeting_id is None:
                return {
                    "applicant_member_id": applicant_id,
                    "meeting_no": meeting_no,
                    "missing_fields": missing_fields,
                    "policy_outcome": "resource_not_found",
                    "reason_code": "meeting_not_found_in_tenant",
                }

            if asset_id is None:
                if meeting_id is None:
                    if not meeting_no:
                        missing_fields.append("meeting_no")
                elif requested_type not in {"cloud_recording", "transcript"}:
                    missing_fields.append("requested_asset_type")
                else:
                    candidates = session.scalars(
                        select(RecordingAsset).where(
                            RecordingAsset.tenant_id == tenant_id,
                            RecordingAsset.meeting_id == meeting_id,
                            RecordingAsset.asset_type == requested_type,
                        )
                    ).all()
                    if len(candidates) == 1:
                        asset_id = candidates[0].id
                    elif not candidates:
                        return {
                            "applicant_member_id": applicant_id,
                            "meeting_no": meeting_no,
                            "requested_asset_type": requested_type,
                            "missing_fields": missing_fields,
                            "policy_outcome": "asset_unavailable",
                            "reason_code": "asset_not_found_for_meeting",
                        }
                    else:
                        missing_fields.append("recording_asset_id")
            if missing_fields:
                return {
                    "applicant_member_id": applicant_id,
                    "meeting_no": meeting_no,
                    "recording_asset_id": asset_id,
                    "requested_asset_type": requested_type,
                    "missing_fields": list(dict.fromkeys(missing_fields)),
                    "status": "needs_information",
                }

            decision = evaluate_recording_access(
                session,
                tenant_id=tenant_id,
                applicant_member_id=applicant_id,
                recording_asset_id=asset_id,
            )
            return {
                "applicant_member_id": applicant_id,
                "meeting_no": meeting_no,
                "recording_asset_id": asset_id,
                "requested_asset_type": requested_type,
                "missing_fields": [],
                "policy_outcome": decision.outcome.value,
                "reason_code": decision.reason_code,
                "eligible_approver_ids": list(decision.eligible_approver_ids),
            }

    def retrieve_evidence(query: str) -> list[dict[str, Any]]:
        with session_factory() as session:
            results = retrieve(
                session,
                query=query,
                embedding_provider=model_provider,
                limit=4,
            )
        return [
            {
                "text": item.text,
                "score": item.score,
                "citation": {
                    "document_id": item.citation.document_id,
                    "title": item.citation.title,
                    "source_url": item.citation.source_url,
                    "source_version": item.citation.source_version,
                    "chunk_index": item.citation.chunk_index,
                },
            }
            for item in results
        ]

    return WorkflowDependencies(
        load_context=load_context,
        retrieve_evidence=retrieve_evidence,
        generate_json=model_provider.generate_json,
    )


def compile_runtime_graph(session_factory: sessionmaker, model_provider: ModelProvider, checkpointer: Any):
    return build_support_graph(
        build_runtime_dependencies(session_factory, model_provider), checkpointer
    )

