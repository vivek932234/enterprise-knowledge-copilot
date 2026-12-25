"""Focused unit tests for FileValidationService."""

from __future__ import annotations

import hashlib
import io
import zipfile

import pytest

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.services.file_validation_service import FileValidationService


def _build_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture
def validator() -> FileValidationService:
    settings = Settings(_env_file=None, environment="test", max_upload_size_mb=1)
    return FileValidationService(settings)


@pytest.mark.parametrize(
    ("filename", "mime", "payload"),
    [
        ("Policy.PDF", "application/pdf", b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n"),
        (
            "handbook.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            _build_zip_bytes(
                {"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<w:doc/>"}
            ),
        ),
        ("notes.txt", "text/plain; charset=utf-8", b"Enterprise policy notes.\nLine 2.\n"),
        ("metrics.CSV", "text/csv", b"id,department,resolved\n1,IT,42\n"),
        (
            "budget.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            _build_zip_bytes({"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<wb/>"}),
        ),
        (
            "deck.pptx",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            _build_zip_bytes({"[Content_Types].xml": b"<Types/>", "ppt/presentation.xml": b"<p/>"}),
        ),
        ("diagram.png", "image/png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"),
        ("scan.jpg", "image/jpeg", b"\xff\xd8\xff\xe0\x00\x10JFIF"),
        ("photo.JPEG", "image/jpeg", b"\xff\xd8\xff\xe1\x00\x10Exif"),
    ],
)
async def test_valid_supported_extensions_and_signatures(
    validator: FileValidationService,
    filename: str,
    mime: str,
    payload: bytes,
) -> None:
    stream = io.BytesIO(payload)
    result = await validator.validate_upload(
        filename=filename,
        content=stream,
        content_type=mime,
    )
    assert result.extension == filename.rsplit(".", 1)[-1].lower()
    assert result.size_bytes == len(payload)
    assert result.sha256_checksum == hashlib.sha256(payload).hexdigest()
    # Stream is rewound so downstream storage can read from byte 0.
    assert stream.tell() == 0


@pytest.mark.parametrize(
    "bad_filename",
    [
        "",
        "noextension",
        "trailingdot.",
        ".pdf",
        "malware.exe",
        "script.sh",
        "archive.zip",
        "page.html",
        "payload.exe.pdf",
        "shell.php.txt",
        "report\x00.pdf",
        "../secret.pdf",
        "../../etc/passwd",
        "folder/../../evil.txt",
    ],
)
async def test_rejects_unsupported_missing_suspicious_and_traversal_filenames(
    validator: FileValidationService,
    bad_filename: str,
) -> None:
    with pytest.raises(BadRequestError):
        await validator.validate_upload(
            filename=bad_filename,
            content=io.BytesIO(b"%PDF-1.4\n"),
            content_type="application/pdf",
        )


async def test_sanitizes_display_filename_safely(validator: FileValidationService) -> None:
    result = await validator.validate_upload(
        filename='C:\\fakepath\\Q4 <Summary>:"Report"|2026?\x07.pdf',
        content=io.BytesIO(b"%PDF-1.7\nhello"),
        content_type="application/pdf",
    )
    assert result.safe_filename == "Q4 _Summary_Report_2026_.pdf"
    assert result.extension == "pdf"


@pytest.mark.parametrize(
    ("filename", "wrong_mime", "payload"),
    [
        ("doc.pdf", "image/png", b"%PDF-1.4\n"),
        ("image.png", "application/pdf", b"\x89PNG\r\n\x1a\n"),
        ("data.csv", "application/octet-stream", b"a,b\n1,2\n"),
        ("notes.txt", "", b"hello"),
        (
            "sheet.xlsx",
            "application/zip",
            _build_zip_bytes({"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<wb/>"}),
        ),
    ],
)
async def test_rejects_mime_mismatches(
    validator: FileValidationService,
    filename: str,
    wrong_mime: str,
    payload: bytes,
) -> None:
    with pytest.raises(BadRequestError):
        await validator.validate_upload(
            filename=filename,
            content=io.BytesIO(payload),
            content_type=wrong_mime,
        )


