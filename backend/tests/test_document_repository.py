"""Focused unit and PostgreSQL integration tests for DocumentRepository."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.core.database import DatabaseManager, set_tenant_context
from app.core.security import hash_password
from app.models.document import (
    Collection,
    Document,
    DocumentCollection,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.models.enums import AccessLevel, DocumentStatus, JobStatus, UserRole
from app.models.organization import Organization
from app.models.user import User
from app.repositories.document_repository import DocumentRepository

# ---------------------------------------------------------------------------
# Fast unit tests (no database required)
# ---------------------------------------------------------------------------


async def test_unit_create_document_version_and_queued_job_flush_without_commit() -> None:
    session = MagicMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()

    repo = DocumentRepository(session)
    org_id = uuid.uuid4()
    owner_id = uuid.uuid4()

    doc = await repo.create_document(
        organization_id=org_id,
        owner_id=owner_id,
        title="Security Policy",
        original_filename="security_policy.pdf",
        file_type="PDF",
        file_size=4096,
        storage_path=f"{org_id}/{uuid.uuid4().hex}.pdf",
        content_hash="a" * 64,
    )
    assert doc.file_type == "pdf"
    assert doc.status == DocumentStatus.UPLOADED

    version = await repo.create_version(
        organization_id=org_id,
        document_id=uuid.uuid4(),
        version_number=1,
        storage_path=doc.storage_path,
        file_size=4096,
        content_hash="a" * 64,
        uploaded_by_id=owner_id,
    )
    assert isinstance(version, DocumentVersion)
    assert version.version_number == 1

    job = await repo.create_processing_job(organization_id=org_id, document_id=uuid.uuid4())
    assert isinstance(job, DocumentProcessingJob)
    assert job.job_status == JobStatus.QUEUED

    assert session.flush.await_count == 3
    session.commit.assert_not_awaited()


async def test_unit_soft_delete_and_update_status_missing_record() -> None:
    session = MagicMock()
    session.flush = AsyncMock()
    empty_result = MagicMock()
    empty_result.scalar_one_or_none.return_value = None
    session.execute = AsyncMock(return_value=empty_result)

    repo = DocumentRepository(session)
    assert await repo.soft_delete(document_id=uuid.uuid4(), organization_id=uuid.uuid4()) is None
    assert (
        await repo.update_status(
            document_id=uuid.uuid4(),
            organization_id=uuid.uuid4(),
            status=DocumentStatus.FAILED,
            error_message="boom",
        )
        is None
    )


async def test_unit_assign_collection_rejects_cross_org_or_missing_and_avoids_duplicates() -> None:
    org_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    col_id = uuid.uuid4()

    doc = Document(
        id=doc_id,
        organization_id=org_id,
        title="Doc",
        original_filename="doc.pdf",
        file_type="pdf",
        file_size=100,
        storage_path="k.pdf",
        status=DocumentStatus.UPLOADED,
        access_level=AccessLevel.ORGANIZATION,
        version=1,
        chunk_count=0,
    )
    existing_link = DocumentCollection(
        document_id=doc_id,
        collection_id=col_id,
        organization_id=org_id,
    )

    doc_result = MagicMock()
    doc_result.scalar_one_or_none.return_value = doc
    missing_col_result = MagicMock()
    missing_col_result.scalar_one_or_none.return_value = None

    session = MagicMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.execute = AsyncMock(side_effect=[doc_result, missing_col_result])

    repo = DocumentRepository(session)
    assert (
        await repo.assign_collection(
            organization_id=org_id,
            document_id=doc_id,
            collection_id=col_id,
        )
        is None
    )
    session.add.assert_not_called()

    # When link already exists, return it without inserting a duplicate.
    col_result = MagicMock()
    col_result.scalar_one_or_none.return_value = Collection(
        id=col_id, organization_id=org_id, name="HR"
    )
    dup_result = MagicMock()
    dup_result.scalar_one_or_none.return_value = existing_link
    session.execute = AsyncMock(side_effect=[doc_result, col_result, dup_result])

    result = await repo.assign_collection(
        organization_id=org_id,
        document_id=doc_id,
        collection_id=col_id,
    )
    assert result is existing_link
    session.add.assert_not_called()


# ---------------------------------------------------------------------------
# Live PostgreSQL integration tests (RUN_DB_TESTS=1)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 to run live PostgreSQL document repository tests.",
)
async def test_postgres_document_repository_lifecycle_and_isolation() -> None:
    settings = get_settings()
    db_manager = DatabaseManager(settings)
    suffix = uuid.uuid4().hex[:8]
    created_org_ids: list[uuid.UUID] = []

    try:
        async with db_manager.session_factory() as session:
            org_a = Organization(name=f"DocOrg A {suffix}", slug=f"docorg-a-{suffix}")
            org_b = Organization(name=f"DocOrg B {suffix}", slug=f"docorg-b-{suffix}")
            session.add_all([org_a, org_b])
            await session.flush()
            created_org_ids.extend([org_a.id, org_b.id])

            user_a1 = User(
                organization_id=org_a.id,
                full_name="Owner One",
                email=f"owner1-{suffix}@example.com",
                password_hash=hash_password("Str0ng!Pass1"),
                role=UserRole.ADMIN,
                department="Engineering",
            )
            user_a2 = User(
                organization_id=org_a.id,
                full_name="Owner Two",
                email=f"owner2-{suffix}@example.com",
                password_hash=hash_password("Str0ng!Pass2"),
                role=UserRole.EMPLOYEE,
                department="Finance",
            )
            user_b = User(
                organization_id=org_b.id,
                full_name="Org B User",
                email=f"orgb-{suffix}@example.com",
                password_hash=hash_password("Str0ng!Pass3"),
                role=UserRole.ADMIN,
            )
            session.add_all([user_a1, user_a2, user_b])
            await session.flush()

            col_eng = Collection(organization_id=org_a.id, name="Engineering Specs")
            col_hr = Collection(organization_id=org_a.id, name="Company Policies")
            col_b = Collection(organization_id=org_b.id, name="Org B Folder")
            session.add_all([col_eng, col_hr, col_b])
            await session.commit()

        async with db_manager.session_factory() as session:
            await set_tenant_context(session, org_a.id)
            repo = DocumentRepository(session)

            # 1. Create documents, versions, and queued processing jobs
            doc1 = await repo.create_document(
                organization_id=org_a.id,
                owner_id=user_a1.id,
                title="Architecture Blueprint",
                original_filename="arch_v1.pdf",
                file_type="pdf",
                file_size=2048,
                storage_path=f"{org_a.id}/{uuid.uuid4().hex}.pdf",
                department="Engineering",
                status=DocumentStatus.QUEUED,
                content_hash="1" * 64,
            )
            assert doc1.id is not None

            ver1 = await repo.create_version(
                organization_id=org_a.id,
                document_id=doc1.id,
                version_number=1,
                storage_path=doc1.storage_path,
                file_size=2048,
                content_hash="1" * 64,
                uploaded_by_id=user_a1.id,
                change_note="Initial upload",
            )
            assert ver1.id is not None

            job1 = await repo.create_processing_job(
                organization_id=org_a.id,
                document_id=doc1.id,
            )
            assert job1.job_status == JobStatus.QUEUED
            assert doc1.status != DocumentStatus.COMPLETED

            doc2 = await repo.create_document(
                organization_id=org_a.id,
                owner_id=user_a2.id,
                title="Q4 Budget Forecast",
                original_filename="q4_finance_sheet.xlsx",
                file_type="xlsx",
                file_size=8192,
                storage_path=f"{org_a.id}/{uuid.uuid4().hex}.xlsx",
                department="Finance",
                status=DocumentStatus.UPLOADED,
            )
            doc3 = await repo.create_document(
                organization_id=org_a.id,
                owner_id=user_a1.id,
                title="Onboarding Guide",
                original_filename="onboarding_notes.txt",
                file_type="txt",
                file_size=512,
                storage_path=f"{org_a.id}/{uuid.uuid4().hex}.txt",
                department="Engineering",
                status=DocumentStatus.FAILED,
                metadata={"source": "manual"},
            )

            # Adjust timestamps so created_at range filtering & ordering are distinct
            base_time = datetime.now(UTC)
            doc1.created_at = base_time - timedelta(days=5)
            doc2.created_at = base_time - timedelta(days=2)
            doc3.created_at = base_time

            # 2. Collection assignment (idempotent + cross-org rejected)
            link1 = await repo.assign_collection(
                organization_id=org_a.id,
                document_id=doc1.id,
                collection_id=col_eng.id,
            )
            link1_dup = await repo.assign_collection(
                organization_id=org_a.id,
                document_id=doc1.id,
                collection_id=col_eng.id,
            )
            link2 = await repo.assign_collection(
                organization_id=org_a.id,
                document_id=doc1.id,
                collection_id=col_hr.id,
            )
            assert link1 is not None and link1_dup is link1 and link2 is not None

            # Cross-org collection must be rejected cleanly
            assert (
                await repo.assign_collection(
                    organization_id=org_a.id,
                    document_id=doc1.id,
                    collection_id=col_b.id,
                )
                is None
            )

            cols = await repo.get_collections(document_id=doc1.id, organization_id=org_a.id)
            assert [c.name for c in cols] == ["Company Policies", "Engineering Specs"]

            # 3. Status update
            updated = await repo.update_status(
                document_id=doc3.id,
                organization_id=org_a.id,
                status=DocumentStatus.FAILED,
                error_message="OCR timed out",
            )
            assert updated is not None and updated.error_message == "OCR timed out"

            await session.commit()

        # 4. Pagination, search, and filters
        async with db_manager.session_factory() as session:
            await set_tenant_context(session, org_a.id)
            repo = DocumentRepository(session)

            page1, total = await repo.list_documents(
                organization_id=org_a.id, page=1, page_size=2
            )
            page2, total2 = await repo.list_documents(
                organization_id=org_a.id, page=2, page_size=2
            )
            assert total == 3 and total2 == 3
            assert [d.id for d in page1] == [doc3.id, doc2.id]
            assert [d.id for d in page2] == [doc1.id]

            # Search title vs original_filename
            by_title, _ = await repo.list_documents(organization_id=org_a.id, search="Budget")
            assert [d.id for d in by_title] == [doc2.id]
            by_filename, _ = await repo.list_documents(organization_id=org_a.id, search="arch_v1")
            assert [d.id for d in by_filename] == [doc1.id]

            # Filters: file_type, owner_id, department, collection_id, status, date range
            by_type, _ = await repo.list_documents(organization_id=org_a.id, file_type="XLSX")
            assert [d.id for d in by_type] == [doc2.id]

            by_owner, _ = await repo.list_documents(
                organization_id=org_a.id, owner_id=user_a2.id
            )
            assert [d.id for d in by_owner] == [doc2.id]

            by_dept, _ = await repo.list_documents(
                organization_id=org_a.id, department="Engineering"
            )
            assert {d.id for d in by_dept} == {doc1.id, doc3.id}

            by_col, _ = await repo.list_documents(
                organization_id=org_a.id, collection_id=col_eng.id
            )
            assert [d.id for d in by_col] == [doc1.id]

            by_status, _ = await repo.list_documents(
                organization_id=org_a.id, status=DocumentStatus.FAILED
            )
            assert [d.id for d in by_status] == [doc3.id]

            by_date, _ = await repo.list_documents(
                organization_id=org_a.id,
                created_from=base_time - timedelta(days=3),
                created_to=base_time - timedelta(days=1),
            )
            assert [d.id for d in by_date] == [doc2.id]

            # 5. Soft deletion hides from default get/list while keeping row in DB
            deleted_doc = await repo.soft_delete(document_id=doc2.id, organization_id=org_a.id)
            assert deleted_doc is not None and deleted_doc.status == DocumentStatus.DELETED
            assert await repo.get_by_id(document_id=doc2.id, organization_id=org_a.id) is None
            retained = await repo.get_by_id(
                document_id=doc2.id, organization_id=org_a.id, include_deleted=True
            )
            assert retained is not None and retained.status == DocumentStatus.DELETED

            remaining, remaining_total = await repo.list_documents(organization_id=org_a.id)
            assert remaining_total == 2
            assert {d.id for d in remaining} == {doc1.id, doc3.id}
            await session.commit()

        # 6. Cross-tenant isolation verified from Org B
        async with db_manager.session_factory() as session:
            await set_tenant_context(session, org_b.id)
            repo = DocumentRepository(session)

            assert await repo.get_by_id(document_id=doc1.id, organization_id=org_b.id) is None
            org_b_docs, org_b_total = await repo.list_documents(organization_id=org_b.id)
            assert org_b_total == 0 and org_b_docs == []
            assert (
                await repo.update_status(
                    document_id=doc1.id,
                    organization_id=org_b.id,
                    status=DocumentStatus.COMPLETED,
                )
                is None
            )
            assert await repo.soft_delete(document_id=doc1.id, organization_id=org_b.id) is None
            assert (
                await repo.assign_collection(
                    organization_id=org_b.id,
                    document_id=doc1.id,
                    collection_id=col_b.id,
                )
                is None
            )
            assert await repo.get_collections(document_id=doc1.id, organization_id=org_b.id) == []

            # Confirm Org A's doc1 is untouched and has 1 version + 1 queued job
            jobs = (
                await session.execute(
                    select(DocumentProcessingJob).where(
                        DocumentProcessingJob.document_id == doc1.id
                    )
                )
            ).scalars().all()
            assert len(jobs) == 1 and jobs[0].job_status == JobStatus.QUEUED
    finally:
        if created_org_ids:
            async with db_manager.session_factory() as session:
                await session.execute(
                    delete(Organization).where(Organization.id.in_(created_org_ids))
                )
                await session.commit()
        await db_manager.dispose()
