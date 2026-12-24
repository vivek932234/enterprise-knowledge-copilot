"""Authentication endpoints: register, login, refresh rotation, logout, me, accept-invite."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_app_settings, get_current_user, get_db_session
from app.core.config import Settings
from app.core.exceptions import AuthenticationError
from app.core.rate_limit import rate_limit
from app.models.user import User
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.auth import (
    AcceptInviteRequest,
    AuthMeResponse,
    LoginRequest,
    LogoutRequest,
    OrganizationSummary,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UpdateProfileRequest,
    UserSummary,
)
from app.services.auth_service import AuthService
from app.services.user_service import UserService

router = APIRouter(prefix="/auth", tags=["authentication"])

REFRESH_COOKIE_NAME = "copilot_refresh_token"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, refresh_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.environment in {"staging", "production"},
        samesite="lax",
        max_age=settings.refresh_token_expire_days * 86400,
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        httponly=True,
        secure=settings.environment in {"staging", "production"},
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
    )


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_register", max_requests=10, window_seconds=60))],
    summary="Register a new organization and initial ADMIN account",
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    service = AuthService(session, settings)
    tokens = await service.register(
        payload,
        user_agent=request.headers.get("User-Agent"),
        ip_address=_client_ip(request),
    )
    _set_refresh_cookie(response, tokens.refresh_token, settings)
    return tokens


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit("auth_login", max_requests=15, window_seconds=60))],
    summary="Sign in with email and password",
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    service = AuthService(session, settings)
    tokens = await service.login(
        payload,
        user_agent=request.headers.get("User-Agent"),
        ip_address=_client_ip(request),
    )
    _set_refresh_cookie(response, tokens.refresh_token, settings)
    return tokens


@router.post(
    "/refresh",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit("auth_refresh", max_requests=30, window_seconds=60))],
    summary="Rotate refresh token and issue a new access/refresh pair",
)
async def refresh_tokens(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    raw_token = (
        payload.refresh_token
        if payload and payload.refresh_token
        else request.cookies.get(REFRESH_COOKIE_NAME)
    )
    if not raw_token:
        raise AuthenticationError("Refresh token is required.", code="MISSING_REFRESH_TOKEN")

    service = AuthService(session, settings)
    try:
        tokens = await service.refresh(
            raw_token,
            user_agent=request.headers.get("User-Agent"),
            ip_address=_client_ip(request),
        )
    except AuthenticationError:
        _clear_refresh_cookie(response, settings)
        raise

    _set_refresh_cookie(response, tokens.refresh_token, settings)
    return tokens


@router.post(
    "/logout",
    summary="Revoke refresh token family and clear auth cookie",
)
async def logout(
    request: Request,
    response: Response,
    payload: LogoutRequest | None = None,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, str]:
    raw_token = (
        payload.refresh_token
        if payload and payload.refresh_token
        else request.cookies.get(REFRESH_COOKIE_NAME)
    )
    service = AuthService(session, settings)
    await service.logout(raw_token, ip_address=_client_ip(request))
    _clear_refresh_cookie(response, settings)
    return {"status": "logged_out"}


@router.post(
    "/accept-invite",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_accept_invite", max_requests=10, window_seconds=60))],
    summary="Accept an organization invitation and create account",
)
async def accept_invite(
    payload: AcceptInviteRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    service = AuthService(session, settings)
    tokens = await service.accept_invite(
        payload,
        user_agent=request.headers.get("User-Agent"),
        ip_address=_client_ip(request),
    )
    _set_refresh_cookie(response, tokens.refresh_token, settings)
    return tokens


@router.get("/me", response_model=AuthMeResponse, summary="Get authenticated user and workspace")
async def get_me(
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> AuthMeResponse:
    org = await OrganizationRepository(session).get_by_id(current_user.organization_id)
    if org is None:
        raise AuthenticationError("Workspace not found.")
    return AuthMeResponse(
        user=UserSummary.model_validate(current_user),
        organization=OrganizationSummary.model_validate(org),
    )


@router.patch("/me", response_model=UserSummary, summary="Update authenticated user profile")
async def update_me(
    payload: UpdateProfileRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> UserSummary:
    updated = await UserService(session).update_own_profile(
        current_user=current_user,
        payload=payload,
        ip_address=_client_ip(request),
    )
    return UserSummary.model_validate(updated)
