"""Data-access layer for organizations and organization settings."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.organization import Organization, OrganizationSettings


class OrganizationRepository:
    """Encapsulates persistence for organizations and their RAG settings."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(
        self, organization_id: uuid.UUID, *, include_settings: bool = False
    ) -> Organization | None:
        stmt = select(Organization).where(Organization.id == organization_id)
        if include_settings:
            stmt = stmt.options(selectinload(Organization.settings))
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Organization | None:
        result = await self._session.execute(select(Organization).where(Organization.slug == slug))
        return result.scalar_one_or_none()

    async def create(self, *, name: str, slug: str) -> Organization:
        org = Organization(name=name, slug=slug)
        self._session.add(org)
        await self._session.flush()
        settings = OrganizationSettings(organization_id=org.id)
        self._session.add(settings)
        await self._session.flush()
        return org
