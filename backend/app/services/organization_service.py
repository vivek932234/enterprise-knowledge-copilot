"""Organization profile management service."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.organization import Organization
from app.models.user import User
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.organization import UpdateOrganizationRequest


class OrganizationService:
    """Retrieves and updates the caller's organization record."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._orgs = OrganizationRepository(session)
        self._audits = AuditLogRepository(session)

    async def get_current(self, organization_id: uuid.UUID) -> Organization:
        org = await self._orgs.get_by_id(organization_id, include_settings=True)
        if org is None:
            raise NotFoundError("Organization not found.")
        return org

    async def update_current(
        self,
        *,
        actor: User,
        payload: UpdateOrganizationRequest,
        ip_address: str | None = None,
    ) -> Organization:
        org = await self.get_current(actor.organization_id)
        org.name = payload.name.strip()
        await self._audits.record(
            organization_id=actor.organization_id,
            user_id=actor.id,
            action="ORGANIZATION_UPDATED",
            resource_type="organization",
            resource_id=str(org.id),
            details={"name": org.name},
            ip_address=ip_address,
        )
        await self._session.commit()
        return org
