from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas.approvals import (
    AccessRequestCreate,
    ApprovalDecisionInput,
    ApprovalRead,
)
from app.models import ApprovalRequest
from app.services.approvals import (
    ApprovalConflict,
    ApprovalForbidden,
    ApprovalNotFound,
    create_access_request,
    decide_access_request,
)
from app.services.identity import get_current_identity, require_support_or_admin
from app.services.tickets import TicketNotFound

router = APIRouter(tags=["approvals"])
SessionDependency = Annotated[Session, Depends(get_session)]


@router.post(
    "/tickets/{ticket_id}/access-requests",
    response_model=ApprovalRead,
    status_code=status.HTTP_201_CREATED,
)
def request_recording_access(
    ticket_id: str,
    tenant_id: Annotated[str, Query(min_length=1)],
    body: AccessRequestCreate,
    idempotency_key: Annotated[
        str, Header(alias="Idempotency-Key", min_length=8, max_length=120)
    ],
    session: SessionDependency,
) -> ApprovalRead:
    require_support_or_admin()
    try:
        return create_access_request(
            session,
            tenant_id=tenant_id,
            ticket_id=ticket_id,
            recording_asset_id=body.recording_asset_id,
            idempotency_key=idempotency_key,
        )
    except TicketNotFound as error:
        raise HTTPException(status_code=404, detail="ticket not found") from error
    except ApprovalConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/approvals/{approval_id}", response_model=ApprovalRead)
def read_approval(
    approval_id: str,
    tenant_id: Annotated[str, Query(min_length=1)],
    session: SessionDependency,
) -> ApprovalRead:
    request = session.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.id == approval_id,
            ApprovalRequest.tenant_id == tenant_id,
        )
    )
    if request is None:
        raise HTTPException(status_code=404, detail="approval request not found")
    return request


def _resolve_approver(header_actor: str | None) -> str:
    identity = get_current_identity()
    if identity.authenticated:
        if not identity.member_id:
            raise HTTPException(status_code=403, detail="当前账号未绑定企业成员，无法作为审批人")
        return identity.member_id
    if not header_actor:
        raise HTTPException(status_code=422, detail="X-Demo-Actor-Id is required")
    return header_actor


@router.patch("/approvals/{approval_id}/decision", response_model=ApprovalRead)
def decide_approval(
    approval_id: str,
    tenant_id: Annotated[str, Query(min_length=1)],
    body: ApprovalDecisionInput,
    session: SessionDependency,
    actor_member_id: Annotated[str | None, Header(alias="X-Demo-Actor-Id")] = None,
) -> ApprovalRead:
    resolved_actor = _resolve_approver(actor_member_id)
    try:
        return decide_access_request(
            session,
            tenant_id=tenant_id,
            approval_id=approval_id,
            actor_member_id=resolved_actor,
            decision=body.decision,
            note=body.note,
        )
    except ApprovalNotFound as error:
        raise HTTPException(status_code=404, detail="approval request not found") from error
    except ApprovalForbidden as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ApprovalConflict as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

