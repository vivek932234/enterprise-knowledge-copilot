"""Enable PostgreSQL RLS policies and create restricted read-only SQL Agent role.

Revision ID: 0003_rls_and_readonly_role
Revises: 0002_core_schema_rls
Create Date: 2026-12-25
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003_rls_and_readonly_role"
down_revision: str | None = "0002_core_schema_rls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TENANT_TABLES: tuple[str, ...] = (
    "organization_settings",
    "users",
    "refresh_tokens",
    "user_invitations",
    "documents",
    "document_versions",
    "collections",
    "document_collections",
    "document_chunks",
    "document_processing_jobs",
    "conversations",
    "messages",
    "message_sources",
    "feedback",
    "agent_executions",
    "tool_execution_logs",
    "support_tickets",
    "reports",
    "audit_logs",
    "evaluation_runs",
    "evaluation_results",
)

SQL_AGENT_ALLOWED_TABLES: tuple[str, ...] = (
    "support_tickets",
    "documents",
    "conversations",
    "agent_executions",
)

TENANT_EXPR = "NULLIF(current_setting('app.current_organization_id', true), '')::uuid"


def upgrade() -> None:
    # Tenant isolation on organizations table itself (matched by id).
    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organizations FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY tenant_isolation_organizations ON organizations
        USING (id = {TENANT_EXPR})
        WITH CHECK (id = {TENANT_EXPR})
        """
    )

    # Tenant isolation on every organization_id-scoped table.
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{table} ON {table}
            USING (organization_id = {TENANT_EXPR})
            WITH CHECK (organization_id = {TENANT_EXPR})
            """
        )

    # Restricted read-only role for SQL Agent (NOLOGIN by default; no hardcoded password).
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sql_agent_ro') THEN
                CREATE ROLE sql_agent_ro NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
                    NOREPLICATION NOBYPASSRLS;
            END IF;
        END
        $$;
        """
    )
    op.execute("REVOKE ALL ON SCHEMA public FROM sql_agent_ro")
    op.execute("GRANT USAGE ON SCHEMA public TO sql_agent_ro")
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM sql_agent_ro")
    for table in SQL_AGENT_ALLOWED_TABLES:
        op.execute(f"GRANT SELECT ON TABLE {table} TO sql_agent_ro")
    op.execute("ALTER ROLE sql_agent_ro SET default_transaction_read_only = on")
    op.execute("ALTER ROLE sql_agent_ro SET statement_timeout = '5s'")


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sql_agent_ro') THEN
                REVOKE ALL ON ALL TABLES IN SCHEMA public FROM sql_agent_ro;
                REVOKE ALL ON SCHEMA public FROM sql_agent_ro;
                DROP ROLE sql_agent_ro;
            END IF;
        END
        $$;
        """
    )

    for table in reversed(TENANT_TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{table} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    op.execute("DROP POLICY IF EXISTS tenant_isolation_organizations ON organizations")
    op.execute("ALTER TABLE organizations NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organizations DISABLE ROW LEVEL SECURITY")
