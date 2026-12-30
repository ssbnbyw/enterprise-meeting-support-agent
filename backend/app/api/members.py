from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.models import Member
from app.services.identity import require_support_or_admin

router = APIRouter(prefix="/members", tags=["members"])
SessionDependency = Annotated[Session, Depends(get_session)]


@router.get("")
def list_members(
    session: SessionDependency,
    tenant_id: Annotated[str, Query(min_length=1)],
) -> list[dict]:
    require_support_or_admin()
    members = session.scalars(
        select(Member).where(Member.tenant_id == tenant_id).order_by(Member.display_name)
    ).all()
    return [
        {
            "id": member.id,
            "tenant_id": member.tenant_id,
            "display_name": member.display_name,
            "email": member.email,
            "role": member.role,
        }
        for member in members
    ]
