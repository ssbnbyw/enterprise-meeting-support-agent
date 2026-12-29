from typing import Any, TypedDict


class SupportState(TypedDict, total=False):
    ticket_id: str
    tenant_id: str
    applicant_member_id: str | None
    meeting_no: str | None
    recording_asset_id: str | None
    requested_asset_type: str | None
    description: str
    missing_fields: list[str]
    policy_outcome: str
    reason_code: str
    eligible_approver_ids: list[str]
    evidence: list[dict[str, Any]]
    diagnosis: str
    reply_draft: str
    approval_decision: str
    status: str
    next_action: str
    error_code: str

