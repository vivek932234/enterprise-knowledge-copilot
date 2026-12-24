"""Data-access layer for organization user invitations."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import InvitationStatus, UserRole
from app.models.user import UserInvitation


class InvitationRepository:
    """Manages tenant-scoped invitations with hashed one-time tokens."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        organization_id: uuid.UUID,
        invited_by_id: uuid.UUID,
        email: str,
        role: UserRole,
        department: str | None,
        token_hash: str,
        expires_at: datetime,
    ) -> UserInvitation:
        invite = UserInvitation(
            organization_id=organization_id,
            invited_by_id=invited_by_id,
            email=email.lower(),
            role=role,
            department=department,
            token_hash=token_hash,
            status=InvitationStatus.PENDING,
            expires_at=expires_at,
        )
        self._session.add(invite)
        await self._session.flush()
        return invite

    async def get_by_token_hash_for_update(self, token_hash: str) -> UserInvitation | None:
        stmt = (
            select(UserInvitation)
            .where(UserInvitation.token_hash == token_hash)
            .with_for_update()
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_id_in_org(
        self, *, invitation_id: uuid.UUID, organization_id: uuid.UUID
    ) -> UserInvitation | None:
        stmt = select(UserInvitation).where(
            UserInvitation.id == invitation_id,
            UserInvitation.organization_id == organization_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_in_org(self, organization_id: uuid.UUID) -> list[UserInvitation]:
        stmt = (
            select(UserInvitation)
            .where(UserInvitation.organization_id == organization_id)
            .order_by(UserInvitation.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())
