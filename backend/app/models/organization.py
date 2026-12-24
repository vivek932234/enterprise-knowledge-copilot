"""Organization and per-organization configuration models."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user import User


class Organization(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tenant organization entity isolating all workspace data."""

    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)

    settings: Mapped[OrganizationSettings | None] = relationship(
        back_populates="organization",
        uselist=False,
        cascade="all, delete-orphan",
    )
    users: Mapped[list[User]] = relationship(back_populates="organization")


class OrganizationSettings(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Configurable RAG, embedding, and LLM parameters scoped per organization."""

    __tablename__ = "organization_settings"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_org_settings_org_id"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_size: Mapped[int] = mapped_column(Integer, nullable=False, default=800)
    chunk_overlap: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    max_retrieval_results: Mapped[int] = mapped_column(Integer, nullable=False, default=8)
    embedding_model: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        default="BAAI/bge-small-en-v1.5",
    )
    llm_model: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        default="gemini-2.5-flash",
    )

    organization: Mapped[Organization] = relationship(back_populates="settings")
