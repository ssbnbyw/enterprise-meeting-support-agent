"""Authentication endpoints: password login and current-user lookup."""
from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.models import AppUser
from app.observability.metrics import inc
from app.services.auth import AuthSettings, authenticate_user, create_access_token
from app.services.identity import Identity, get_current_identity

router = APIRouter(prefix="/auth", tags=["auth"])
SessionDependency = Annotated[Session, Depends(get_session)]
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class LoginInput(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


def _user_payload(user: AppUser) -> dict:
    return {
        "id": user.id,
        "tenant_id": user.tenant_id,
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "member_id": user.member_id,
    }


@router.post("/login")
def login(payload: LoginInput, request: Request, session: SessionDependency) -> dict:
    email = payload.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="邮箱格式不正确")
    user = authenticate_user(session, email=email, password=payload.password)
    if user is None:
        inc("auth_logins_total", labels={"result": "failure"})
        raise HTTPException(status_code=401, detail="邮箱或密码不正确")
    settings: AuthSettings = getattr(
        request.app.state, "auth_settings", None
    ) or AuthSettings.from_environment()
    token, expires_in = create_access_token(
        user, secret=settings.secret, ttl_hours=settings.token_ttl_hours
    )
    inc("auth_logins_total", labels={"result": "success"})
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "user": _user_payload(user),
    }


@router.get("/me")
def me(
    session: SessionDependency,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> dict:
    identity: Identity = get_current_identity()
    if not identity.authenticated or not identity.user_id:
        if not authorization:
            raise HTTPException(status_code=401, detail="需要登录")
        raise HTTPException(status_code=401, detail="登录凭证无效")
    user = session.scalar(
        select(AppUser).where(
            AppUser.id == identity.user_id, AppUser.tenant_id == identity.tenant_id
        )
    )
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="账号不存在或已停用")
    return _user_payload(user)
