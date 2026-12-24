"""Data-access layer for users, strictly scoped by organization."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import UserRole
from app.models.user import User


class UserRepository:
    """Encapsulates user queries with mandatory organization scoping."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_email_global(self, email: str) -> User | None:
        """Lookup by globally unique email (used only during login/registration)."""
        result = await self._session.execute(select(User).where(User.email == email.lower()))
        return result.scalar_one_or_none()

    async def get_by_id_in_org(
        self, *, user_id: uuid.UUID, organization_id: uuid.UUID
    ) -> User | None:
        result = await self._session.execute(
            select(User).where(User.id == user_id, User.organization_id == organization_id)
        )
        return result.scalar_one_or_none()

    async def list_in_org(
        self,
        *,
        organization_id: uuid.UUID,
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
    ) -> tuple[list[User], int]:
        filters = [User.organization_id == organization_id]
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(User.full_name.ilike(pattern) | User.email.ilike(pattern))

        count_stmt = select(func.count(User.id)).where(*filters)
        total = int((await self._session.execute(count_stmt)).scalar_one())

        stmt = (
            select(User)
            .where(*filters)
            .order_by(User.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        return rows, total

    async def create(
        self,
        *,
        organization_id: uuid.UUID,
        full_name: str,
        email: str,
        password_hash: str,
        role: UserRole,
        department: str | None = None,
    ) -> User:
        user = User(
            organization_id=organization_id,
            full_name=full_name,
            email=email.lower(),
            password_hash=password_hash,
            role=role,
            department=department,
            is_active=True,
        )
        self._session.add(user)
        await self._session.flush()
        return user
