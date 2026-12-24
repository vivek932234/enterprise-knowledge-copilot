"""Authentication, token rotation/revocation, and invitation business logic."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.database import set_tenant_context
from app.core.exceptions import AuthenticationError, BadRequestError, ConflictError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_secret_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    verify_password,
)
from app.models.enums import InvitationStatus, UserRole
from app.models.organization import Organization
from app.models.user import User
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invitation_repository import InvitationRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.token_repository import RefreshTokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    AcceptInviteRequest,
    LoginRequest,
    OrganizationSummary,
    RegisterRequest,
    TokenResponse,
    UserSummary,
)

_SLUG_CLEAN = re.compile(r"[^a-z0-9]+")


def _slugify(name: str) -> str:
    base = _SLUG_CLEAN.sub("-", name.strip().lower()).strip("-") or "workspace"
    return base[:90]


class AuthService:
    """Orchestrates registration, login, token rotation, logout, and invite acceptance."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._orgs = OrganizationRepository(session)
        self._users = UserRepository(session)
        self._tokens = RefreshTokenRepository(session)
        self._invites = InvitationRepository(session)
        self._audits = AuditLogRepository(session)

    async def _unique_slug(self, name: str) -> str:
        base = _slugify(name)
        candidate = base
        counter = 0
        while await self._orgs.get_by_slug(candidate) is not None:
            counter += 1
            candidate = f"{base[:80]}-{uuid.uuid4().hex[:6]}"
            if counter > 10:
                candidate = f"org-{uuid.uuid4().hex[:12]}"
                break
        return candidate

    async def _issue_token_pair(
        self,
        *,
        user: User,
        organization: Organization,
        family_id: uuid.UUID | None = None,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> tuple[TokenResponse, uuid.UUID]:
        active_family = family_id or uuid.uuid4()
        access_token, expires_in = create_access_token(
            user_id=user.id,
            organization_id=user.organization_id,
            role=user.role,
            settings=self._settings,
        )
        refresh_token, _jti, refresh_exp = create_refresh_token(
            user_id=user.id,
            organization_id=user.organization_id,
            family_id=active_family,
            settings=self._settings,
        )
        token_record = await self._tokens.create(
            organization_id=user.organization_id,
            user_id=user.id,
            token_hash=hash_token(refresh_token),
            family_id=active_family,
            expires_at=refresh_exp,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        response = TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=expires_in,
            user=UserSummary.model_validate(user),
            organization=OrganizationSummary.model_validate(organization),
        )
        return response, token_record.id

    async def register(
        self,
        payload: RegisterRequest,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenResponse:
        if await self._users.get_by_email_global(payload.email) is not None:
            raise ConflictError("An account with this email already exists.")

        slug = await self._unique_slug(payload.organization_name)
        organization = await self._orgs.create(name=payload.organization_name.strip(), slug=slug)
        await set_tenant_context(self._session, organization.id)

        user = await self._users.create(
            organization_id=organization.id,
            full_name=payload.full_name.strip(),
            email=payload.email,
            password_hash=hash_password(payload.password),
            role=UserRole.ADMIN,
            department=payload.department.strip() if payload.department else None,
        )
        tokens, _ = await self._issue_token_pair(
            user=user,
            organization=organization,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self._audits.record(
            organization_id=organization.id,
            user_id=user.id,
            action="AUTH_REGISTER",
            resource_type="user",
            resource_id=str(user.id),
            details={"organization_slug": organization.slug, "role": user.role.value},
            ip_address=ip_address,
        )
        await self._session.commit()
        return tokens

    async def login(
        self,
        payload: LoginRequest,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenResponse:
        user = await self._users.get_by_email_global(payload.email)
        if user is None or not verify_password(payload.password, user.password_hash):
            raise AuthenticationError("Invalid email or password.", code="INVALID_CREDENTIALS")
        if not user.is_active:
            raise AuthenticationError("This account has been deactivated.", code="ACCOUNT_DISABLED")

        await set_tenant_context(self._session, user.organization_id)
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(payload.password)

        organization = await self._orgs.get_by_id(user.organization_id)
        if organization is None:
            raise AuthenticationError("Workspace not found.", code="INVALID_CREDENTIALS")

        tokens, _ = await self._issue_token_pair(
            user=user,
            organization=organization,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self._audits.record(
            organization_id=user.organization_id,
            user_id=user.id,
            action="AUTH_LOGIN",
            resource_type="user",
            resource_id=str(user.id),
            ip_address=ip_address,
        )
        await self._session.commit()
        return tokens

    async def refresh(
        self,
        raw_refresh_token: str,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenResponse:
        claims = decode_token(raw_refresh_token, self._settings, expected_type="refresh")
        token_hash = hash_token(raw_refresh_token)
        record = await self._tokens.get_by_hash_for_update(token_hash)

        if record is None:
            raise AuthenticationError("Refresh token is not recognized.", code="INVALID_TOKEN")

        await set_tenant_context(self._session, record.organization_id)
        now = datetime.now(UTC)

        # Reuse detection: if a rotated/revoked token is replayed, revoke the family.
        if record.revoked_at is not None or record.replaced_by_id is not None:
            await self._tokens.revoke_family(record.family_id)
            await self._audits.record(
                organization_id=record.organization_id,
                user_id=record.user_id,
                action="REFRESH_TOKEN_REUSE_DETECTED",
                resource_type="refresh_token",
                resource_id=str(record.id),
                ip_address=ip_address,
            )
            await self._session.commit()
            raise AuthenticationError(
                "Refresh token has been revoked. Please sign in again.",
                code="TOKEN_REVOKED",
            )

        if record.expires_at <= now:
            record.revoked_at = now
            await self._session.commit()
            raise AuthenticationError("Refresh token has expired.", code="TOKEN_EXPIRED")

        user_id = uuid.UUID(claims["sub"])
        org_id = uuid.UUID(claims["org_id"])
        if record.user_id != user_id or record.organization_id != org_id:
            await self._tokens.revoke_family(record.family_id)
            await self._session.commit()
            raise AuthenticationError("Token claim mismatch.", code="INVALID_TOKEN")

        user = await self._users.get_by_id_in_org(user_id=user_id, organization_id=org_id)
        if user is None or not user.is_active:
            await self._tokens.revoke_family(record.family_id)
            await self._session.commit()
            raise AuthenticationError(
                "Account is inactive or unavailable.",
                code="ACCOUNT_DISABLED",
            )

        organization = await self._orgs.get_by_id(org_id)
        if organization is None:
            raise AuthenticationError("Workspace not found.", code="INVALID_TOKEN")

        new_tokens, new_token_id = await self._issue_token_pair(
            user=user,
            organization=organization,
            family_id=record.family_id,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        record.revoked_at = now
        record.replaced_by_id = new_token_id
        await self._session.commit()
        return new_tokens

    async def logout(
        self,
        raw_refresh_token: str | None,
        *,
        ip_address: str | None = None,
    ) -> None:
        if not raw_refresh_token:
            return
        token_hash = hash_token(raw_refresh_token)
        record = await self._tokens.get_by_hash_for_update(token_hash)
        if record is None:
            return

        await set_tenant_context(self._session, record.organization_id)
        await self._tokens.revoke_family(record.family_id)
        await self._audits.record(
            organization_id=record.organization_id,
            user_id=record.user_id,
            action="AUTH_LOGOUT",
            resource_type="refresh_token",
            resource_id=str(record.id),
            ip_address=ip_address,
        )
        await self._session.commit()

    async def accept_invite(
        self,
        payload: AcceptInviteRequest,
        *,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> TokenResponse:
        invite = await self._invites.get_by_token_hash_for_update(hash_token(payload.token))
        if invite is None:
            raise BadRequestError("Invitation token is invalid.")

        await set_tenant_context(self._session, invite.organization_id)
        now = datetime.now(UTC)
        if invite.status != InvitationStatus.PENDING:
            raise BadRequestError("Invitation has already been used or revoked.")
        if invite.expires_at <= now:
            invite.status = InvitationStatus.EXPIRED
            await self._session.commit()
            raise BadRequestError("Invitation token has expired.")

        if await self._users.get_by_email_global(invite.email) is not None:
            raise ConflictError("An account with the invited email already exists.")

        user = await self._users.create(
            organization_id=invite.organization_id,
            full_name=payload.full_name.strip(),
            email=invite.email,
            password_hash=hash_password(payload.password),
            role=invite.role,
            department=invite.department,
        )
        invite.status = InvitationStatus.ACCEPTED
        invite.accepted_at = now

        organization = await self._orgs.get_by_id(invite.organization_id)
        if organization is None:
            raise BadRequestError("Target organization no longer exists.")

        tokens, _ = await self._issue_token_pair(
            user=user,
            organization=organization,
            user_agent=user_agent,
            ip_address=ip_address,
        )
        await self._audits.record(
            organization_id=invite.organization_id,
            user_id=user.id,
            action="INVITATION_ACCEPTED",
            resource_type="user_invitation",
            resource_id=str(invite.id),
            details={"role": user.role.value},
            ip_address=ip_address,
        )
        await self._session.commit()
        return tokens


def default_invitation_expiry(days: int = 7) -> datetime:
    return datetime.now(UTC) + timedelta(days=days)


def issue_invitation_token() -> tuple[str, str]:
    """Return `(raw_token_for_caller, sha256_hash_for_db)`."""
    raw = generate_secret_token(32)
    return raw, hash_token(raw)
