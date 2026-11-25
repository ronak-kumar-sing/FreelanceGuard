"""Unit tests for file text extraction and filename sanitization."""

from pathlib import Path

import pytest

from app.domain.submission import MAX_TEXT_CHARS, TextStatus
from app.services.file_text import (
    FileRejected,
    detect_kind,
    extract_text,
    safe_filename,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures" / "submissions"


def make_empty_page_pdf() -> bytes:
    """Create a minimal valid PDF with a single empty page."""
    return b"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [3 0 R] /Count 1 >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>
endobj
xref
0 4
0000000000 65535 f 
0000000009 00000 n 
0000000058 00000 n 
0000000115 00000 n 
trailer
<< /Size 4 /Root 1 0 R >>
startxref
186
%%EOF
"""


def make_multipage_pdf(count: int) -> bytes:
    """Create a minimal valid PDF with specified number of pages."""
    kids = " ".join(["3 0 R"] * count)
    return f"""%PDF-1.4
1 0 obj
<< /Type /Catalog /Pages 2 0 R >>
endobj
2 0 obj
<< /Type /Pages /Kids [{kids}] /Count {count} >>
endobj
3 0 obj
<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>
endobj
trailer
<< /Size 4 /Root 1 0 R >>
%%EOF
""".encode("ascii")


def test_pdf_text_read() -> None:
    """Test reading valid text from a PDF file."""
    fake_pdf = FIXTURES_DIR / "fake_text.pdf"
    data = fake_pdf.read_bytes()
    res = extract_text("fake_text.pdf", data)
    assert res.kind == "pdf"
    assert res.status == TextStatus.OK
    assert res.text is not None
    assert "Fake logo delivered" in res.text
    assert res.page_count == 1


def test_pdf_no_text_for_empty_page() -> None:
    """Test that a PDF with an empty page returns no_text status and None text."""
    data = make_empty_page_pdf()
    res = extract_text("empty.pdf", data)
    assert res.kind == "pdf"
    assert res.status == TextStatus.NO_TEXT
    assert res.text is None
    assert res.page_count == 1


def test_pdf_unreadable_for_garbage() -> None:
    """Test that %PDF- followed by corrupted garbage bytes returns unreadable status."""
    data = b"%PDF-corrupted_binary_garbage\x00\xff\xfe\x01\x02"
    res = extract_text("broken.pdf", data)
    assert res.kind == "pdf"
    assert res.status == TextStatus.UNREADABLE
    assert res.text is None


def test_txt_not_utf8_unreadable() -> None:
    """Test that a .txt file that is not valid UTF-8 returns unreadable status."""
    data = b"\xff\xfe\x80\x81 invalid non-utf8 binary"
    res = extract_text("notes.txt", data)
    assert res.kind == "text"
    assert res.status == TextStatus.UNREADABLE
    assert res.text is None
    assert res.page_count is None


def test_long_text_truncated() -> None:
    """Test that text longer than MAX_TEXT_CHARS is truncated to the limit."""
    long_content = "x" * (MAX_TEXT_CHARS + 500)
    data = long_content.encode("utf-8")
    res = extract_text("long.md", data)
    assert res.kind == "text"
    assert res.status == TextStatus.TRUNCATED
    assert res.text is not None
    assert len(res.text) == MAX_TEXT_CHARS
    assert res.text == "x" * MAX_TEXT_CHARS


def test_exe_or_png_rejected() -> None:
    """Test that executable or image files are rejected."""
    with pytest.raises(FileRejected, match="Unsupported file type"):
        extract_text("malware.exe", b"MZ\x90\x00\x03\x00\x00\x00")

    with pytest.raises(FileRejected, match="Unsupported file type"):
        extract_text("picture.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")


def test_pdf_named_without_magic_bytes_rejected() -> None:
    """Test that a file named .pdf without %PDF- magic bytes is rejected."""
    with pytest.raises(FileRejected, match="missing %PDF- header"):
        extract_text("invoice.pdf", b"Not a real PDF file contents")


def test_safe_filename() -> None:
    """Test filename sanitization against path traversal and control characters."""
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("..\\..\\windows\\system32\\cmd.exe") == "cmd.exe"
    assert safe_filename("normal_file.txt") == "normal_file.txt"
    assert safe_filename("control\x00\x1fchars\x7f.pdf") == "controlchars.pdf"
    assert safe_filename("") == "file"
    assert safe_filename("   ") == "file"
    assert safe_filename("../") == "file"
    assert len(safe_filename("a" * 300)) == 200


def test_pdf_more_than_max_pages_rejected() -> None:
    """Test that a PDF exceeding MAX_PDF_PAGES is rejected."""
    data = make_multipage_pdf(101)
    with pytest.raises(FileRejected, match="exceeding maximum limit"):
        extract_text("toolong.pdf", data)


def test_detect_kind_checks() -> None:
    """Test detect_kind behavior on different file types."""
    assert detect_kind("test.md", b"# Markdown doc") == "text"
    assert detect_kind("test.txt", b"plain text") == "text"
    assert detect_kind("any.name", b"%PDF-1.4\n...") == "pdf"
    with pytest.raises(FileRejected):
        detect_kind("test.docx", b"PK...")
