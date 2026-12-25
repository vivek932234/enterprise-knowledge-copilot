"""S3-compatible object storage stub (explicitly raises NotImplementedError)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import BinaryIO

from app.storage.base import DEFAULT_STREAM_CHUNK_SIZE, StorageBackend, StoredObject

_S3_NOT_IMPLEMENTED_MESSAGE = (
    "S3StorageBackend is a placeholder and is not implemented yet. "
    "Use STORAGE_BACKEND=local for local storage or implement the S3 client integration."
)


class S3StorageBackend(StorageBackend):
    """Documented stub for AWS S3 / S3-compatible object storage.

    Does not silently fall back to local disk storage; every storage operation
    explicitly raises ``NotImplementedError`` until S3 support is implemented.
    """

    def __init__(
        self,
        *,
        bucket_name: str | None = None,
        region: str | None = None,
        endpoint_url: str | None = None,
    ) -> None:
        self.bucket_name = bucket_name
        self.region = region
        self.endpoint_url = endpoint_url

    async def save(
        self,
        content: BinaryIO | AsyncIterator[bytes],
        *,
        namespace: str | None = None,
        extension: str | None = None,
    ) -> StoredObject:
        raise NotImplementedError(_S3_NOT_IMPLEMENTED_MESSAGE)

    async def open_stream(
        self,
        storage_key: str,
        *,
        chunk_size: int = DEFAULT_STREAM_CHUNK_SIZE,
    ) -> AsyncIterator[bytes]:
        raise NotImplementedError(_S3_NOT_IMPLEMENTED_MESSAGE)
        yield b""  # pragma: no cover

    @asynccontextmanager
    async def open_reader(self, storage_key: str) -> AsyncIterator[BinaryIO]:
        raise NotImplementedError(_S3_NOT_IMPLEMENTED_MESSAGE)
        yield  # pragma: no cover

    async def delete(self, storage_key: str) -> bool:
        raise NotImplementedError(_S3_NOT_IMPLEMENTED_MESSAGE)

    async def exists(self, storage_key: str) -> bool:
        raise NotImplementedError(_S3_NOT_IMPLEMENTED_MESSAGE)
