"""Framework-independent upload file validation service.

Validates extension, declared MIME type, magic bytes / container structure,
file size limits, and display filename sanitization using chunked streaming I/O.
"""

from __future__ import annotations

import codecs
import csv
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import anyio

from app.core.config import Settings, get_settings
from app.core.exceptions import BadRequestError

DEFAULT_VALIDATION_CHUNK_SIZE = 64 * 1024  # 64 KiB

ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    {"pdf", "docx", "txt", "csv", "xlsx", "pptx", "png", "jpg", "jpeg"}
)

ALLOWED_MIME_TYPES: dict[str, frozenset[str]] = {
    "pdf": frozenset({"application/pdf"}),
    "docx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }
    ),
    "xlsx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }
    ),
    "pptx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        }
    ),
    "txt": frozenset({"text/plain"}),
    "csv": frozenset({"text/csv", "application/csv", "application/vnd.ms-excel"}),
    "png": frozenset({"image/png"}),
    "jpg": frozenset({"image/jpeg", "image/pjpeg"}),
    "jpeg": frozenset({"image/jpeg", "image/pjpeg"}),
}

_OFFICE_REQUIRED_ENTRIES: dict[str, tuple[str, ...]] = {
    "docx": ("[Content_Types].xml", "word/document.xml"),
    "xlsx": ("[Content_Types].xml", "xl/workbook.xml"),
    "pptx": ("[Content_Types].xml", "ppt/presentation.xml"),
}

_DANGEROUS_INNER_SUFFIXES: frozenset[str] = frozenset(
    {
        "exe",
        "bat",
        "cmd",
        "com",
        "scr",
        "pif",
        "msi",
        "ps1",
        "vbs",
        "vbe",
        "js",
        "jse",
        "wsf",
        "wsh",
        "sh",
        "bash",
        "php",
        "py",
        "pl",
        "rb",
        "dll",
        "so",
        "dylib",
        "jar",
        "app",
        "hta",
    }
)

_BINARY_PREFIXES: tuple[bytes, ...] = (
    b"%PDF-",
    b"PK\x03\x04",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"\x7fELF",
    b"MZ",
)

# Disallow ASCII C0 controls except \t (0x09), \n (0x0A), \r (0x0D), plus DEL (0x7F).
_DISALLOWED_TEXT_BYTES = frozenset([*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20), 0x7F])

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_UNSAFE_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*]+')
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    """Validated metadata returned after checking an upload stream."""

    safe_filename: str
    extension: str
    declared_content_type: str | None
    size_bytes: int
    sha256_checksum: str


