"""Law source definitions for DealGuard RAG rulebook ingestion."""

from dataclasses import dataclass
from pathlib import Path

from app.domain.country import Country

REPO_ROOT = Path(__file__).resolve().parents[4]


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

SOURCES: dict[str, LawSource] = {JP_FREELANCE_ACT.key: JP_FREELANCE_ACT}

NOTE_EN = (
    "Unofficial English translation (Japanese Law Translation, translated 2024-08-13). "
    "Only the Japanese text is legally binding. Public Data License 1.0."
)
NOTE_JA = (
    "Japanese original text (legally binding). Source: Japanese Law Translation. "
    "Public Data License 1.0."
)
