"""Focused unit tests for the Phase 3 storage abstraction."""

from __future__ import annotations

import hashlib
import io
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.core.config import Settings
from app.storage import (
    InvalidStorageKeyError,
    LocalStorageBackend,
    S3StorageBackend,
    StorageBackend,
    StorageNotFoundError,
    get_storage_backend,
)


async def _async_chunks(chunks: list[bytes]) -> AsyncIterator[bytes]:
    for chunk in chunks:
        yield chunk


async def test_save_stream_read_and_open_reader(tmp_path: Path) -> None:
    storage_dir = tmp_path / "nested" / "storage"
    backend = LocalStorageBackend(storage_dir)
    assert storage_dir.is_dir()

    payload = (b"Enterprise Knowledge Copilot " * 4000) + b"END"
    expected_sha256 = hashlib.sha256(payload).hexdigest()

    stored = await backend.save(io.BytesIO(payload), namespace="org-1", extension=".PDF")
    assert stored.size_bytes == len(payload)
    assert stored.sha256_checksum == expected_sha256
    assert stored.storage_key.startswith("org-1/")
    assert stored.storage_key.endswith(".pdf")
    assert await backend.exists(stored.storage_key) is True

    # Read incrementally in multiple chunks via open_stream
    received_chunks: list[bytes] = []
    async for chunk in backend.open_stream(stored.storage_key, chunk_size=16 * 1024):
        received_chunks.append(chunk)
    assert len(received_chunks) > 1
    assert b"".join(received_chunks) == payload

    # Read via binary reader context manager
    async with backend.open_reader(stored.storage_key) as reader:
        assert reader.read() == payload


async def test_save_accepts_async_byte_iterator(tmp_path: Path) -> None:
    backend = LocalStorageBackend(tmp_path)
    chunks = [b"chunk-1-", b"chunk-2-", b"chunk-3"]
    stored = await backend.save(_async_chunks(chunks), extension="txt")

    assert stored.size_bytes == sum(len(c) for c in chunks)
    collected = [c async for c in backend.open_stream(stored.storage_key)]
    assert b"".join(collected) == b"".join(chunks)


async def test_randomized_storage_keys_never_collide_or_use_filename(tmp_path: Path) -> None:
    backend = LocalStorageBackend(tmp_path)
    first = await backend.save(io.BytesIO(b"same content"), namespace="tenant-a", extension="pdf")
    second = await backend.save(io.BytesIO(b"same content"), namespace="tenant-a", extension="pdf")

    assert first.storage_key != second.storage_key
    stem_first = Path(first.storage_key).stem
    stem_second = Path(second.storage_key).stem
    assert uuid.UUID(stem_first).hex == stem_first
    assert uuid.UUID(stem_second).hex == stem_second


async def test_delete_and_exists_behavior(tmp_path: Path) -> None:
    backend = LocalStorageBackend(tmp_path)
    stored = await backend.save(io.BytesIO(b"to be deleted"), extension="txt")

    assert await backend.exists(stored.storage_key) is True
    assert await backend.delete(stored.storage_key) is True
    assert await backend.exists(stored.storage_key) is False
    # Deleting an already-missing file handles absence safely without raising
    assert await backend.delete(stored.storage_key) is False


@pytest.mark.parametrize(
    "unsafe_key",
    [
        "",
        "../secret.txt",
        "../../etc/passwd",
        "org/../../escape.txt",
        "/etc/passwd",
        "org\\..\\escape.txt",
        "C:\\Windows\\win.ini",
        "C:relative.txt",
        "valid\x00.txt",
        "a/b/c/d/too_deep.txt",
        ".",
        "..",
    ],
)
async def test_path_traversal_and_unsafe_keys_rejected(tmp_path: Path, unsafe_key: str) -> None:
    outside_file = tmp_path / "outside_secret.txt"
    outside_file.write_text("do-not-read", encoding="utf-8")

    backend = LocalStorageBackend(tmp_path / "sandbox")

    with pytest.raises(InvalidStorageKeyError):
        await backend.exists(unsafe_key)
    with pytest.raises(InvalidStorageKeyError):
        await backend.delete(unsafe_key)
    with pytest.raises(InvalidStorageKeyError):
        async for _ in backend.open_stream(unsafe_key):
            pass
    with pytest.raises(InvalidStorageKeyError):
        async with backend.open_reader(unsafe_key):
            pass


async def test_unsafe_namespace_and_extension_rejected(tmp_path: Path) -> None:
    backend = LocalStorageBackend(tmp_path)
    with pytest.raises(InvalidStorageKeyError):
        await backend.save(io.BytesIO(b"data"), namespace="../escape", extension="pdf")
    with pytest.raises(InvalidStorageKeyError):
        await backend.save(io.BytesIO(b"data"), namespace="org1", extension="pdf/../../exe")


async def test_missing_file_handling(tmp_path: Path) -> None:
    backend = LocalStorageBackend(tmp_path)
    missing_key = f"{uuid.uuid4().hex}.pdf"

    assert await backend.exists(missing_key) is False
    assert await backend.delete(missing_key) is False

    with pytest.raises(StorageNotFoundError):
        async for _ in backend.open_stream(missing_key):
            pass

    with pytest.raises(StorageNotFoundError):
        async with backend.open_reader(missing_key):
            pass


async def test_s3_storage_stub_raises_not_implemented_without_local_fallback(
    tmp_path: Path,
) -> None:
    s3_settings = Settings(
        _env_file=None,
        environment="test",
        storage_backend="s3",
        s3_bucket_name="enterprise-docs-bucket",
        s3_region="us-east-1",
        storage_path=str(tmp_path),
    )
    backend = get_storage_backend(s3_settings)
    assert isinstance(backend, S3StorageBackend)
    assert isinstance(backend, StorageBackend)

    with pytest.raises(NotImplementedError):
        await backend.save(io.BytesIO(b"data"), extension="pdf")
    with pytest.raises(NotImplementedError):
        await backend.exists("some-key.pdf")
    with pytest.raises(NotImplementedError):
        await backend.delete("some-key.pdf")
    with pytest.raises(NotImplementedError):
        async for _ in backend.open_stream("some-key.pdf"):
            pass
    with pytest.raises(NotImplementedError):
        async with backend.open_reader("some-key.pdf"):
            pass

    # Confirm no files were written to local storage_path as a fallback
    assert list(tmp_path.iterdir()) == []


def test_storage_factory_selects_local_backend(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        storage_backend="local",
        storage_path=str(tmp_path),
    )
    backend = get_storage_backend(settings)
    assert isinstance(backend, LocalStorageBackend)
    assert backend.root_path == tmp_path.resolve()
