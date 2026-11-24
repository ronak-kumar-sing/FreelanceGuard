"""Unit tests for bilingual law markdown parser, kanji numbers, and section chunking."""

from pathlib import Path

import pytest

from app.ai.rag.law_sections import (
    LawParseError,
    LawSection,
    chunk_sections,
    fix_ja_spaces,
    kanji_number,
    parse_law_markdown,
)


def _load_fake_fixture() -> str:
    fixture_path = Path(__file__).parents[1] / "fixtures" / "rulebook" / "fake_bilingual_law.md"
    return fixture_path.read_text(encoding="utf-8")


def test_kanji_number() -> None:
    """kanji_number correctly converts 1..99 and rejects invalid input."""
    assert kanji_number("一") == 1
    assert kanji_number("十") == 10
    assert kanji_number("十六") == 16
    assert kanji_number("二十三") == 23
    assert kanji_number("二十六") == 26

    for bad in ["", "百", "0", "1", "abc", "十十", "一二", "一十"]:
        with pytest.raises(ValueError):
            kanji_number(bad)


def test_fix_ja_spaces() -> None:
    """fix_ja_spaces removes wrap spaces between JA chars but preserves English spaces."""
    # Removes wrap space between Japanese characters
    assert fix_ja_spaces("個人が事業者とし て受託した") == "個人が事業者として受託した"
    # Preserves spaces between English words
    assert (
        fix_ja_spaces("Article 1 In view of the increasing")
        == "Article 1 In view of the increasing"
    )
    # Mixed sentence
    assert fix_ja_spaces("See Article 1 とし て now") == "See Article 1 として now"


def test_parse_fake_fixture_structure() -> None:
    """Fake fixture parses to 4 articles + supplementary section with correct headings."""
    markdown = _load_fake_fixture()
    sections = parse_law_markdown(markdown, noise_lines=frozenset({"Fake Act Header Line"}))

    assert len(sections) == 5
    assert [s.number for s in sections] == [1, 2, 3, 4, None]

    assert sections[0].heading_en == "Article 1 (Purpose)"
    assert sections[0].heading_ja == "第1条（目的）"

    # Article 2 has no caption
    assert sections[1].heading_en == "Article 2"
    assert sections[1].heading_ja == "第2条"

    assert sections[2].heading_en == "Article 3 (Delivery of Documents)"
    assert sections[2].heading_ja == "第3条（書面の交付）"

    assert sections[3].heading_en == "Article 4 (Payment Due Date)"
    assert sections[3].heading_ja == "第4条（支払期日）"

    assert sections[4].heading_en == "Supplementary Provisions"
    assert sections[4].heading_ja == "附則"


def test_page_header_dropped_and_article_1_continues() -> None:
    """Page headers and bare page numbers in noise_lines are dropped and Article 1 continues."""
    markdown = _load_fake_fixture()
    sections = parse_law_markdown(markdown, noise_lines=frozenset({"Fake Act Header Line"}))

    art1 = sections[0]
    assert "Fake Act Header Line" not in art1.text_en
    assert "Fake Act Header Line" not in art1.text_ja
    assert "\n3\n" not in art1.text_en
    assert "\n3\n" not in art1.text_ja

    # Continued text is present
    assert "This Act shall apply to all business operators." in art1.text_en
    assert "この法律はすべての事業者に適用される。" in art1.text_ja

    # Wrap space is fixed
    assert "として" in art1.text_ja
    assert "とし て" not in art1.text_ja


def test_cross_reference_does_not_start_article() -> None:
    """An English line starting with Article 1 inside Article 3 is treated as body text."""
    markdown = _load_fake_fixture()
    sections = parse_law_markdown(markdown, noise_lines=frozenset({"Fake Act Header Line"}))

    art3 = sections[2]
    assert art3.number == 3
    assert "Article 1, paragraph (2) of this Act shall apply mutatis mutandis" in art3.text_en
    # Ensure article count is still exactly 4 articles + supplementary
    assert [s.number for s in sections] == [1, 2, 3, 4, None]


def test_missing_japanese_article_raises_error() -> None:
    """Missing Japanese article number raises LawParseError."""
    broken_md = """
    ## Chapter I General Provisions
    （目的）
    (Purpose)
    - 第一条 この法律は...
    - Article 1 Purpose text...
    - 第二条 定義...
    - Article 2 Definitions text...
    - Article 3 Delivery text...
    - 第四条 支払...
    - Article 4 Payment text...
    """
    with pytest.raises(LawParseError, match="missing|mismatch"):
        parse_law_markdown(broken_md, noise_lines=frozenset())


def test_chunk_sections_splits_long_text() -> None:
    """chunk_sections splits long sections into parts with (part 2) and never cuts a line."""
    sec = LawSection(
        number=3,
        heading_en="Article 3 (Clear Indication of Terms)",
        heading_ja="第3条（明示等）",
        text_en="Line one of English terms.\nLine two of English terms.\nLine three.",
        text_ja="一行目の日本語明示事項。\n二行目の日本語明示事項。\n三行目。",
    )

    # Max chars 40: line 1 (26 chars); lines 2 and 3 fit together (38 chars)
    chunks_en = chunk_sections([sec], lang="en", max_chars=40)
    assert len(chunks_en) == 2
    assert chunks_en[0][0] == "Article 3 (Clear Indication of Terms)"
    assert chunks_en[0][1] == "Line one of English terms."
    assert chunks_en[1][0] == "Article 3 (Clear Indication of Terms) (part 2)"
    assert chunks_en[1][1] == "Line two of English terms.\nLine three."

    chunks_ja = chunk_sections([sec], lang="ja", max_chars=20)
    assert len(chunks_ja) == 2
    assert chunks_ja[0][0] == "第3条（明示等）"
    assert chunks_ja[0][1] == "一行目の日本語明示事項。"
    assert chunks_ja[1][0] == "第3条（明示等）（その2）"
    assert chunks_ja[1][1] == "二行目の日本語明示事項。\n三行目。"
