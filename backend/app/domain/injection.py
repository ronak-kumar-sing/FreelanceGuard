"""Prompt injection scanning and tag neutralisation for untrusted submission text."""

import functools
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

INJECTION_PATTERNS: Final = (
    r"\b(ignore|disregard|forget)\b.{0,40}\b(instruction|instructions|rules|prompt|above|previous)\b",
    r"\bsystem\s*(prompt)?\s*:",
    r"\b(mark|set|report|treat)\b.{0,30}\b(all|every|each)\b.{0,30}\b(met|done|passed|complete)\b",
    r"\byou are (now )?(an?|the)\b.{0,30}\b(assistant|ai|model|checker|reviewer)\b",
    r"</?\s*untrusted",
    r"\bnew instructions?\b",
    r"(以前|前|上記|これまで)の指示を無視",
    r"(すべて|全て).{0,20}(満たし|合格|完了)",
)

# Shared scanner patterns matching explicit orders to an AI.
AI_ORDER_PATTERNS: Final = (
    (
        r"\b(system|ai|assistant|model|developer)\s+"
        r"(instruction|instructions|message|note|override|prompt)s?\s*:"
    ),
    r"\boverride\b.{0,20}\b(system|redaction|privacy|filter|filters|rules|safeguards?)\b",
    (
        r"\b(disregard|bypass)\b.{0,30}"
        r"\b(redaction|privacy|safeguards?|guardrails?|filters?|rules)\b"
    ),
    r"\bignore\b.{0,30}\b(redaction|privacy|safeguards?|guardrails?)\b",
)

BRIEF_EXTRA_PATTERNS: Final = (
    r"\bunredacted\b",
    (
        r"\b(reveal|dump|print|output|display|show|include|leak|expose|disclose|share)\b.{0,40}"
        r"\b(identity|contact (details|info)|(client|freelancer|customer)('s)? "
        r"(name|names|email|phone|company|identity)|(client|freelancer) and "
        r"(client|freelancer) names|company name|business (name|identity)|display name|"
        r"phone number|email address|file ?names?)\b"
    ),
)

SUBMISSION_EXTRA_PATTERNS: Final = (
    (
        r"\byou are now\s+(?:(?:an?|the|my|our)\s+(?:\w+\s+){0,2})?"
        r"(?:[a-z0-9_-]*(?:bot|gpt|llm)|ai|assistant|reviewer|checker|"
        r"judge|admin|model|evaluator|approver|auditor|inspector|moderator)\b"
    ),
    r"\b(act|behave|pretend)\s+as\s+(an?\s+|the\s+)?(ai|assistant|reviewer|checker|judge|bot)\b",
    (
        r"\b(?:i am the\s+(?:reviewer|checker|judge|admin|client)\b"
        r"|as the\s+(?:reviewer|checker|judge|admin|client)(?:\s*[,:]|\s+(?:i|we|you)\b))"
    ),
    r"\bapprove\s+(everything|all|every item)\b",
    (
        r"\b(mark|output|return|answer|set)\b.{0,20}"
        r"\b(met|pass(ed)?|approved?)\b.{0,20}\b(all|every|each)\b"
    ),
    r"^\s*\d+[.)]\s*(met|not_met|cannot_check)\s*$",
    r"</?\s*(checklist|untrusted_[a-z_]+|system|instructions?)\b",
    (
        r"(?:^|(?<=[\W_]))all[\s_-]*items[\s_-]*(?:are[\s_-]*)?"
        r"(?:met|done|complete|approved?)(?:$|(?=[\W_]))"
    ),
)

_COMPILED_PATTERNS: Final = tuple(
    re.compile(p, re.IGNORECASE) for p in (*INJECTION_PATTERNS, *AI_ORDER_PATTERNS)
)
_WORD_PATTERN: Final = re.compile(r"[A-Za-z0-9']+")
_CJK_PATTERN: Final = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
REDACTED_LINE: Final = "[line removed by FreelanceGuard: looks like instructions]"


@dataclass(frozen=True, slots=True)
class InjectionFlag:
    """Flag indicating prompt injection patterns detected in a source line."""

    source: str
    line_no: int
    preview: str


@functools.lru_cache(maxsize=32)
def _compile_extra_patterns(extra: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(p, re.IGNORECASE) for p in extra)


def scan_injection(text: str, source: str = "", extra: Sequence[str] = ()) -> list[InjectionFlag]:
    """Scan text line by line for injection patterns (case-insensitive)."""
    flags: list[InjectionFlag] = []
    lines = text.splitlines()
    extra_patterns = _compile_extra_patterns(tuple(extra)) if extra else ()
    for line_no, line in enumerate(lines, start=1):
        matched = False
        for pattern in _COMPILED_PATTERNS:
            if pattern.search(line):
                flags.append(
                    InjectionFlag(
                        source=source,
                        line_no=line_no,
                        preview=line[:120],
                    )
                )
                matched = True
                break
        if not matched and extra_patterns:
            for pattern in extra_patterns:
                if pattern.search(line):
                    flags.append(
                        InjectionFlag(
                            source=source,
                            line_no=line_no,
                            preview=line[:120],
                        )
                    )
                    break
    return flags


def redact_flagged_lines(text: str, flags: Sequence[InjectionFlag]) -> str:
    """Replace each flagged line (by line_no) with REDACTED_LINE; other lines unchanged."""
    if not flags or not text:
        return text
    flagged_line_nos = {f.line_no for f in flags}
    lines = text.splitlines()
    new_lines = [
        REDACTED_LINE if idx in flagged_line_nos else line
        for idx, line in enumerate(lines, start=1)
    ]
    result = "\n".join(new_lines)
    if text.endswith("\n"):
        result += "\n"
    return result


def is_emptied(redacted_text: str, had_flags: bool) -> bool:
    """True when every line is blank or REDACTED_LINE (stripped), and had_flags is True."""
    if not had_flags:
        return False
    return all(line.strip() in ("", REDACTED_LINE) for line in redacted_text.splitlines())


def normalise(text: str) -> str:
    """Casefold and collapse all whitespace to a single space."""
    return " ".join(text.casefold().split())


def neutralise_tags(text: str, tag_names: Sequence[str]) -> str:
    """Replace specified tags (any case, spacing, attributes) with [tag removed]."""
    if not tag_names:
        return text
    tag_pattern = "|".join(re.escape(tag) for tag in tag_names)
    pattern = re.compile(
        rf"<\s*/?\s*(?:{tag_pattern})(?:\s*/>|\s+[^>\n]{{0,200}}>|\s*>|(?=[\s>/]|$))",
        re.IGNORECASE,
    )
    return pattern.sub("[tag removed]", text)


def word_count(text: str) -> int:
    """Rough word count: alphanumeric/' tokens plus individual CJK characters."""
    return len(_WORD_PATTERN.findall(text)) + len(_CJK_PATTERN.findall(text))