def sanitize_display_filename(raw_filename: str) -> tuple[str, str]:
    """Validate and sanitize a client filename for metadata/display use only.

    Rejects path traversal sequences and unsupported/suspicious extensions.
    Returns ``(safe_filename, normalized_extension)``.
    """
    if not raw_filename or not isinstance(raw_filename, str):
        raise BadRequestError("Filename is required.")
    if "\x00" in raw_filename:
        raise BadRequestError("Filename contains null bytes.")

    raw_segments = re.split(r"[/\\]+", raw_filename.strip())
    if any(seg == ".." for seg in raw_segments):
        raise BadRequestError("Filename contains invalid path traversal sequences.")

    # Strip any directory prefix if a client sent a full path (e.g., C:\fakepath\doc.pdf).
    basename = raw_segments[-1].strip()
    if not basename or basename in {".", ".."} or basename.endswith("."):
        raise BadRequestError("Filename is invalid or missing an extension.")

    cleaned = _CONTROL_CHARS_RE.sub("", basename)
    cleaned = _UNSAFE_FILENAME_CHARS_RE.sub("_", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip(" .")

    path_obj = Path(cleaned)
    suffixes = [s.lstrip(".").lower() for s in path_obj.suffixes if s.lstrip(".")]
    if not suffixes or not path_obj.stem or path_obj.stem.startswith("."):
        raise BadRequestError("Filename must include a valid name and file extension.")

    ext = suffixes[-1]
    if ext not in ALLOWED_EXTENSIONS:
        raise BadRequestError(
            f"Unsupported file extension '.{ext}'. "
            f"Allowed types: {', '.join(sorted(ALLOWED_EXTENSIONS))}."
        )

    inner_suffixes = suffixes[:-1]
    if any(inner in _DANGEROUS_INNER_SUFFIXES for inner in inner_suffixes):
        raise BadRequestError("Suspicious multi-part file extension is not permitted.")

    # Keep metadata length bounded while preserving the validated extension.
    max_len = 255
    if len(cleaned) > max_len:
        stem_budget = max_len - len(ext) - 1
        cleaned = f"{path_obj.stem[:stem_budget]}.{ext}"

    return cleaned, ext


def normalize_mime_type(content_type: str | None) -> str | None:
    """Strip parameters (such as charset) and lowercase a declared MIME type."""
    if content_type is None:
        return None
    base = content_type.split(";", 1)[0].strip().lower()
    return base or None


def validate_mime_type(extension: str, content_type: str | None) -> str | None:
    """Ensure a declared Content-Type matches the file extension's allowlist."""
    if content_type is None:
        return None
    normalized = normalize_mime_type(content_type)
    if normalized is None:
        raise BadRequestError("Declared Content-Type header is empty or invalid.")
    allowed = ALLOWED_MIME_TYPES[extension]
    if normalized not in allowed:
        raise BadRequestError(
            f"Content-Type '{normalized}' does not match '.{extension}' file extension."
        )
    return normalized


def _validate_office_zip_structure(stream: BinaryIO, extension: str) -> None:
    required_entries = _OFFICE_REQUIRED_ENTRIES[extension]
    try:
        stream.seek(0)
        with zipfile.ZipFile(stream, mode="r") as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile as exc:
        raise BadRequestError(
            f"Invalid or corrupted '.{extension}' Office Open XML container."
        ) from exc

    missing = [entry for entry in required_entries if entry not in names]
    if missing:
        raise BadRequestError(
            f"File does not contain valid '.{extension}' Office Open XML structure."
        )


def _validate_signature_and_stream_sync(
    stream: BinaryIO,
    *,
    extension: str,
    max_bytes: int,
    max_upload_size_mb: int,
    chunk_size: int,
) -> tuple[int, str]:
    stream.seek(0)
    hasher = hashlib.sha256()
    total_bytes = 0
    header = b""
    is_text_type = extension in {"txt", "csv"}
    utf8_decoder = codecs.getincrementaldecoder("utf-8")(errors="strict") if is_text_type else None
    text_sample = bytearray()

    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            break

        total_bytes += len(chunk)
        if total_bytes > max_bytes:
            raise BadRequestError(
                f"File exceeds maximum upload limit of {max_upload_size_mb} MB."
            )

        if len(header) < 16:
            needed = 16 - len(header)
            header += chunk[:needed]

        if is_text_type:
            if any(byte in _DISALLOWED_TEXT_BYTES for byte in chunk):
                raise BadRequestError(
                    f"File '.{extension}' appears to contain binary or control bytes."
                )
            if utf8_decoder is not None:
                try:
                    utf8_decoder.decode(chunk, final=False)
                except UnicodeDecodeError as exc:
                    raise BadRequestError(
                        f"File '.{extension}' is not valid UTF-8 text."
                    ) from exc
            if len(text_sample) < 64 * 1024:
                text_sample.extend(chunk[: 64 * 1024 - len(text_sample)])

        hasher.update(chunk)

    if total_bytes == 0:
        raise BadRequestError("Uploaded file is empty.")

    if utf8_decoder is not None:
        try:
            utf8_decoder.decode(b"", final=True)
        except UnicodeDecodeError as exc:
            raise BadRequestError(f"File '.{extension}' contains truncated UTF-8 bytes.") from exc

    # Verify signature / container by extension
    if extension == "pdf":
        if not header.startswith(b"%PDF-"):
            raise BadRequestError("Invalid PDF signature; expected '%PDF-' header.")
    elif extension == "png":
        if not header.startswith(b"\x89PNG\r\n\x1a\n"):
            raise BadRequestError("Invalid PNG file signature.")
    elif extension in {"jpg", "jpeg"}:
        if not header.startswith(b"\xff\xd8\xff"):
            raise BadRequestError("Invalid JPEG file signature.")
    elif extension in _OFFICE_REQUIRED_ENTRIES:
        if not header.startswith(b"PK\x03\x04"):
            raise BadRequestError(
                f"Invalid '.{extension}' signature; expected ZIP container header."
            )
        _validate_office_zip_structure(stream, extension)
    elif is_text_type:
        if any(header.startswith(prefix) for prefix in _BINARY_PREFIXES):
            raise BadRequestError(
                f"Binary file signature detected inside '.{extension}' upload."
            )
        decoded_sample = text_sample.decode("utf-8")
        if not decoded_sample.strip():
            raise BadRequestError("Uploaded text file contains only whitespace.")
        if extension == "csv":
            try:
                rows = list(csv.reader(io.StringIO(decoded_sample)))
            except csv.Error as exc:
                raise BadRequestError("Uploaded CSV content could not be parsed.") from exc
            if not any(any(cell.strip() for cell in row) for row in rows):
                raise BadRequestError("Uploaded CSV file contains no data rows.")

    stream.seek(0)
    return total_bytes, hasher.hexdigest()


class FileValidationService:
    """Validates uploaded documents before persistence and ingestion."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def max_upload_bytes(self) -> int:
        return self._settings.max_upload_size_mb * 1024 * 1024

    async def validate_upload(
        self,
        *,
        filename: str,
        content: BinaryIO,
        content_type: str | None = None,
    ) -> ValidatedUpload:
        """Validate filename, extension, MIME type, size limit, and file signature."""
        safe_filename, extension = sanitize_display_filename(filename)
        normalized_mime = validate_mime_type(extension, content_type)

        size_bytes, checksum = await anyio.to_thread.run_sync(
            lambda: _validate_signature_and_stream_sync(
                content,
                extension=extension,
                max_bytes=self.max_upload_bytes,
                max_upload_size_mb=self._settings.max_upload_size_mb,
                chunk_size=DEFAULT_VALIDATION_CHUNK_SIZE,
            )
        )

        return ValidatedUpload(
            safe_filename=safe_filename,
            extension=extension,
            declared_content_type=normalized_mime,
            size_bytes=size_bytes,
            sha256_checksum=checksum,
        )
