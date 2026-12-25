"""Data-access layer for enterprise documents, versions, collections, and jobs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import (
    Collection,
    Document,
    DocumentCollection,
    DocumentProcessingJob,
    DocumentVersion,
)
from app.models.enums import AccessLevel, DocumentStatus, JobStatus


class DocumentRepository:
    """Encapsulates tenant-scoped persistence for documents and related entities."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_document(
        self,
        *,
        organization_id: uuid.UUID,
        owner_id: uuid.UUID | None,
        title: str,
        original_filename: str,
        file_type: str,
        file_size: int,
        storage_path: str,
        access_level: AccessLevel = AccessLevel.ORGANIZATION,
        department: str | None = None,
        status: DocumentStatus = DocumentStatus.UPLOADED,
        version: int = 1,
        content_hash: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Document:
        """Persist a new document metadata row and flush to obtain its UUID."""
        document = Document(
            organization_id=organization_id,
            owner_id=owner_id,
            title=title,
            original_filename=original_filename,
            file_type=file_type.lower(),
            file_size=file_size,
            storage_path=storage_path,
            status=status,
            access_level=access_level,
            department=department,
            version=version,
            content_hash=content_hash,
            metadata_json=metadata or {},
        )
        self._session.add(document)
        await self._session.flush()
        return document

    async def get_by_id(
        self,
        *,
        document_id: uuid.UUID,
        organization_id: uuid.UUID,
        include_deleted: bool = False,
    ) -> Document | None:
        """Fetch a single document within an organization, excluding deleted by default."""
        filters = [
            Document.id == document_id,
            Document.organization_id == organization_id,
        ]
        if not include_deleted:
            filters.append(Document.status != DocumentStatus.DELETED)
        result = await self._session.execute(select(Document).where(*filters))
        return result.scalar_one_or_none()

    async def list_documents(
        self,
        *,
        organization_id: uuid.UUID,
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
        file_type: str | None = None,
        owner_id: uuid.UUID | None = None,
        department: str | None = None,
        collection_id: uuid.UUID | None = None,
        status: DocumentStatus | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        include_deleted: bool = False,
    ) -> tuple[list[Document], int]:
        """Return paginated, filtered documents and total count for an organization."""
        filters = [Document.organization_id == organization_id]

        if status is not None:
            filters.append(Document.status == status)
        elif not include_deleted:
            filters.append(Document.status != DocumentStatus.DELETED)

        if search and search.strip():
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    Document.title.ilike(pattern),
                    Document.original_filename.ilike(pattern),
                )
            )
        if file_type and file_type.strip():
            filters.append(Document.file_type == file_type.strip().lower())
        if owner_id is not None:
            filters.append(Document.owner_id == owner_id)
        if department and department.strip():
            filters.append(Document.department == department.strip())
        if created_from is not None:
            filters.append(Document.created_at >= created_from)
        if created_to is not None:
            filters.append(Document.created_at <= created_to)

        count_stmt = select(func.count(Document.id))
        list_stmt = select(Document)

        if collection_id is not None:
            join_condition = (DocumentCollection.document_id == Document.id) & (
                DocumentCollection.organization_id == organization_id
            )
            count_stmt = count_stmt.join(DocumentCollection, join_condition)
            list_stmt = list_stmt.join(DocumentCollection, join_condition)
            filters.append(DocumentCollection.collection_id == collection_id)

        total = int((await self._session.execute(count_stmt.where(*filters))).scalar_one())

        rows = list(
            (
                await self._session.execute(
                    list_stmt.where(*filters)
                    .order_by(Document.created_at.desc(), Document.id.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        return rows, total

    async def create_version(
        self,
        *,
        organization_id: uuid.UUID,
        document_id: uuid.UUID,
        version_number: int,
        storage_path: str,
        file_size: int,
        content_hash: str | None = None,
        uploaded_by_id: uuid.UUID | None = None,
        change_note: str | None = None,
    ) -> DocumentVersion:
        """Persist a historical version snapshot for a document."""
        version = DocumentVersion(
            organization_id=organization_id,
            document_id=document_id,
            version_number=version_number,
            storage_path=storage_path,
            file_size=file_size,
            content_hash=content_hash,
            uploaded_by_id=uploaded_by_id,
            change_note=change_note,
        )
        self._session.add(version)
        await self._session.flush()
        return version

    async def create_processing_job(
        self,
        *,
        organization_id: uuid.UUID,
        document_id: uuid.UUID,
        retry_count: int = 0,
    ) -> DocumentProcessingJob:
        """Queue a document ingestion job without executing parsing."""
        job = DocumentProcessingJob(
            organization_id=organization_id,
            document_id=document_id,
            job_status=JobStatus.QUEUED,
            retry_count=retry_count,
        )
        self._session.add(job)
        await self._session.flush()
        return job

    async def update_status(
        self,
        *,
        document_id: uuid.UUID,
        organization_id: uuid.UUID,
        status: DocumentStatus,
        error_message: str | None = None,
        include_deleted: bool = False,
    ) -> Document | None:
        """Update document status and optional error message within organization scope."""
        document = await self.get_by_id(
            document_id=document_id,
            organization_id=organization_id,
            include_deleted=include_deleted,
        )
        if document is None:
            return None
        document.status = status
        document.error_message = error_message
        await self._session.flush()
        return document

    async def soft_delete(
        self,
        *,
        document_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> Document | None:
        """Mark an organization document as DELETED without removing the row."""
        document = await self.get_by_id(
            document_id=document_id,
            organization_id=organization_id,
            include_deleted=False,
        )
        if document is None:
            return None
        document.status = DocumentStatus.DELETED
        await self._session.flush()
        return document

    async def assign_collection(
        self,
        *,
        organization_id: uuid.UUID,
        document_id: uuid.UUID,
        collection_id: uuid.UUID,
    ) -> DocumentCollection | None:
        """Associate a document with a collection if both belong to the same organization."""
        document = await self.get_by_id(
            document_id=document_id,
            organization_id=organization_id,
            include_deleted=False,
        )
        if document is None:
            return None

        collection = (
            await self._session.execute(
                select(Collection).where(
                    Collection.id == collection_id,
                    Collection.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if collection is None:
            return None

        existing = (
            await self._session.execute(
                select(DocumentCollection).where(
                    DocumentCollection.document_id == document_id,
                    DocumentCollection.collection_id == collection_id,
                    DocumentCollection.organization_id == organization_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        link = DocumentCollection(
            document_id=document_id,
            collection_id=collection_id,
            organization_id=organization_id,
        )
        self._session.add(link)
        await self._session.flush()
        return link

    async def get_collections(
        self,
        *,
        document_id: uuid.UUID,
        organization_id: uuid.UUID,
    ) -> list[Collection]:
        """Return all collections linked to a non-deleted document in the organization."""
        stmt = (
            select(Collection)
            .join(
                DocumentCollection,
                (DocumentCollection.collection_id == Collection.id)
                & (DocumentCollection.organization_id == organization_id),
            )
            .join(
                Document,
                (Document.id == DocumentCollection.document_id)
                & (Document.organization_id == organization_id),
            )
            .where(
                Document.id == document_id,
                Document.organization_id == organization_id,
                Document.status != DocumentStatus.DELETED,
                Collection.organization_id == organization_id,
            )
            .order_by(Collection.name.asc(), Collection.id.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())
