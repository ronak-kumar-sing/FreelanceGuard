"""Law and reference source definitions for FreelanceGuard RAG rulebook ingestion."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from app.domain.country import Country

REPO_ROOT = Path(__file__).resolve().parents[4]


def file_sha256(path: Path) -> str:
    """Compute the SHA-256 hash of a file."""
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


@dataclass(frozen=True, slots=True)
class LawSource:
    """Metadata and paths for a legal reference source."""

    key: str
    title_en: str
    title_ja: str
    jurisdiction: Country
    source_url: str
    pdf_path: Path
    parsed_path: Path
    pdf_sha256: str
    noise_lines: frozenset[str]


@dataclass(frozen=True, slots=True)
class MarkdownSource:
    """Metadata and path for a Markdown reference source."""

    key: str
    title: str
    jurisdiction: Country
    source_url: str
    source_note: str
    path: Path


JP_FREELANCE_ACT = LawSource(
    key="jp-freelance-act",
    title_en=(
        "Act on Ensuring Proper Transactions Involving Specified Entrusted Business Operators "
        "(Act No. 25 of 2023)"
    ),
    title_ja="特定受託事業者に係る取引の適正化等に関する法律（令和五年法律第二十五号）",
    jurisdiction=Country.JP,
    source_url="https://www.japaneselawtranslation.go.jp/en/laws/view/4795",
    pdf_path=REPO_ROOT / "docs/rulebook/sources/jp-freelance-act-en.pdf",
    parsed_path=REPO_ROOT / "docs/rulebook/parsed/jp-freelance-act.md",
    pdf_sha256="75287767dce1c6b279b52607b2c874a76463d24105bcd87a340a854985cfecb4",
    noise_lines=frozenset(
        {
            "特定受託事業者に係る取引の適正化等に関する法律",
            "Act on Ensuring Proper Transactions Involving Specified Entrusted Business Operators",
            "（令和五年五月十二日法律第二十五号）",
            "(Act No. 25 of May 12, 2023)",
        }
    ),
)

IN_GOOD_PRACTICE = MarkdownSource(
    key="in-good-practice",
    title="India freelance good practice (FreelanceGuard summary of the Indian Contract Act, 1872)",
    jurisdiction=Country.IN,
    source_url="https://www.indiacode.nic.in/handle/123456789/2187",
    source_note=(
        "FreelanceGuard's own summary with short quotes from the Indian Contract Act, 1872 "
        "(India Code). Not legal advice."
    ),
    path=REPO_ROOT / "docs/rulebook/india-good-practice.md",
)

SOURCES: dict[str, LawSource | MarkdownSource] = {
    JP_FREELANCE_ACT.key: JP_FREELANCE_ACT,
    IN_GOOD_PRACTICE.key: IN_GOOD_PRACTICE,
}

NOTE_EN = (
    "Unofficial English translation (Japanese Law Translation, translated 2024-08-13). "
    "Only the Japanese text is legally binding. Public Data License 1.0."
)
NOTE_JA = (
    "Japanese original text (legally binding). Source: Japanese Law Translation. "
    "Public Data License 1.0."
)
