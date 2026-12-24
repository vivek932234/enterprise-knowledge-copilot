"""Organization-scoped user and invitation management service."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.enums import InvitationStatus, UserRole
from app.models.user import User, UserInvitation
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invitation_repository import InvitationRepository
from app.repositories.token_repository import RefreshTokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import InviteUserRequest, UpdateProfileRequest, UpdateUserRequest
from app.services.auth_service import default_invitation_expiry, issue_invitation_token


class UserService:
    """Business logic enforcing RBAC and organization isolation on user records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._users = UserRepository(session)
        self._invites = InvitationRepository(session)
        self._tokens = RefreshTokenRepository(session)
        self._audits = AuditLogRepository(session)

    async def list_users(
        self,
        *,
        organization_id: uuid.UUID,
        page: int,
        page_size: int,
        search: str | None = None,
    ) -> tuple[list[User], int]:
        return await self._users.list_in_org(
            organization_id=organization_id,
            page=page,
            page_size=page_size,
            search=search,
        )

    async def get_user_in_org(
        self, *, user_id: uuid.UUID, organization_id: uuid.UUID
    ) -> User:
        user = await self._users.get_by_id_in_org(
            user_id=user_id, organization_id=organization_id
        )
        if user is None:
            raise NotFoundError("User not found.")
        return user

    async def update_own_profile(
        self,
        *,
        current_user: User,
        payload: UpdateProfileRequest,
        ip_address: str | None = None,
    ) -> User:
        if payload.full_name is not None:
            current_user.full_name = payload.full_name.strip()
        if payload.department is not None:
            current_user.department = payload.department.strip() or None
        await self._audits.record(
            organization_id=current_user.organization_id,
            user_id=current_user.id,
            action="USER_PROFILE_UPDATED",
            resource_type="user",
            resource_id=str(current_user.id),
            ip_address=ip_address,
        )
        await self._session.commit()
        return current_user

    async def invite_user(
        self,
        *,
        actor: User,
        payload: InviteUserRequest,
        ip_address: str | None = None,
    ) -> tuple[UserInvitation, str]:
        if payload.role == UserRole.SUPER_ADMIN and actor.role != UserRole.SUPER_ADMIN:
            raise ForbiddenError("Only SUPER_ADMIN may invite another SUPER_ADMIN.")
        if await self._users.get_by_email_global(payload.email) is not None:
            raise ConflictError("A user with this email already exists.")

        raw_token, token_hash = issue_invitation_token()
        invite = await self._invites.create(
            organization_id=actor.organization_id,
            invited_by_id=actor.id,
            email=payload.email,
            role=payload.role,
            department=payload.department.strip() if payload.department else None,
            token_hash=token_hash,
            expires_at=default_invitation_expiry(),
        )
        await self._audits.record(
            organization_id=actor.organization_id,
            user_id=actor.id,
            action="USER_INVITED",
            resource_type="user_invitation",
            resource_id=str(invite.id),
            details={"email": invite.email, "role": invite.role.value},
            ip_address=ip_address,
        )
        await self._session.commit()
        return invite, raw_token

    async def update_user(
        self,
        *,
        actor: User,
        target_user_id: uuid.UUID,
        payload: UpdateUserRequest,
        ip_address: str | None = None,
    ) -> User:
        target = await self.get_user_in_org(
            user_id=target_user_id, organization_id=actor.organization_id
        )
        if target.id == actor.id and payload.is_active is False:
            raise BadRequestError("You cannot deactivate your own account.")
        if target.id == actor.id and payload.role is not None and payload.role != actor.role:
            raise BadRequestError("You cannot change your own role.")
        if (
            payload.role == UserRole.SUPER_ADMIN or target.role == UserRole.SUPER_ADMIN
        ) and actor.role != UserRole.SUPER_ADMIN:
            raise ForbiddenError("Only SUPER_ADMIN may modify SUPER_ADMIN accounts.")

        if payload.full_name is not None:
            target.full_name = payload.full_name.strip()
        if payload.role is not None:
            target.role = payload.role
        if payload.department is not None:
            target.department = payload.department.strip() or None
        if payload.is_active is not None:
            target.is_active = payload.is_active
            if not payload.is_active:
                await self._tokens.revoke_all_for_user(
                    user_id=target.id, organization_id=actor.organization_id
                )

        await self._audits.record(
            organization_id=actor.organization_id,
            user_id=actor.id,
            action="USER_UPDATED",
            resource_type="user",
            resource_id=str(target.id),
            details={"role": target.role.value, "is_active": target.is_active},
            ip_address=ip_address,
        )
        await self._session.commit()
        return target

    async def deactivate_user(
        self,
        *,
        actor: User,
        target_user_id: uuid.UUID,
        ip_address: str | None = None,
    ) -> None:
        if target_user_id == actor.id:
            raise BadRequestError("You cannot delete your own account.")
        target = await self.get_user_in_org(
            user_id=target_user_id, organization_id=actor.organization_id
        )
        if target.role == UserRole.SUPER_ADMIN and actor.role != UserRole.SUPER_ADMIN:
            raise ForbiddenError("Only SUPER_ADMIN may deactivate a SUPER_ADMIN account.")
        target.is_active = False
        await self._tokens.revoke_all_for_user(
            user_id=target.id, organization_id=actor.organization_id
        )
        await self._audits.record(
            organization_id=actor.organization_id,
            user_id=actor.id,
            action="USER_DEACTIVATED",
            resource_type="user",
            resource_id=str(target.id),
            ip_address=ip_address,
        )
        await self._session.commit()

    async def list_invitations(self, *, organization_id: uuid.UUID) -> list[UserInvitation]:
        return await self._invites.list_in_org(organization_id)

    async def revoke_invitation(
        self,
        *,
        actor: User,
        invitation_id: uuid.UUID,
        ip_address: str | None = None,
    ) -> None:
        invite = await self._invites.get_by_id_in_org(
            invitation_id=invitation_id, organization_id=actor.organization_id
        )
        if invite is None:
            raise NotFoundError("Invitation not found.")
        if invite.status != InvitationStatus.PENDING:
            raise BadRequestError("Only pending invitations can be revoked.")
        invite.status = InvitationStatus.REVOKED
        await self._audits.record(
            organization_id=actor.organization_id,
            user_id=actor.id,
            action="INVITATION_REVOKED",
            resource_type="user_invitation",
            resource_id=str(invite.id),
            ip_address=ip_address,
        )
        await self._session.commit()
