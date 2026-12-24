"""Live PostgreSQL integration tests for auth, RBAC, isolation, RLS, and sql_agent_ro.

Runs when RUN_DB_TESTS=1 (executed inside the backend container against migrated Postgres).
"""

from __future__ import annotations

import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.database import DatabaseManager
from app.core.redis import RedisManager
from app.core.security import create_access_token
from app.main import create_app
from app.models.agent import SupportTicket
from app.models.enums import TicketPriority, TicketStatus, UserRole
from app.models.organization import Organization
from app.models.user import User

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 to run live PostgreSQL auth/RLS integration tests.",
)


async def test_full_auth_rbac_tenant_isolation_and_rls_lifecycle() -> None:
    settings = get_settings()
    db_manager = DatabaseManager(settings)
    redis_manager = RedisManager(settings)
    app = create_app(settings, db_manager=db_manager, redis_manager=redis_manager)

    suffix = uuid.uuid4().hex[:8]
    email_a = f"admin-a-{suffix}@example.com"
    email_b = f"admin-b-{suffix}@example.com"
    emp_email = f"emp-a-{suffix}@example.com"
    viewer_email = f"viewer-a-{suffix}@example.com"
    strong_pw = "Str0ng!Pass#2026"
    created_org_ids: list[uuid.UUID] = []

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Register Org A + weak password + duplicate email
            weak = await client.post(
                "/api/v1/auth/register",
                json={
                    "organization_name": f"Org A {suffix}",
                    "full_name": "Admin A",
                    "email": email_a,
                    "password": "weak",
                },
            )
            assert weak.status_code == 422

            reg_a = await client.post(
                "/api/v1/auth/register",
                json={
                    "organization_name": f"Org A {suffix}",
                    "full_name": "Admin A",
                    "email": email_a,
                    "password": strong_pw,
                    "department": "Engineering",
                },
            )
            assert reg_a.status_code == 201, reg_a.text
            data_a = reg_a.json()
            org_a_id = uuid.UUID(data_a["organization"]["id"])
            user_a_id = uuid.UUID(data_a["user"]["id"])
            created_org_ids.append(org_a_id)
            assert data_a["user"]["role"] == "ADMIN"
            assert "copilot_refresh_token" in reg_a.cookies

            dup = await client.post(
                "/api/v1/auth/register",
                json={
                    "organization_name": f"Dup {suffix}",
                    "full_name": "Dup Admin",
                    "email": email_a,
                    "password": strong_pw,
                },
            )
            assert dup.status_code == 409

            # Verify password is stored as Argon2id hash in PostgreSQL
            async with db_manager.session_factory() as session:
                db_user = (
                    await session.execute(select(User).where(User.id == user_a_id))
                ).scalar_one()
                assert db_user.password_hash.startswith("$argon2id$")

            # 2. Invalid login rejected; valid login succeeds
            bad_login = await client.post(
                "/api/v1/auth/login",
                json={"email": email_a, "password": "WrongPassword123"},
            )
            assert bad_login.status_code == 401

            login_a = await client.post(
                "/api/v1/auth/login",
                json={"email": email_a, "password": strong_pw},
            )
            assert login_a.status_code == 200
            access_a = login_a.json()["access_token"]
            refresh_a1 = login_a.json()["refresh_token"]
            headers_a = {"Authorization": f"Bearer {access_a}"}

            # 3. Unauthenticated & expired token rejection
            assert (await client.get("/api/v1/auth/me")).status_code == 401

            from datetime import timedelta

            expired_access, _ = create_access_token(
                user_id=user_a_id,
                organization_id=org_a_id,
                role=UserRole.ADMIN,
                settings=settings,
                expires_delta=timedelta(seconds=-10),
            )
            expired_resp = await client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {expired_access}"},
            )
            assert expired_resp.status_code == 401
            assert expired_resp.json()["error"]["code"] == "TOKEN_EXPIRED"

            me_a = await client.get("/api/v1/auth/me", headers=headers_a)
            assert me_a.status_code == 200
            assert me_a.json()["user"]["email"] == email_a

            # 4. Refresh rotation + reuse detection revokes entire token family
            rot = await client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": refresh_a1},
            )
            assert rot.status_code == 200
            refresh_a2 = rot.json()["refresh_token"]
            assert refresh_a2 != refresh_a1

            reused = await client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": refresh_a1},
            )
            assert reused.status_code == 401
            assert reused.json()["error"]["code"] == "TOKEN_REVOKED"

            # After reuse detection, even the newer refresh token in the family must fail!
            after_reuse = await client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": refresh_a2},
            )
            assert after_reuse.status_code == 401

            # 5. Logout revokes active refresh token
            login_a2 = await client.post(
                "/api/v1/auth/login",
                json={"email": email_a, "password": strong_pw},
            )
            refresh_for_logout = login_a2.json()["refresh_token"]
            logout_resp = await client.post(
                "/api/v1/auth/logout",
                json={"refresh_token": refresh_for_logout},
            )
            assert logout_resp.status_code == 200
            post_logout = await client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": refresh_for_logout},
            )
            assert post_logout.status_code == 401

            # 6. Register Org B & verify strict cross-tenant isolation
            reg_b = await client.post(
                "/api/v1/auth/register",
                json={
                    "organization_name": f"Org B {suffix}",
                    "full_name": "Admin B",
                    "email": email_b,
                    "password": strong_pw,
                },
            )
            assert reg_b.status_code == 201
            data_b = reg_b.json()
            org_b_id = uuid.UUID(data_b["organization"]["id"])
            user_b_id = uuid.UUID(data_b["user"]["id"])
            created_org_ids.append(org_b_id)
            headers_b = {"Authorization": f"Bearer {data_b['access_token']}"}

            # Admin A cannot read, update, or delete Admin B (404 avoids leakage)
            get_b = await client.get(f"/api/v1/users/{user_b_id}", headers=headers_a)
            assert get_b.status_code == 404
            assert (
                await client.patch(
                    f"/api/v1/users/{user_b_id}",
                    headers=headers_a,
                    json={"full_name": "Hacked"},
                )
            ).status_code == 404
            assert (
                await client.delete(f"/api/v1/users/{user_b_id}", headers=headers_a)
            ).status_code == 404

            list_a = (await client.get("/api/v1/users", headers=headers_a)).json()
            assert {u["email"] for u in list_a["items"]} == {email_a}

            # 7. Invitations + RBAC checks
            super_invite = await client.post(
                "/api/v1/users/invite",
                headers=headers_a,
                json={"email": f"sa-{suffix}@example.com", "role": "SUPER_ADMIN"},
            )
            assert super_invite.status_code == 403

            inv_emp = await client.post(
                "/api/v1/users/invite",
                headers=headers_a,
                json={"email": emp_email, "role": "EMPLOYEE", "department": "Support"},
            )
            assert inv_emp.status_code == 201
            emp_token = inv_emp.json()["invite_token"]
            emp_inv_id = inv_emp.json()["invitation"]["id"]

            # Org B cannot revoke Org A's invitation
            assert (
                await client.delete(
                    f"/api/v1/organizations/current/invitations/{emp_inv_id}",
                    headers=headers_b,
                )
            ).status_code == 404

            acc_emp = await client.post(
                "/api/v1/auth/accept-invite",
                json={"token": emp_token, "full_name": "Emp A", "password": strong_pw},
            )
            assert acc_emp.status_code == 201
            assert acc_emp.json()["user"]["role"] == "EMPLOYEE"
            assert acc_emp.json()["organization"]["id"] == str(org_a_id)
            emp_headers = {"Authorization": f"Bearer {acc_emp.json()['access_token']}"}

            # Reusing accepted invite token rejected
            assert (
                await client.post(
                    "/api/v1/auth/accept-invite",
                    json={"token": emp_token, "full_name": "Dup", "password": strong_pw},
                )
            ).status_code == 400

            # EMPLOYEE forbidden from admin/manager endpoints
            assert (await client.get("/api/v1/users", headers=emp_headers)).status_code == 403
            assert (
                await client.post(
                    "/api/v1/users/invite",
                    headers=emp_headers,
                    json={"email": viewer_email, "role": "VIEWER"},
                )
            ).status_code == 403
            assert (
                await client.patch(
                    "/api/v1/organizations/current",
                    headers=emp_headers,
                    json={"name": "Unauthorized Rename"},
                )
            ).status_code == 403

            # Admin self-protection
            assert (
                await client.delete(f"/api/v1/users/{user_a_id}", headers=headers_a)
            ).status_code == 400

            # 8. Verify PostgreSQL RLS + sql_agent_ro restricted read-only permissions
            async with db_manager.session_factory() as session:
                session.add_all(
                    [
                        SupportTicket(
                            organization_id=org_a_id,
                            created_by_id=user_a_id,
                            title=f"Org A Ticket {suffix}",
                            description="A ticket",
                            status=TicketStatus.OPEN,
                            priority=TicketPriority.MEDIUM,
                        ),
                        SupportTicket(
                            organization_id=org_b_id,
                            created_by_id=user_b_id,
                            title=f"Org B Ticket {suffix}",
                            description="B ticket",
                            status=TicketStatus.RESOLVED,
                            priority=TicketPriority.HIGH,
                        ),
                    ]
                )
                await session.commit()

            async with db_manager.session_factory() as session:
                role_flags = (
                    await session.execute(
                        text(
                            "SELECT rolsuper, rolbypassrls, rolcanlogin "
                            "FROM pg_roles WHERE rolname = 'sql_agent_ro'"
                        )
                    )
                ).one()
                assert role_flags == (False, False, False)

                # Test RLS with unset tenant context -> 0 rows visible
                await session.execute(text("SET LOCAL ROLE sql_agent_ro"))
                await session.execute(
                    text("SELECT set_config('app.current_organization_id', '', true)")
                )
                unset_count = (
                    await session.execute(text("SELECT count(*) FROM support_tickets"))
                ).scalar_one()
                assert unset_count == 0

                # Test RLS scoped to Org A -> ONLY Org A ticket visible
                await session.execute(
                    text("SELECT set_config('app.current_organization_id', :oid, true)"),
                    {"oid": str(org_a_id)},
                )
                titles = (
                    await session.execute(text("SELECT title FROM support_tickets"))
                ).scalars().all()
                assert titles == [f"Org A Ticket {suffix}"]

            # Test denied access to sensitive tables (users, refresh_tokens)
            for forbidden_table in ("users", "refresh_tokens"):
                async with db_manager.session_factory() as session:
                    await session.execute(text("SET LOCAL ROLE sql_agent_ro"))
                    with pytest.raises(DBAPIError):
                        await session.execute(text(f"SELECT count(*) FROM {forbidden_table}"))

            # Test denied write operations
            async with db_manager.session_factory() as session:
                await session.execute(text("SET LOCAL ROLE sql_agent_ro"))
                await session.execute(
                    text("SELECT set_config('app.current_organization_id', :oid, true)"),
                    {"oid": str(org_a_id)},
                )
                with pytest.raises(DBAPIError):
                    await session.execute(
                        text(
                            "INSERT INTO support_tickets "
                            "(id, organization_id, title, description, status, priority) "
                            "VALUES (gen_random_uuid(), :oid, 'bad', 'bad', 'OPEN', 'LOW')"
                        ),
                        {"oid": str(org_a_id)},
                    )
    finally:
        # Clean up test organizations (cascades to all child rows).
        if created_org_ids:
            async with db_manager.session_factory() as session:
                await session.execute(
                    delete(Organization).where(Organization.id.in_(created_org_ids))
                )
                await session.commit()
        await db_manager.dispose()
        await redis_manager.close()
