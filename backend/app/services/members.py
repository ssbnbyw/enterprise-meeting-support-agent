"""Resolve member references entered by support staff."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AppUser, Member


def resolve_member_reference(session: Session, reference: str | None) -> Member | None:
    """Resolve a member id, email, display name or bound AppUser id.

    Support staff may type ``member-applicant``, ``Kai Zhang`` or
    ``kai@northstar.example``; returning the canonical Member keeps ticket and
    workflow state consistent.
    """
    key = (reference or "").strip()
    if not key:
        return None
    member = session.get(Member, key)
    if member is not None:
        return member
    lowered = key.lower()
    members = session.scalars(select(Member).order_by(Member.id)).all()
    matches = [
        item for item in members
        if (item.email or "").lower() == lowered or (item.display_name or "").lower() == lowered
    ]
    if matches:
        return matches[0]
    user = session.get(AppUser, key)
    if user is None:
        user = session.scalar(select(AppUser).where(func.lower(AppUser.email) == lowered))
    if user is not None and user.member_id:
        return session.get(Member, user.member_id)
    return None
