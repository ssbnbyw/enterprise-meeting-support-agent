"""Password hashing, signed access tokens and in-process identity context.

Implemented with the standard library only (PBKDF2-HMAC-SHA256 + HS256 JWT) so
the project stays dependency-light; secrets come from ``AUTH_SECRET``.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppUser

PBKDF2_ITERATIONS = 100_000
DEFAULT_AUTH_SECRET = "dev-insecure-secret-change-me-in-production"
DEFAULT_DEMO_PASSWORD = "Demo@1234"
ROLE_APPLICANT = "applicant"
ROLE_SUPPORT = "support"
ROLE_KNOWLEDGE_ADMIN = "knowledge_admin"
ROLE_ADMIN = "admin"
ALL_ROLES = (ROLE_APPLICANT, ROLE_SUPPORT, ROLE_KNOWLEDGE_ADMIN, ROLE_ADMIN)


class AuthError(Exception):
    pass


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


# ---------------------------------------------------------------- passwords

def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS, salt: bytes | None = None) -> str:
    if not password:
        raise ValueError("password must not be empty")
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, iterations)
    return f"pbkdf2_sha256${iterations}${_b64e(salt_bytes)}${_b64e(digest)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations_raw, salt_raw, digest_raw = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_raw)
        salt = _b64d(salt_raw)
        expected = _b64d(digest_raw)
    except (ValueError, TypeError):
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


_DUMMY_HASH = hash_password("dummy-password-for-timing")


def authenticate_user(session: Session, *, email: str, password: str) -> AppUser | None:
    user = session.scalar(select(AppUser).where(AppUser.email == email.strip().lower()))
    if user is None or not user.is_active:
        # Constant-time-ish: still spend one PBKDF2 round for unknown accounts.
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


# ---------------------------------------------------------------- tokens

@dataclass(frozen=True)
class AuthSettings:
    secret: str = DEFAULT_AUTH_SECRET
    required: bool = False
    token_ttl_hours: float = 24.0

    @classmethod
    def from_environment(cls) -> "AuthSettings":
        secret = os.getenv("AUTH_SECRET", "").strip() or DEFAULT_AUTH_SECRET
        required = os.getenv("AUTH_REQUIRED", "false").strip().lower() in {"1", "true", "yes", "on"}
        try:
            ttl = float(os.getenv("AUTH_TOKEN_TTL_HOURS", "24"))
        except ValueError as error:
            raise ValueError("AUTH_TOKEN_TTL_HOURS must be a number") from error
        if ttl <= 0:
            raise ValueError("AUTH_TOKEN_TTL_HOURS must be positive")
        return cls(secret=secret, required=required, token_ttl_hours=ttl)


def create_access_token(
    user: AppUser,
    *,
    secret: str,
    ttl_hours: float = 24.0,
    now: float | None = None,
) -> tuple[str, int]:
    issued = int(now if now is not None else time.time())
    expires_at = issued + int(ttl_hours * 3600)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user.id,
        "tenant_id": user.tenant_id,
        "role": user.role,
        "member_id": user.member_id,
        "name": user.display_name,
        "email": user.email,
        "iat": issued,
        "exp": expires_at,
        "jti": secrets.token_urlsafe(12),
    }
    signing_input = f"{_b64e(json.dumps(header, separators=(',', ':')).encode())}.{_b64e(json.dumps(payload, separators=(',', ':')).encode())}"
    signature = hmac.new(secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64e(signature)}", int(ttl_hours * 3600)


def verify_access_token(token: str, *, secret: str, now: float | None = None) -> dict:
    try:
        header_raw, payload_raw, signature_raw = token.split(".")
        header = json.loads(_b64d(header_raw))
        payload = json.loads(_b64d(payload_raw))
    except (ValueError, json.JSONDecodeError) as error:
        raise AuthError("malformed token") from error
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise AuthError("unsupported token algorithm")
    expected = hmac.new(
        secret.encode("utf-8"), f"{header_raw}.{payload_raw}".encode("ascii"), hashlib.sha256
    ).digest()
    try:
        provided = _b64d(signature_raw)
    except ValueError as error:
        raise AuthError("malformed signature") from error
    if not hmac.compare_digest(expected, provided):
        raise AuthError("invalid token signature")
    if not isinstance(payload, dict):
        raise AuthError("invalid token payload")
    current = now if now is not None else time.time()
    expires_at = payload.get("exp")
    if not isinstance(expires_at, (int, float)) or current >= expires_at:
        raise AuthError("token expired")
    if not payload.get("sub") or not payload.get("tenant_id") or payload.get("role") not in ALL_ROLES:
        raise AuthError("token claims are incomplete")
    return payload


_DEMO_HASH_CACHE: dict[tuple[str, str], str] = {}


def new_demo_user(
    *, user_id: str, tenant_id: str, email: str, display_name: str, role: str,
    member_id: str | None, password: str | None = None,
) -> AppUser:
    resolved_password = password or os.getenv("DEMO_USER_PASSWORD", DEFAULT_DEMO_PASSWORD)
    cache_key = (user_id, resolved_password)
    stored_hash = _DEMO_HASH_CACHE.get(cache_key)
    if stored_hash is None:
        # Deterministic per-user salt keeps synthetic seed repeatable and fast in tests.
        salt = hashlib.sha256(f"demo-salt:{user_id}".encode("utf-8")).digest()[:16]
        stored_hash = hash_password(resolved_password, salt=salt)
        _DEMO_HASH_CACHE[cache_key] = stored_hash
    return AppUser(
        id=user_id,
        tenant_id=tenant_id,
        email=email.strip().lower(),
        display_name=display_name,
        role=role,
        password_hash=stored_hash,
        member_id=member_id,
        is_active=True,
    )


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
