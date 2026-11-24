"""PDF parser CLI converting raw law PDFs to markdown using Docling.

Run with:
    uv run --group ingest python -m app.ai.rag.parse_pdf jp-freelance-act
"""

import hashlib
import logging
import sys
from pathlib import Path

from app.ai.rag.sources import SOURCES, LawSource

logger = logging.getLogger(__name__)


def file_sha256(path: Path) -> str:
    """Compute the SHA-256 hash of a file."""
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def parse_pdf(source: LawSource) -> Path:
    """Parse a law source PDF into Markdown using Docling without OCR."""
    actual_hash = file_sha256(source.pdf_path)
    if actual_hash != source.pdf_sha256:
        raise ValueError(
            f"PDF SHA-256 mismatch for {source.key}: "
            f"expected {source.pdf_sha256}, got {actual_hash}"
        )

    # Local imports so docling is never imported at module level
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions(do_ocr=False, do_table_structure=False)
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)}
    )
    logger.info("Converting %s to markdown with Docling...", source.pdf_path)
    result = converter.convert(source.pdf_path)
    markdown = result.document.export_to_markdown()

    source.parsed_path.parent.mkdir(parents=True, exist_ok=True)
    source.parsed_path.write_text(markdown, encoding="utf-8")
    logger.info("Saved parsed markdown to %s", source.parsed_path)
    return source.parsed_path


def main(argv: list[str] | None = None) -> int:
    """Entry point for parse_pdf CLI."""
    if argv is None:
        argv = sys.argv[1:]

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    if not argv:
        logger.error("Usage: python -m app.ai.rag.parse_pdf <source_key>")
        return 2

    key = argv[0]
    if key not in SOURCES:
        logger.error("Unknown source key: %s (available: %s)", key, list(SOURCES.keys()))
        return 2

    source = SOURCES[key]
    try:
        parse_pdf(source)
    except Exception as exc:
        logger.error("Failed to parse PDF for %s: %s", key, exc)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
