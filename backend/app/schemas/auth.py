"""Pydantic schemas for authentication, tokens, and invitations."""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.enums import InvitationStatus, UserRole

_PASSWORD_UPPER = re.compile(r"[A-Z]")
_PASSWORD_LOWER = re.compile(r"[a-z]")
_PASSWORD_DIGIT = re.compile(r"\d")


def validate_password_strength(value: str) -> str:
    """Enforce baseline password complexity policy."""
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(value) > 128:
        raise ValueError("Password must be at most 128 characters long.")
    if not _PASSWORD_UPPER.search(value):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not _PASSWORD_LOWER.search(value):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not _PASSWORD_DIGIT.search(value):
        raise ValueError("Password must contain at least one digit.")
    return value


class OrganizationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    updated_at: datetime


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    full_name: str
    email: EmailStr
    role: UserRole
    department: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class RegisterRequest(BaseModel):
    organization_name: str = Field(min_length=2, max_length=200)
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str
    department: str | None = Field(default=None, max_length=100)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return validate_password_strength(value)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class RefreshRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=10)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=10)


class AcceptInviteRequest(BaseModel):
    token: str = Field(min_length=16, max_length=512)
    full_name: str = Field(min_length=2, max_length=200)
    password: str

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return validate_password_strength(value)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserSummary
    organization: OrganizationSummary


class AuthMeResponse(BaseModel):
    user: UserSummary
    organization: OrganizationSummary


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    department: str | None = Field(default=None, max_length=100)


class InviteUserRequest(BaseModel):
    email: EmailStr
    role: UserRole = UserRole.EMPLOYEE
    department: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class InvitationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    email: EmailStr
    role: UserRole
    department: str | None = None
    status: InvitationStatus
    expires_at: datetime
    created_at: datetime


class InviteCreatedResponse(BaseModel):
    invitation: InvitationResponse
    invite_token: str
    delivery_status: str = "manual_link_only"


class UpdateUserRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    role: UserRole | None = None
    department: str | None = Field(default=None, max_length=100)
    is_active: bool | None = None


class PaginatedUsersResponse(BaseModel):
    items: list[UserSummary]
    total: int
    page: int
    page_size: int
