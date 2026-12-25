"""Storage abstraction package and backend factory."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.storage.base import (
    DEFAULT_STREAM_CHUNK_SIZE,
    InvalidStorageKeyError,
    StorageBackend,
    StorageError,
    StorageNotFoundError,
    StoredObject,
)
from app.storage.local import LocalStorageBackend
from app.storage.s3 import S3StorageBackend


def get_storage_backend(settings: Settings | None = None) -> StorageBackend:
    """Instantiate the configured storage backend from validated Settings."""
    resolved = settings or get_settings()
    if resolved.storage_backend == "local":
        return LocalStorageBackend(resolved.storage_path)
    if resolved.storage_backend == "s3":
        return S3StorageBackend(
            bucket_name=resolved.s3_bucket_name,
            region=resolved.s3_region,
            endpoint_url=resolved.s3_endpoint_url,
        )
    raise ValueError(f"Unsupported storage backend: {resolved.storage_backend}")


__all__ = [
    "DEFAULT_STREAM_CHUNK_SIZE",
    "InvalidStorageKeyError",
    "LocalStorageBackend",
    "S3StorageBackend",
    "StorageBackend",
    "StorageError",
    "StorageNotFoundError",
    "StoredObject",
    "get_storage_backend",
]
