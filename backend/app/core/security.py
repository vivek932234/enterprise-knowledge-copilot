"""Argon2id password hashing, JWT issuance/verification, and secure token helpers."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, ServiceUnavailableError
from app.models.enums import UserRole

_PASSWORD_HASHER = PasswordHasher()


def generate_request_id() -> str:
    """Return a unique opaque request correlation identifier."""
    return uuid.uuid4().hex


def generate_secret_token(num_bytes: int = 48) -> str:
    """Generate a cryptographically secure URL-safe random token."""
    return secrets.token_urlsafe(num_bytes)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash in constant time."""
    try:
        return _PASSWORD_HASHER.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Check whether a stored Argon2id hash should be upgraded."""
    return _PASSWORD_HASHER.check_needs_rehash(password_hash)


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest used to store opaque/refresh tokens safely."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _require_jwt_secret(settings: Settings) -> str:
    if not settings.is_jwt_configured or settings.jwt_secret_key is None:
        raise ServiceUnavailableError(
            "Authentication signing secret is not configured properly."
        )
    return settings.jwt_secret_key.get_secret_value()


def create_access_token(
    *,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    role: UserRole,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Sign a short-lived JWT access token carrying user, org, and role claims."""
    secret = _require_jwt_secret(settings)
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    exp = now + delta
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "org_id": str(organization_id),
        "role": role.value,
        "type": "access",
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)
    return token, max(0, int(delta.total_seconds()))


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    family_id: uuid.UUID,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, str, datetime]:
    """Sign a refresh JWT scoped to a token rotation family."""
    secret = _require_jwt_secret(settings)
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(days=settings.refresh_token_expire_days)
    exp = now + delta
    jti = uuid.uuid4().hex
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "org_id": str(organization_id),
        "fam": str(family_id),
        "type": "refresh",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, secret, algorithm=settings.jwt_algorithm)
    return token, jti, exp


def decode_token(
    token: str,
    settings: Settings,
    *,
    expected_type: Literal["access", "refresh"],
) -> dict[str, Any]:
    """Verify JWT signature, expiry, and expected token type."""
    secret = _require_jwt_secret(settings)
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "org_id", "type", "jti", "iat", "exp"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Token has expired.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid authentication token.", code="INVALID_TOKEN") from exc

    if payload.get("type") != expected_type:
        raise AuthenticationError("Unexpected token type.", code="INVALID_TOKEN_TYPE")
    return payload
