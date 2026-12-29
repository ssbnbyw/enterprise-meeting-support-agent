from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Meeting, MeetingParticipant, Member, RecordingAsset, Tenant


class AccessOutcome(StrEnum):
    ALLOWED = "allowed"
    APPROVAL_REQUIRED = "approval_required"
    OWNER_ACTION_REQUIRED = "owner_action_required"
    OUTSIDE_TENANT = "outside_tenant"
    ASSET_PROCESSING = "asset_processing"
    ASSET_FAILED = "asset_failed"
    ASSET_UNAVAILABLE = "asset_unavailable"
    ACCOUNT_RESTRICTED = "account_restricted"
    CONTEXT_REQUIRED = "context_required"
    RESOURCE_NOT_FOUND = "resource_not_found"


@dataclass(frozen=True)
class AccessDecision:
    outcome: AccessOutcome
    reason_code: str
    can_create_request: bool = False
    eligible_approver_ids: tuple[str, ...] = ()


def evaluate_recording_access(
    session: Session,
    *,
    tenant_id: str,
    applicant_member_id: str,
    recording_asset_id: str,
) -> AccessDecision:
    tenant = session.get(Tenant, tenant_id)
    applicant = session.get(Member, applicant_member_id)
    asset = session.get(RecordingAsset, recording_asset_id)
    if tenant is None or applicant is None or asset is None or asset.tenant_id != tenant_id:
        return AccessDecision(AccessOutcome.RESOURCE_NOT_FOUND, "resource_not_found")

    meeting = session.get(Meeting, asset.meeting_id)
    if meeting is None or meeting.tenant_id != tenant_id:
        return AccessDecision(AccessOutcome.RESOURCE_NOT_FOUND, "resource_not_found")
    if not applicant.is_active or tenant.account_status != "active":
        return AccessDecision(AccessOutcome.ACCOUNT_RESTRICTED, "account_or_member_inactive")
    if applicant.tenant_id != tenant_id:
        return AccessDecision(AccessOutcome.OUTSIDE_TENANT, "applicant_not_in_tenant")

    if asset.status == "processing":
        return AccessDecision(AccessOutcome.ASSET_PROCESSING, "asset_processing")
    if asset.status == "failed":
        return AccessDecision(AccessOutcome.ASSET_FAILED, "asset_generation_failed")
    if asset.status in {"not_enabled", "deleted", "expired"}:
        return AccessDecision(AccessOutcome.ASSET_UNAVAILABLE, f"asset_{asset.status}")
    if asset.status != "ready":
        return AccessDecision(AccessOutcome.CONTEXT_REQUIRED, "unknown_asset_state")

    if asset.share_mode == "all_members":
        return AccessDecision(AccessOutcome.ALLOWED, "shared_with_company_members")
    if asset.share_mode == "specific_users":
        if applicant_member_id in asset.allowed_member_ids:
            return AccessDecision(AccessOutcome.ALLOWED, "applicant_is_specified_member")
        return AccessDecision(AccessOutcome.OWNER_ACTION_REQUIRED, "not_in_specified_share_list")
    if asset.share_mode == "owner_only":
        if applicant_member_id == asset.created_by_member_id:
            return AccessDecision(AccessOutcome.ALLOWED, "applicant_is_asset_creator")
        return AccessDecision(AccessOutcome.OWNER_ACTION_REQUIRED, "creator_only_access")
    if asset.share_mode == "same_company_request":
        if applicant_member_id in asset.allowed_member_ids:
            return AccessDecision(AccessOutcome.ALLOWED, "approved_member_access")
        approvers = _eligible_approvers(session, tenant, meeting, asset)
        if not approvers:
            return AccessDecision(
                AccessOutcome.OWNER_ACTION_REQUIRED, "no_eligible_approver_configured"
            )
        return AccessDecision(
            AccessOutcome.APPROVAL_REQUIRED,
            "same_company_request_allowed",
            can_create_request=True,
            eligible_approver_ids=approvers,
        )
    if asset.share_mode == "link":
        return AccessDecision(AccessOutcome.CONTEXT_REQUIRED, "link_verification_not_available")
    return AccessDecision(AccessOutcome.CONTEXT_REQUIRED, "unknown_share_mode")


def _eligible_approvers(
    session: Session, tenant: Tenant, meeting: Meeting, asset: RecordingAsset
) -> tuple[str, ...]:
    approvers: list[str] = []
    creator = session.get(Member, asset.created_by_member_id)
    if creator is not None and creator.is_active and creator.tenant_id == tenant.id:
        approvers.append(creator.id)

    if tenant.settings.get("designated_host_manage_enabled", False):
        host_ids = session.scalars(
            select(MeetingParticipant.member_id).where(
                MeetingParticipant.meeting_id == meeting.id,
                MeetingParticipant.participant_role.in_(("host", "designated_host")),
            )
        ).all()
        for host_id in host_ids:
            host = session.get(Member, host_id)
            if host is not None and host.is_active and host.tenant_id == tenant.id:
                approvers.append(host.id)

    if tenant.settings.get("enterprise_admin_can_manage_recordings", False):
        admin_ids = session.scalars(
            select(Member.id).where(
                Member.tenant_id == tenant.id,
                Member.role == "enterprise_admin",
                Member.is_active.is_(True),
            )
        ).all()
        approvers.extend(admin_ids)

    return tuple(dict.fromkeys(approvers))

