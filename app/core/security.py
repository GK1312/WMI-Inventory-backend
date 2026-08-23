from __future__ import (
    annotations,
)

import uuid
from datetime import (
    UTC,
    datetime,
    timedelta,
)
from typing import (
    Any,
    Literal,
)

from jose import (
    JWTError,
    jwt,
)
from passlib.context import (
    CryptContext,
)

from app.core.config import settings
from app.core.exceptions import UnauthorizedError
from app.core.redis_client import (
    redis_client,
)

_pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")

TokenType = Literal["access", "refresh"]


def hash_password(plain_password: str) -> str:
    return _pwd_context.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    return _pwd_context.verify(plain_password, password_hash)


def _signing_key() -> str:
    if settings.JWT_ALGORITHM == "HS256":
        if settings.JWT_SECRET is None:
            raise RuntimeError("JWT_SECRET is not configured")
        return settings.JWT_SECRET
    if settings.JWT_PRIVATE_KEY is None:
        raise RuntimeError("JWT_PRIVATE_KEY is not configured")
    return settings.JWT_PRIVATE_KEY


def _verifying_key() -> str:
    if settings.JWT_ALGORITHM == "HS256":
        if settings.JWT_SECRET is None:
            raise RuntimeError("JWT_SECRET is not configured")
        return settings.JWT_SECRET
    if settings.JWT_PUBLIC_KEY is None:
        raise RuntimeError("JWT_PUBLIC_KEY is not configured")
    return settings.JWT_PUBLIC_KEY


def _create_token(
    subject: str,
    token_type: TokenType,
    expires_delta: timedelta,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + expires_delta,
        **(extra_claims or {}),
    }
    encoded: str = jwt.encode(payload, _signing_key(), algorithm=settings.JWT_ALGORITHM)
    return encoded


def create_access_token(subject: str, *, roles: list[str] | None = None) -> str:
    return _create_token(
        subject,
        "access",
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MIN),
        {"roles": roles or []},
    )


def create_refresh_token(subject: str) -> str:
    return _create_token(subject, "refresh", timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))


def decode_token(token: str, *, expected_type: TokenType | None = None) -> dict[str, Any]:
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            _verifying_key(),
            algorithms=[settings.JWT_ALGORITHM],
        )
    except JWTError as exc:
        raise UnauthorizedError("Invalid or expired token") from exc

    if expected_type is not None and payload.get("type") != expected_type:
        raise UnauthorizedError(f"Expected a {expected_type} token")
    return payload


async def revoke_token(jti: str, ttl_seconds: int) -> None:
    await redis_client.set(f"revoked_tokens:{jti}", "1", ex=ttl_seconds)


async def is_token_revoked(jti: str) -> bool:
    return await redis_client.exists(f"revoked_tokens:{jti}") > 0
