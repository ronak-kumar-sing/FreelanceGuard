"""File text extraction service for milestone submissions."""

import os
import unicodedata
from dataclasses import dataclass
from typing import Literal

import pypdfium2 as pdfium

from app.domain.submission import (
    MAX_FILE_BYTES,
    MAX_PDF_PAGES,
    MAX_TEXT_CHARS,
    TextStatus,
)


@dataclass(frozen=True, slots=True)
class ExtractResult:
    """Outcome of extracting text from a submitted deliverable file."""

    kind: Literal["pdf", "text"]
    text: str | None
    status: TextStatus
    page_count: int | None


class FileRejected(ValueError):
    """Raised when an uploaded deliverable file is rejected due to size, pages, or format."""


def safe_filename(name: str) -> str:
    """Sanitize filename to a safe basename with control characters removed.

    Retains basename only, strips directory traversal paths, control chars,
    caps length to 200 characters, and defaults to 'file' if empty.
    """
    name = name.replace("\\", "/")
    name = os.path.basename(name)
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C")
    name = name.strip()
    name = name[:200].strip()
    return name if name else "file"


def detect_kind(filename: str, data: bytes) -> Literal["pdf", "text"]:
    """Determine whether file data is a PDF or UTF-8 text file.

    PDF is identified by %PDF- magic bytes. .txt and .md are identified
    by file extension. Rejects anything else.
    """
    if data.startswith(b"%PDF-"):
        return "pdf"
    lower = filename.lower()
    if lower.endswith(".pdf"):
        raise FileRejected("Invalid PDF file: missing %PDF- header")
    if lower.endswith((".txt", ".md")):
        return "text"
    raise FileRejected(
        f"Unsupported file type for '{filename}'. Only PDF, .txt, and .md files are supported."
    )


def extract_text(filename: str, data: bytes) -> ExtractResult:
    """Extract text from an allowed deliverable file with size and page caps."""
    if len(data) > MAX_FILE_BYTES:
        raise FileRejected(f"File exceeds maximum allowed size of {MAX_FILE_BYTES} bytes")

    kind = detect_kind(filename, data)

    if kind == "text":
        try:
            raw_text = data.decode("utf-8")
        except UnicodeDecodeError:
            return ExtractResult(
                kind="text",
                text=None,
                status=TextStatus.UNREADABLE,
                page_count=None,
            )
        if not raw_text.strip():
            return ExtractResult(
                kind="text",
                text=None,
                status=TextStatus.NO_TEXT,
                page_count=None,
            )
        if len(raw_text) > MAX_TEXT_CHARS:
            return ExtractResult(
                kind="text",
                text=raw_text[:MAX_TEXT_CHARS],
                status=TextStatus.TRUNCATED,
                page_count=None,
            )
        return ExtractResult(
            kind="text",
            text=raw_text,
            status=TextStatus.OK,
            page_count=None,
        )

    # PDF extraction using pypdfium2
    pdf = None
    try:
        try:
            pdf = pdfium.PdfDocument(data)
        except pdfium.PdfiumError:
            return ExtractResult(
                kind="pdf",
                text=None,
                status=TextStatus.UNREADABLE,
                page_count=None,
            )

        try:
            page_count = len(pdf)
        except pdfium.PdfiumError:
            return ExtractResult(
                kind="pdf",
                text=None,
                status=TextStatus.UNREADABLE,
                page_count=None,
            )

        if page_count > MAX_PDF_PAGES:
            raise FileRejected(
                f"PDF has {page_count} pages, exceeding maximum limit of {MAX_PDF_PAGES}"
            )

        pages_text: list[str] = []
        for i in range(page_count):
            page = None
            try:
                page = pdf[i]
                textpage = None
                try:
                    textpage = page.get_textpage()
                    pages_text.append(textpage.get_text_bounded())
                finally:
                    if textpage is not None:
                        textpage.close()
            except pdfium.PdfiumError:
                return ExtractResult(
                    kind="pdf",
                    text=None,
                    status=TextStatus.UNREADABLE,
                    page_count=page_count,
                )
            finally:
                if page is not None:
                    page.close()

        full_text = "\n\n".join(pages_text)
        if not full_text.strip():
            return ExtractResult(
                kind="pdf",
                text=None,
                status=TextStatus.NO_TEXT,
                page_count=page_count,
            )
        if len(full_text) > MAX_TEXT_CHARS:
            return ExtractResult(
                kind="pdf",
                text=full_text[:MAX_TEXT_CHARS],
                status=TextStatus.TRUNCATED,
                page_count=page_count,
            )
        return ExtractResult(
            kind="pdf",
            text=full_text,
            status=TextStatus.OK,
            page_count=page_count,
        )
    finally:
        if pdf is not None:
            pdf.close()
