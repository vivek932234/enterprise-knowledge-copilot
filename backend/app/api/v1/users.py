"""Organization-scoped user management endpoints with RBAC enforcement."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session, require_roles
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import (
    InvitationResponse,
    InviteCreatedResponse,
    InviteUserRequest,
    PaginatedUsersResponse,
    UpdateUserRequest,
    UserSummary,
)
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["users"])

_READ_ROLES = (UserRole.SUPER_ADMIN, UserRole.ADMIN, UserRole.MANAGER)
_ADMIN_ROLES = (UserRole.SUPER_ADMIN, UserRole.ADMIN)


@router.get("", response_model=PaginatedUsersResponse, summary="List users in organization")
async def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=200),
    current_user: User = Depends(require_roles(*_READ_ROLES)),
    session: AsyncSession = Depends(get_db_session),
) -> PaginatedUsersResponse:
    rows, total = await UserService(session).list_users(
        organization_id=current_user.organization_id,
        page=page,
        page_size=page_size,
        search=search,
    )
    return PaginatedUsersResponse(
        items=[UserSummary.model_validate(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{user_id}", response_model=UserSummary, summary="Get user in organization")
async def get_user(
    user_id: uuid.UUID,
    current_user: User = Depends(require_roles(*_READ_ROLES)),
    session: AsyncSession = Depends(get_db_session),
) -> UserSummary:
    user = await UserService(session).get_user_in_org(
        user_id=user_id, organization_id=current_user.organization_id
    )
    return UserSummary.model_validate(user)


@router.post(
    "/invite",
    response_model=InviteCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Invite a user into the current organization",
)
async def invite_user(
    payload: InviteUserRequest,
    request: Request,
    current_user: User = Depends(require_roles(*_ADMIN_ROLES)),
    session: AsyncSession = Depends(get_db_session),
) -> InviteCreatedResponse:
    invite, raw_token = await UserService(session).invite_user(
        actor=current_user,
        payload=payload,
        ip_address=request.client.host if request.client else None,
    )
    return InviteCreatedResponse(
        invitation=InvitationResponse.model_validate(invite),
        invite_token=raw_token,
        delivery_status="manual_link_only",
    )


@router.patch("/{user_id}", response_model=UserSummary, summary="Update user in organization")
async def update_user(
    user_id: uuid.UUID,
    payload: UpdateUserRequest,
    request: Request,
    current_user: User = Depends(require_roles(*_ADMIN_ROLES)),
    session: AsyncSession = Depends(get_db_session),
) -> UserSummary:
    updated = await UserService(session).update_user(
        actor=current_user,
        target_user_id=user_id,
        payload=payload,
        ip_address=request.client.host if request.client else None,
    )
    return UserSummary.model_validate(updated)


@router.delete(
    "/{user_id}",
    summary="Deactivate a user in the current organization",
)
async def delete_user(
    user_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles(*_ADMIN_ROLES)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await UserService(session).deactivate_user(
        actor=current_user,
        target_user_id=user_id,
        ip_address=request.client.host if request.client else None,
    )
    return {"status": "deactivated"}
