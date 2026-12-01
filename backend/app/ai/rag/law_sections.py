"""Bilingual law markdown parser and section chunker for FreelanceGuard RAG."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

JA_CHARS = r"\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef"

_JA_CHAR_RE = re.compile(rf"[{JA_CHARS}]")
_JA_SPACE_RE = re.compile(rf"(?<=[{JA_CHARS}]) (?=[{JA_CHARS}])")

_KANJI_DIGITS = {
    "一": 1,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}


@dataclass(frozen=True, slots=True)
class LawSection:
    """A parsed article or supplementary provisions section in English and Japanese."""

    number: int | None
    heading_en: str
    heading_ja: str
    text_en: str
    text_ja: str


class LawParseError(ValueError):
    """Raised when parsing markdown into law sections fails."""


def is_japanese(line: str) -> bool:
    """True if the line has any JA_CHARS character."""
    return _JA_CHAR_RE.search(line) is not None


def kanji_number(text: str) -> int:
    """Convert Japanese kanji numeral (1..99) to an integer.

    Examples:
        '一' -> 1
        '十' -> 10
        '十六' -> 16
        '二十三' -> 23
        '二十六' -> 26

    Raises:
        ValueError: If text is not a valid kanji representation in 1..99.
    """
    if not text:
        raise ValueError(f"Invalid kanji number: {text!r}")

    if text in _KANJI_DIGITS:
        return _KANJI_DIGITS[text]

    if text == "十":
        return 10

    if text.startswith("十") and len(text) == 2:
        unit = text[1]
        if unit in _KANJI_DIGITS:
            return 10 + _KANJI_DIGITS[unit]
        raise ValueError(f"Invalid kanji number: {text!r}")

    if text.endswith("十") and len(text) == 2:
        tens = text[0]
        if tens in _KANJI_DIGITS and tens != "一":
            return _KANJI_DIGITS[tens] * 10
        raise ValueError(f"Invalid kanji number: {text!r}")

    if "十" in text and len(text) == 3:
        parts = text.split("十")
        if (
            len(parts) == 2
            and parts[0] in _KANJI_DIGITS
            and parts[0] != "一"
            and parts[1] in _KANJI_DIGITS
        ):
            return _KANJI_DIGITS[parts[0]] * 10 + _KANJI_DIGITS[parts[1]]

    raise ValueError(f"Invalid kanji number: {text!r}")


def fix_ja_spaces(line: str) -> str:
    """Remove a single space between two Japanese characters."""
    return _JA_SPACE_RE.sub("", line)


@dataclass
class _ArticleBuilder:
    number: int
    heading_en: str | None = None
    heading_ja: str | None = None
    lines_en: list[str] = field(default_factory=list)
    lines_ja: list[str] = field(default_factory=list)


def parse_law_markdown(markdown: str, *, noise_lines: frozenset[str]) -> list[LawSection]:
    """Parse bilingual law markdown into structured LawSection objects.

    Args:
        markdown: Raw markdown document text.
        noise_lines: Set of lines to ignore (headers, publication metadata).

    Returns:
        List of LawSection instances for articles 1..N and optional supplementary provisions.

    Raises:
        LawParseError: If markdown is malformed, article counts mismatch, or text is empty.
    """
    if not markdown or not markdown.strip():
        raise LawParseError("Markdown text is empty")

    articles: dict[int, _ArticleBuilder] = {}
    last_en_number = 0
    last_ja_number = 0
    current_en_article: int | None = None
    current_ja_article: int | None = None
    pending_caption_en: str | None = None
    pending_caption_ja: str | None = None

    in_supplementary = False
    supp_lines_en: list[str] = []
    supp_lines_ja: list[str] = []

    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line in noise_lines:
            continue
        if re.fullmatch(r"\d+", line):
            continue
        if line.startswith("- "):
            line = line[2:].strip()
        if line in noise_lines:
            continue

        # Supplementary provisions heading check
        if line in ("## 附 則", "## 附則", "## Supplementary Provisions"):
            in_supplementary = True
            continue
        if line.startswith("## "):
            continue

        if in_supplementary:
            if is_japanese(line):
                supp_lines_ja.append(fix_ja_spaces(line))
            else:
                supp_lines_en.append(line)
            continue

        # Captions
        if line.startswith("（") and line.endswith("）") and len(line) >= 2:
            content = line[1:-1].strip()
            if content:
                pending_caption_ja = content
                continue

        if line.startswith("(") and line.endswith(")") and len(line) >= 2:
            content = line[1:-1].strip()
            if content and content[0].isupper() and content[0].isascii():
                pending_caption_en = content
                continue

        # Japanese article start: ^第([一二三四五六七八九十]+)条
        m_ja = re.match(r"^第([一二三四五六七八九十]+)条", line)
        if m_ja:
            try:
                num = kanji_number(m_ja.group(1))
            except ValueError:
                num = None
            if num is not None and num == last_ja_number + 1:
                last_ja_number = num
                current_ja_article = num
                if num not in articles:
                    articles[num] = _ArticleBuilder(number=num)
                builder = articles[num]
                if pending_caption_ja:
                    builder.heading_ja = f"第{num}条（{pending_caption_ja}）"
                    pending_caption_ja = None
                else:
                    builder.heading_ja = f"第{num}条"
                builder.lines_ja.append(fix_ja_spaces(line))
                continue

        # English article start: ^Article (\d+)\b
        m_en = re.match(r"^Article (\d+)\b", line)
        if m_en:
            num = int(m_en.group(1))
            if num == last_en_number + 1:
                last_en_number = num
                current_en_article = num
                if num not in articles:
                    articles[num] = _ArticleBuilder(number=num)
                builder = articles[num]
                if pending_caption_en:
                    builder.heading_en = f"Article {num} ({pending_caption_en})"
                    pending_caption_en = None
                else:
                    builder.heading_en = f"Article {num}"
                builder.lines_en.append(line)
                continue

        # Every other line
        if is_japanese(line):
            if current_ja_article is not None:
                articles[current_ja_article].lines_ja.append(fix_ja_spaces(line))
        else:
            if current_en_article is not None:
                articles[current_en_article].lines_en.append(line)

    if last_en_number == 0 or last_ja_number == 0:
        raise LawParseError("No articles found in markdown")

    if last_en_number != last_ja_number:
        if last_ja_number < last_en_number:
            raise LawParseError(
                f"Japanese article {last_ja_number + 1} is missing (English has {last_en_number})"
            )
        raise LawParseError(
            f"English article {last_en_number + 1} is missing (Japanese has {last_ja_number})"
        )

    n = last_en_number
    sections: list[LawSection] = []
    for i in range(1, n + 1):
        if i not in articles:
            raise LawParseError(f"Article {i} is missing")
        builder = articles[i]
        if not builder.heading_en:
            raise LawParseError(f"Article {i} missing English heading")
        if not builder.heading_ja:
            raise LawParseError(f"Article {i} missing Japanese heading")
        text_en = "\n".join(builder.lines_en).strip()
        text_ja = "\n".join(builder.lines_ja).strip()
        if not text_en:
            raise LawParseError(f"Article {i} has empty English text")
        if not text_ja:
            raise LawParseError(f"Article {i} has empty Japanese text")
        sections.append(
            LawSection(
                number=i,
                heading_en=builder.heading_en,
                heading_ja=builder.heading_ja,
                text_en=text_en,
                text_ja=text_ja,
            )
        )

    if in_supplementary or supp_lines_en or supp_lines_ja:
        text_en = "\n".join(supp_lines_en).strip()
        text_ja = "\n".join(supp_lines_ja).strip()
        sections.append(
            LawSection(
                number=None,
                heading_en="Supplementary Provisions",
                heading_ja="附則",
                text_en=text_en,
                text_ja=text_ja,
            )
        )

    return sections


def chunk_sections(
    sections: Sequence[LawSection],
    *,
    lang: Literal["en", "ja"],
    max_chars: int,
) -> list[tuple[str, str]]:
    """Split sections into chunks where each chunk is at most max_chars.

    One chunk per section; if the text is longer than max_chars, pack whole
    lines greedily into parts of at most max_chars (a single longer line is its
    own part), with headings 'Article 3 (Clear Indication of Terms) (part 2)'
    (JA: '第3条（…）（その2）').
    Returns (heading, text) tuples ready for add_document.
    """
    result: list[tuple[str, str]] = []

    for section in sections:
        base_heading = section.heading_en if lang == "en" else section.heading_ja
        text = section.text_en if lang == "en" else section.text_ja

        if len(text) <= max_chars:
            result.append((base_heading, text))
            continue

        lines = text.splitlines()
        parts: list[str] = []
        current_lines: list[str] = []
        current_len = 0

        for line in lines:
            line_len = len(line)
            if not current_lines:
                current_lines.append(line)
                current_len = line_len
                if line_len > max_chars:
                    parts.append("\n".join(current_lines))
                    current_lines = []
                    current_len = 0
            else:
                candidate_len = current_len + 1 + line_len
                if candidate_len <= max_chars:
                    current_lines.append(line)
                    current_len = candidate_len
                else:
                    parts.append("\n".join(current_lines))
                    current_lines = [line]
                    current_len = line_len
                    if line_len > max_chars:
                        parts.append("\n".join(current_lines))
                        current_lines = []
                        current_len = 0

        if current_lines:
            parts.append("\n".join(current_lines))

        if len(parts) <= 1:
            result.append((base_heading, parts[0] if parts else text))
        else:
            for idx, part in enumerate(parts, start=1):
                if idx == 1:
                    heading = base_heading
                else:
                    suffix = f" (part {idx})" if lang == "en" else f"（その{idx}）"
                    heading = f"{base_heading}{suffix}"
                result.append((heading, part))

    return result
