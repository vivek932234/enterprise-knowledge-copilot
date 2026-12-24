"""Pydantic schemas for organization details and settings."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class OrganizationSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    chunk_size: int
    chunk_overlap: int
    max_retrieval_results: int
    embedding_model: str
    llm_model: str
    updated_at: datetime


class OrganizationDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    updated_at: datetime
    settings: OrganizationSettingsResponse | None = None


class UpdateOrganizationRequest(BaseModel):
    name: str = Field(min_length=2, max_length=200)
