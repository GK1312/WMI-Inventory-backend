# Generic password-hashing and JWT primitives. This is NOT the auth module
# (login/refresh/logout routes, user lookup, dependencies) - that's a
# separate, later task; this file is just the reusable cryptographic core
# it will be built on.
from __future__ import (
    annotations,  # lets the dict[str, Any] / Settings-adjacent hints below stay lazy
)

import uuid  # generates the unique "jti" (JWT ID) claim per token
from datetime import (  # UTC-aware timestamps for iat/exp claims, and durations for token lifetimes
    UTC,
    datetime,
    timedelta,
)
from typing import (  # Any for loosely-typed JWT payload dicts; Literal to constrain TokenType to "access"/"refresh"
    Any,
    Literal,
)

from jose import (  # python-jose: JWT encode/decode, and the exception it raises on any decode/verify failure
    JWTError,
    jwt,
)
from passlib.context import (
    CryptContext,  # password hashing/verification abstraction (configured below to use argon2)
)

from app.core.config import settings  # JWT secret/keys, algorithm, and expiry durations
from app.core.exceptions import UnauthorizedError  # raised when a token fails to decode/verify
from app.core.redis_client import (
    redis_client,  # backs the revoked-token set (redis.txt: revoked_tokens:{jti})
)

# Generic crypto/token primitives only. The login/refresh/reset FLOWS (the
# actual auth module - routes, schemas, service, dependencies) are a
# separate, later task; this is just the reusable core they'll sit on.

_pwd_context = CryptContext(
    schemes=["argon2"], deprecated="auto"
)  # argon2 only; "deprecated=auto" would flag/upgrade older schemes if any were ever added

TokenType = Literal["access", "refresh"]  # the only two token kinds this module issues


def hash_password(plain_password: str) -> str:
    return _pwd_context.hash(
        plain_password
    )  # produces a salted argon2 hash string safe to store (never store plain_password itself)


def verify_password(plain_password: str, password_hash: str) -> bool:
    return _pwd_context.verify(
        plain_password, password_hash
    )  # constant-time comparison against the stored hash


def _signing_key() -> str:
    """The key used to CREATE a token. Settings._validate_jwt_key_material
    guarantees these invariants at startup; the checks below are a runtime
    safety net, not the primary enforcement."""
    if settings.JWT_ALGORITHM == "HS256":  # HS256: sign with the shared secret
        if (
            settings.JWT_SECRET is None
        ):  # should be unreachable - config.py validates this at startup - but checked here defensively since this returns a plain str
            raise RuntimeError("JWT_SECRET is not configured")
        return settings.JWT_SECRET
    if settings.JWT_PRIVATE_KEY is None:  # RS256: sign with the PRIVATE half of the keypair
        raise RuntimeError("JWT_PRIVATE_KEY is not configured")
    return settings.JWT_PRIVATE_KEY


def _verifying_key() -> str:
    """The key used to VERIFY a token - the same shared secret for HS256,
    but the PUBLIC half of the keypair (not the private key) for RS256."""
    if settings.JWT_ALGORITHM == "HS256":  # HS256: verify with the same shared secret used to sign
        if settings.JWT_SECRET is None:
            raise RuntimeError("JWT_SECRET is not configured")
        return settings.JWT_SECRET
    if (
        settings.JWT_PUBLIC_KEY is None
    ):  # RS256: verify with the PUBLIC half - never the private key
        raise RuntimeError("JWT_PUBLIC_KEY is not configured")
    return settings.JWT_PUBLIC_KEY


def _create_token(
    subject: str,  # typically the user id, embedded as the "sub" claim
    token_type: TokenType,  # "access" or "refresh" - embedded as the "type" claim and checked on decode
    expires_delta: timedelta,  # how long from now this token is valid
    extra_claims: dict[str, Any] | None = None,  # e.g. {"roles": [...]} for access tokens
) -> str:
    now = datetime.now(
        UTC
    )  # single timestamp reused for both iat and computing exp, so they're consistent
    payload: dict[str, Any] = {
        "sub": subject,  # standard JWT "subject" claim
        "type": token_type,  # custom claim distinguishing access vs refresh tokens
        "jti": str(
            uuid.uuid4()
        ),  # unique token id - what revoke_token()/is_token_revoked() key off of
        "iat": now,  # standard "issued at" claim
        "exp": now
        + expires_delta,  # standard "expiration" claim - jose enforces this automatically on decode
        **(
            extra_claims or {}
        ),  # merges in caller-supplied claims (e.g. roles) without requiring a None-check at every call site
    }
    encoded: str = jwt.encode(
        payload, _signing_key(), algorithm=settings.JWT_ALGORITHM
    )  # signs the payload into the final compact JWT string
    return encoded


def create_access_token(subject: str, *, roles: list[str] | None = None) -> str:
    return _create_token(
        subject,
        "access",
        timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MIN
        ),  # short-lived, per settings.ACCESS_TOKEN_EXPIRE_MIN
        {
            "roles": roles or []
        },  # roles claim drives require_role() checks once the auth module exists
    )


def create_refresh_token(subject: str) -> str:
    return _create_token(
        subject, "refresh", timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )  # long-lived, per settings.REFRESH_TOKEN_EXPIRE_DAYS; no extra claims needed


def decode_token(token: str, *, expected_type: TokenType | None = None) -> dict[str, Any]:
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            _verifying_key(),
            algorithms=[
                settings.JWT_ALGORITHM
            ],  # jose validates signature AND exp here; algorithms list prevents algorithm-confusion attacks
        )
    except (
        JWTError
    ) as exc:  # covers expired, malformed, or signature-invalid tokens - all collapsed into one error for the caller
        raise UnauthorizedError("Invalid or expired token") from exc

    if (
        expected_type is not None and payload.get("type") != expected_type
    ):  # e.g. rejects a refresh token presented where an access token was expected
        raise UnauthorizedError(f"Expected a {expected_type} token")
    return payload  # caller can then read sub/roles/jti/etc. from the verified payload


async def revoke_token(jti: str, ttl_seconds: int) -> None:
    """Mirrors redis.txt's revoked_tokens:{jti} - TTL matches the token's
    own remaining life so the key auto-cleans instead of needing a sweep."""
    await redis_client.set(
        f"revoked_tokens:{jti}", "1", ex=ttl_seconds
    )  # value itself is irrelevant, only key existence matters; ex= sets the Redis-side expiry


async def is_token_revoked(jti: str) -> bool:
    return (
        await redis_client.exists(f"revoked_tokens:{jti}") > 0
    )  # EXISTS returns an int count, not a bool, hence the > 0