@pytest.mark.parametrize(
    ("filename", "mime", "bad_bytes"),
    [
        ("fake.pdf", "application/pdf", b"Not actually a PDF file"),
        ("fake.png", "image/png", b"\xff\xd8\xff\xe0jpeg-bytes"),
        ("fake.jpg", "image/jpeg", b"\x89PNG\r\n\x1a\n"),
        (
            "fake.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            b"not-a-zip",
        ),
    ],
)
async def test_rejects_invalid_magic_bytes(
    validator: FileValidationService,
    filename: str,
    mime: str,
    bad_bytes: bytes,
) -> None:
    with pytest.raises(BadRequestError):
        await validator.validate_upload(
            filename=filename,
            content=io.BytesIO(bad_bytes),
            content_type=mime,
        )


async def test_rejects_empty_and_whitespace_only_files(validator: FileValidationService) -> None:
    with pytest.raises(BadRequestError, match="empty"):
        await validator.validate_upload(
            filename="empty.pdf",
            content=io.BytesIO(b""),
            content_type="application/pdf",
        )

    with pytest.raises(BadRequestError, match="whitespace"):
        await validator.validate_upload(
            filename="blank.txt",
            content=io.BytesIO(b"   \n\t  "),
            content_type="text/plain",
        )


async def test_enforces_max_upload_size_using_chunked_streaming(
    validator: FileValidationService,
) -> None:
    class OversizedChunkStream(io.RawIOBase):
        """Emits 128 KiB chunks up to 5 MiB without pre-allocating 5 MiB in RAM."""

        def __init__(self, total_bytes: int) -> None:
            self._total = total_bytes
            self._pos = 0
            self.bytes_read = 0

        def readable(self) -> bool:
            return True

        def seekable(self) -> bool:
            return True

        def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
            if whence == io.SEEK_SET:
                self._pos = offset
            return self._pos

        def read(self, size: int = -1) -> bytes:
            if self._pos >= self._total:
                return b""
            to_read = self._total - self._pos if size < 0 else min(size, self._total - self._pos)
            prefix = b"%PDF-1.7\n" if self._pos == 0 else b""
            data = prefix + (b"A" * max(0, to_read - len(prefix)))
            data = data[:to_read]
            self._pos += len(data)
            self.bytes_read += len(data)
            return data

    # Limit is 1 MiB; stream represents 5 MiB.
    stream = OversizedChunkStream(5 * 1024 * 1024)
    with pytest.raises(BadRequestError, match="maximum upload limit"):
        await validator.validate_upload(
            filename="huge.pdf",
            content=stream,  # type: ignore[arg-type]
            content_type="application/pdf",
        )

    # Confirm chunked validation aborted shortly after 1 MiB instead of reading all 5 MiB.
    assert stream.bytes_read < 2 * 1024 * 1024


@pytest.mark.parametrize(
    ("filename", "mime", "disguised_bytes"),
    [
        ("nullbyte.txt", "text/plain", b"hello\x00world"),
        ("binary_png.txt", "text/plain", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"),
        ("binary_pdf.csv", "text/csv", b"%PDF-1.7\n1 0 obj\n"),
        ("invalid_utf8.txt", "text/plain", b"bad utf8 \xff\xfe\xfd"),
        ("binary_ctrl.csv", "text/csv", b"col1,col2\nval1,\x07bell\n"),
    ],
)
async def test_rejects_binary_or_non_text_disguised_as_txt_or_csv(
    validator: FileValidationService,
    filename: str,
    mime: str,
    disguised_bytes: bytes,
) -> None:
    with pytest.raises(BadRequestError):
        await validator.validate_upload(
            filename=filename,
            content=io.BytesIO(disguised_bytes),
            content_type=mime,
        )


@pytest.mark.parametrize(
    ("filename", "mime", "entries"),
    [
        # Plain ZIP missing OOXML metadata & folder structure
        (
            "plain.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            {"hello.txt": b"not a word document"},
        ),
        # XLSX structure uploaded with .docx extension
        (
            "mismatch.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            {"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<wb/>"},
        ),
        # DOCX structure uploaded with .xlsx extension
        (
            "mismatch.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            {"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<w:doc/>"},
        ),
        # Missing ppt/presentation.xml for PPTX
        (
            "incomplete.pptx",
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            {"[Content_Types].xml": b"<Types/>"},
        ),
    ],
)
async def test_rejects_invalid_or_mismatched_office_zip_structures(
    validator: FileValidationService,
    filename: str,
    mime: str,
    entries: dict[str, bytes],
) -> None:
    payload = _build_zip_bytes(entries)
    with pytest.raises(BadRequestError):
        await validator.validate_upload(
            filename=filename,
            content=io.BytesIO(payload),
            content_type=mime,
        )
