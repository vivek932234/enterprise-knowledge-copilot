"""Abstract storage backend interface and storage-specific exceptions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import BinaryIO

from app.core.exceptions import AppError, BadRequestError, NotFoundError

DEFAULT_STREAM_CHUNK_SIZE = 64 * 1024  # 64 KiB


class StorageError(AppError):
    """Raised when a storage operation fails unexpectedly."""

    def __init__(self, message: str = "Storage operation failed.") -> None:
        super().__init__(message, code="STORAGE_ERROR")


class StorageNotFoundError(NotFoundError):
    """Raised when a requested storage key does not exist."""

    def __init__(self, storage_key: str) -> None:
        super().__init__(f"Stored object not found for key '{storage_key}'.")
        self.storage_key = storage_key


class InvalidStorageKeyError(BadRequestError):
    """Raised when a storage key, namespace, or extension fails safety validation."""

    def __init__(self, message: str = "Invalid storage key.") -> None:
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class StoredObject:
    """Metadata returned after persisting an object in a storage backend."""

    storage_key: str
    size_bytes: int
    sha256_checksum: str


class StorageBackend(ABC):
    """Abstract object storage contract implemented by local and cloud backends."""

    @abstractmethod
    async def save(
        self,
        content: BinaryIO | AsyncIterator[bytes],
        *,
        namespace: str | None = None,
        extension: str | None = None,
    ) -> StoredObject:
        """Stream and persist an uploaded file under a randomized internal key."""

    @abstractmethod
    def open_stream(
        self,
        storage_key: str,
        *,
        chunk_size: int = DEFAULT_STREAM_CHUNK_SIZE,
    ) -> AsyncIterator[bytes]:
        """Yield file contents incrementally without loading the entire file in memory."""

    @abstractmethod
    def open_reader(self, storage_key: str) -> AbstractAsyncContextManager[BinaryIO]:
        """Open a binary reader context manager for an existing stored object."""

    @abstractmethod
    async def delete(self, storage_key: str) -> bool:
        """Delete a stored object if present; return True if removed, False if missing."""

    @abstractmethod
    async def exists(self, storage_key: str) -> bool:
        """Return True if a stored object exists for the given key, else False."""
