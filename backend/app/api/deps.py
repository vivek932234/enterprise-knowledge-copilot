"""Reusable FastAPI dependencies for DB sessions, auth, tenant RLS, and RBAC."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator, Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import DatabaseManager, set_tenant_context
from app.core.exceptions import AuthenticationError, ForbiddenError
from app.core.security import decode_token
from app.models.enums import UserRole
from app.models.user import User
from app.repositories.user_repository import UserRepository

bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_db_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    db_manager: DatabaseManager = request.app.state.db_manager
    async with db_manager.session_factory() as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]
BearerCredsDep = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


async def get_current_user(
    credentials: BearerCredsDep,
    session: DbSessionDep,
    settings: SettingsDep,
) -> User:
    """Validate Bearer JWT, enforce active user, and set PostgreSQL RLS tenant context."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Missing bearer authentication token.")

    claims = decode_token(credentials.credentials, settings, expected_type="access")
    try:
        user_id = uuid.UUID(claims["sub"])
        organization_id = uuid.UUID(claims["org_id"])
    except (ValueError, KeyError) as exc:
        raise AuthenticationError("Malformed authentication token claims.") from exc

    await set_tenant_context(session, organization_id)
    user = await UserRepository(session).get_by_id_in_org(
        user_id=user_id, organization_id=organization_id
    )
    if user is None or not user.is_active:
        raise AuthenticationError("Authenticated account is inactive or no longer exists.")
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]


def require_roles(*allowed_roles: UserRole) -> Callable[..., object]:
    """Build a FastAPI dependency restricting an endpoint to the given RBAC roles."""
    allowed_set = set(allowed_roles)

    async def _guard(current_user: CurrentUserDep) -> User:
        if current_user.role not in allowed_set:
            raise ForbiddenError("You do not have permission to perform this action.")
        return current_user

    return _guard
