"""Enable pgvector extension in PostgreSQL.

Revision ID: 0001_enable_pgvector
Revises:
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001_enable_pgvector"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    # Keep pgvector extension intact on downgrade if other schemas depend on it.
    op.execute("DROP EXTENSION IF EXISTS vector")
