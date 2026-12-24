"""Unit tests for Argon2id password hashing, JWT issuance/verification, and token hashing."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from app.core.config import Settings
from app.core.exceptions import AuthenticationError, ServiceUnavailableError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.enums import UserRole


@pytest.fixture
def jwt_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        jwt_secret_key="test-only-signing-secret-that-is-well-over-32-characters-long",
        jwt_algorithm="HS256",
        access_token_expire_minutes=30,
        refresh_token_expire_days=7,
    )


def test_argon2id_hash_and_verify() -> None:
    hashed = hash_password("StrongPass123")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongPass123", hashed) is True
    assert verify_password("WrongPass123", hashed) is False
    assert verify_password("StrongPass123", "not-a-valid-hash") is False


def test_hash_token_is_deterministic_sha256() -> None:
    digest = hash_token("opaque-token-value")
    assert len(digest) == 64
    assert digest == hash_token("opaque-token-value")
    assert digest != hash_token("different-token-value")


def test_access_token_roundtrip_and_claims(jwt_settings: Settings) -> None:
    user_id = uuid.uuid4()
    org_id = uuid.uuid4()
    token, expires_in = create_access_token(
        user_id=user_id,
        organization_id=org_id,
        role=UserRole.ADMIN,
        settings=jwt_settings,
    )
    assert expires_in == 1800
    claims = decode_token(token, jwt_settings, expected_type="access")
    assert claims["sub"] == str(user_id)
    assert claims["org_id"] == str(org_id)
    assert claims["role"] == "ADMIN"
    assert claims["type"] == "access"


def test_expired_and_tampered_and_wrong_type_tokens_rejected(jwt_settings: Settings) -> None:
    user_id = uuid.uuid4()
    org_id = uuid.uuid4()
    expired, _ = create_access_token(
        user_id=user_id,
        organization_id=org_id,
        role=UserRole.EMPLOYEE,
        settings=jwt_settings,
        expires_delta=timedelta(seconds=-5),
    )
    with pytest.raises(AuthenticationError, match="expired"):
        decode_token(expired, jwt_settings, expected_type="access")

    valid_access, _ = create_access_token(
        user_id=user_id,
        organization_id=org_id,
        role=UserRole.EMPLOYEE,
        settings=jwt_settings,
    )
    with pytest.raises(AuthenticationError, match="Unexpected token type"):
        decode_token(valid_access, jwt_settings, expected_type="refresh")

    other_settings = Settings(
        _env_file=None,
        environment="test",
        jwt_secret_key="completely-different-secret-key-also-over-32-characters",
    )
    with pytest.raises(AuthenticationError, match="Invalid"):
        decode_token(valid_access, other_settings, expected_type="access")

    refresh_token, jti, _ = create_refresh_token(
        user_id=user_id,
        organization_id=org_id,
        family_id=uuid.uuid4(),
        settings=jwt_settings,
    )
    assert jti
    with pytest.raises(AuthenticationError, match="Unexpected token type"):
        decode_token(refresh_token, jwt_settings, expected_type="access")


def test_missing_jwt_secret_refuses_to_sign() -> None:
    settings = Settings(_env_file=None, environment="test", jwt_secret_key=None)
    with pytest.raises(ServiceUnavailableError):
        create_access_token(
            user_id=uuid.uuid4(),
            organization_id=uuid.uuid4(),
            role=UserRole.VIEWER,
            settings=settings,
        )
