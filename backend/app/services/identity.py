"""Per-request authenticated identity (set by middleware, read by services)."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from fastapi import HTTPException

from app.services.auth import ROLE_ADMIN, ROLE_APPLICANT, ROLE_KNOWLEDGE_ADMIN, ROLE_SUPPORT


@dataclass(frozen=True)
class Identity:
    user_id: str | None = None
    tenant_id: str | None = None
    role: str = "anonymous"
    member_id: str | None = None
    display_name: str = "demo"
    email: str | None = None
    authenticated: bool = False


ANONYMOUS = Identity()
_identity_var: ContextVar[Identity] = ContextVar("request_identity", default=ANONYMOUS)


def get_current_identity() -> Identity:
    return _identity_var.get()


def set_current_identity(identity: Identity):
    return _identity_var.set(identity)


def reset_current_identity(token) -> None:
    _identity_var.reset(token)


@contextmanager
def acting_as(identity: Identity):
    token = set_current_identity(identity)
    try:
        yield identity
    finally:
        reset_current_identity(token)


def identity_from_claims(claims: dict) -> Identity:
    return Identity(
        user_id=claims["sub"],
        tenant_id=claims["tenant_id"],
        role=claims["role"],
        member_id=claims.get("member_id"),
        display_name=claims.get("name") or claims.get("email") or claims["sub"],
        email=claims.get("email"),
        authenticated=True,
    )


def require_roles(*roles: str) -> Identity:
    """In authenticated mode enforce RBAC; anonymous demo mode keeps legacy access."""
    identity = get_current_identity()
    if not identity.authenticated:
        return identity
    if identity.role == ROLE_ADMIN or identity.role in roles:
        return identity
    raise HTTPException(status_code=403, detail="当前账号角色无权执行该操作")


def is_applicant(identity: Identity | None = None) -> bool:
    current = identity or get_current_identity()
    return current.authenticated and current.role == ROLE_APPLICANT


def require_support_or_admin() -> Identity:
    return require_roles(ROLE_SUPPORT, ROLE_ADMIN)


def require_knowledge_admin() -> Identity:
    return require_roles(ROLE_KNOWLEDGE_ADMIN, ROLE_ADMIN)
