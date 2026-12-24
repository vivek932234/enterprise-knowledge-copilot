"""Organization workspace management endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db_session, require_roles
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import InvitationResponse
from app.schemas.organization import OrganizationDetailResponse, UpdateOrganizationRequest
from app.services.organization_service import OrganizationService
from app.services.user_service import UserService

router = APIRouter(prefix="/organizations", tags=["organizations"])

_ADMIN_ROLES = (UserRole.SUPER_ADMIN, UserRole.ADMIN)


@router.get(
    "/current",
    response_model=OrganizationDetailResponse,
    summary="Get current organization and settings",
)
async def get_current_organization(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationDetailResponse:
    org = await OrganizationService(session).get_current(current_user.organization_id)
    return OrganizationDetailResponse.model_validate(org)


@router.patch(
    "/current",
    response_model=OrganizationDetailResponse,
    summary="Update current organization name",
)
async def update_current_organization(
    payload: UpdateOrganizationRequest,
    request: Request,
    current_user: User = Depends(require_roles(*_ADMIN_ROLES)),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationDetailResponse:
    org = await OrganizationService(session).update_current(
        actor=current_user,
        payload=payload,
        ip_address=request.client.host if request.client else None,
    )
    return OrganizationDetailResponse.model_validate(org)


@router.get(
    "/current/invitations",
    response_model=list[InvitationResponse],
    summary="List organization invitations",
)
async def list_invitations(
    current_user: User = Depends(require_roles(*_ADMIN_ROLES)),
    session: AsyncSession = Depends(get_db_session),
) -> list[InvitationResponse]:
    invites = await UserService(session).list_invitations(
        organization_id=current_user.organization_id
    )
    return [InvitationResponse.model_validate(item) for item in invites]


@router.delete(
    "/current/invitations/{invitation_id}",
    summary="Revoke a pending organization invitation",
)
async def revoke_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_roles(*_ADMIN_ROLES)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    await UserService(session).revoke_invitation(
        actor=current_user,
        invitation_id=invitation_id,
        ip_address=request.client.host if request.client else None,
    )
    return {"status": "revoked"}
