"""Local filesystem storage backend with path-traversal protection and streaming I/O."""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import BinaryIO

import anyio

from app.storage.base import (
    DEFAULT_STREAM_CHUNK_SIZE,
    InvalidStorageKeyError,
    StorageBackend,
    StorageError,
    StorageNotFoundError,
    StoredObject,
)

_NAMESPACE_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_EXTENSION_RE = re.compile(r"^[a-zA-Z0-9]{1,16}$")
_KEY_SEGMENT_RE = re.compile(r"^[a-zA-Z0-9_.-]{1,128}$")
_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")


def _sanitize_namespace(namespace: str | None) -> str | None:
    if namespace is None:
        return None
    cleaned = namespace.strip()
    if not _NAMESPACE_RE.fullmatch(cleaned):
        raise InvalidStorageKeyError(
            "Storage namespace must contain only alphanumeric, '_' or '-' characters."
        )
    return cleaned


def _sanitize_extension(extension: str | None) -> str:
    if extension is None:
        return ""
    stripped = extension.strip().lstrip(".").lower()
    if not stripped:
        return ""
    if not _EXTENSION_RE.fullmatch(stripped):
        raise InvalidStorageKeyError("Invalid file extension for storage key.")
    return f".{stripped}"


def _write_binary_stream_sync(
    stream: BinaryIO,
    target_path: Path,
    chunk_size: int,
) -> tuple[int, str]:
    tmp_path = target_path.with_name(f".{target_path.name}.{uuid.uuid4().hex}.tmp")
    hasher = hashlib.sha256()
    total_bytes = 0
    try:
        with tmp_path.open("wb") as handle:
            while True:
                chunk = stream.read(chunk_size)
                if not chunk:
                    break
                handle.write(chunk)
                hasher.update(chunk)
                total_bytes += len(chunk)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return total_bytes, hasher.hexdigest()


class LocalStorageBackend(StorageBackend):
    """Stores uploaded files inside a sandboxed local directory using UUID keys."""

    def __init__(self, base_path: str | Path) -> None:
        self._root = Path(base_path).expanduser().resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    @property
    def root_path(self) -> Path:
        """Resolved root directory for local file storage."""
        return self._root

    def _resolve_key(self, storage_key: str) -> Path:
        if not storage_key or not isinstance(storage_key, str):
            raise InvalidStorageKeyError("Storage key must be a non-empty string.")
        if "\x00" in storage_key or "\\" in storage_key or storage_key.startswith("/"):
            raise InvalidStorageKeyError("Unsafe characters or leading slash in storage key.")
        if _WINDOWS_DRIVE_RE.match(storage_key):
            raise InvalidStorageKeyError("Drive-qualified paths are not permitted.")

        parts = storage_key.split("/")
        if len(parts) > 4:
            raise InvalidStorageKeyError("Storage key exceeds maximum directory depth.")
        for part in parts:
            if part in {"", ".", ".."} or not _KEY_SEGMENT_RE.fullmatch(part):
                raise InvalidStorageKeyError("Invalid path segment in storage key.")

        candidate = self._root.joinpath(*parts)
        current = self._root
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise InvalidStorageKeyError("Symbolic links are not permitted in storage.")

        resolved = candidate.resolve(strict=False)
        if resolved == self._root or not resolved.is_relative_to(self._root):
            raise InvalidStorageKeyError("Storage key resolves outside configured root directory.")
        return resolved

    async def save(
        self,
        content: BinaryIO | AsyncIterator[bytes],
        *,
        namespace: str | None = None,
        extension: str | None = None,
    ) -> StoredObject:
        safe_namespace = _sanitize_namespace(namespace)
        safe_ext = _sanitize_extension(extension)
        object_name = f"{uuid.uuid4().hex}{safe_ext}"
        storage_key = f"{safe_namespace}/{object_name}" if safe_namespace else object_name
        target_path = self._resolve_key(storage_key)

        await anyio.to_thread.run_sync(
            lambda: target_path.parent.mkdir(parents=True, exist_ok=True)
        )

        if hasattr(content, "read"):
            try:
                size_bytes, checksum = await anyio.to_thread.run_sync(
                    _write_binary_stream_sync,
                    content,
                    target_path,
                    DEFAULT_STREAM_CHUNK_SIZE,
                )
            except StorageError:
                raise
            except Exception as exc:
                raise StorageError("Failed to persist uploaded stream.") from exc
            return StoredObject(
                storage_key=storage_key,
                size_bytes=size_bytes,
                sha256_checksum=checksum,
            )

        tmp_path = target_path.with_name(f".{target_path.name}.{uuid.uuid4().hex}.tmp")
        hasher = hashlib.sha256()
        total_bytes = 0
        handle = await anyio.to_thread.run_sync(lambda: tmp_path.open("wb"))
        try:
            async for chunk in content:
                if not chunk:
                    continue
                await anyio.to_thread.run_sync(handle.write, chunk)
                hasher.update(chunk)
                total_bytes += len(chunk)

            def _finalize() -> None:
                handle.flush()
                os.fsync(handle.fileno())
                handle.close()
                os.replace(tmp_path, target_path)

            await anyio.to_thread.run_sync(_finalize)
        except Exception as exc:
            await anyio.to_thread.run_sync(lambda: handle.close())
            await anyio.to_thread.run_sync(lambda: tmp_path.unlink(missing_ok=True))
            raise StorageError("Failed to persist async upload stream.") from exc

        return StoredObject(
            storage_key=storage_key,
            size_bytes=total_bytes,
            sha256_checksum=hasher.hexdigest(),
        )

    async def open_stream(
        self,
        storage_key: str,
        *,
        chunk_size: int = DEFAULT_STREAM_CHUNK_SIZE,
    ) -> AsyncIterator[bytes]:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer.")

        target_path = self._resolve_key(storage_key)
        is_file = await anyio.to_thread.run_sync(target_path.is_file)
        if not is_file:
            raise StorageNotFoundError(storage_key)

        handle = await anyio.to_thread.run_sync(lambda: target_path.open("rb"))
        try:
            while True:
                chunk = await anyio.to_thread.run_sync(handle.read, chunk_size)
                if not chunk:
                    break
                yield chunk
        finally:
            await anyio.to_thread.run_sync(handle.close)

    @asynccontextmanager
    async def open_reader(self, storage_key: str) -> AsyncIterator[BinaryIO]:
        target_path = self._resolve_key(storage_key)
        is_file = await anyio.to_thread.run_sync(target_path.is_file)
        if not is_file:
            raise StorageNotFoundError(storage_key)

        handle = await anyio.to_thread.run_sync(lambda: target_path.open("rb"))
        try:
            yield handle
        finally:
            await anyio.to_thread.run_sync(handle.close)

    async def delete(self, storage_key: str) -> bool:
        target_path = self._resolve_key(storage_key)

        def _unlink() -> bool:
            if not target_path.is_file():
                return False
            try:
                target_path.unlink()
                return True
            except FileNotFoundError:
                return False

        return await anyio.to_thread.run_sync(_unlink)

    async def exists(self, storage_key: str) -> bool:
        target_path = self._resolve_key(storage_key)
        return await anyio.to_thread.run_sync(target_path.is_file)
