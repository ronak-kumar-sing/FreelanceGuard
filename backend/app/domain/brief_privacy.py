"""Brief privacy checks and line validation for FreelanceGuard private rescue briefs."""

import re
from collections.abc import Sequence

from app.ai.features.chat_import import _DATE_RE, _EMAIL_RE, _PHONE_CANDIDATE_RE
from app.domain.injection import BRIEF_EXTRA_PATTERNS, scan_injection

_FILE_RE = re.compile(
    r"\b[\w-]+\.(pdf|txt|md|docx?|xlsx?|csv|zip|png|jpe?g|svg|json|psd|fig)\b",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://|www\.", re.IGNORECASE)


def nickname_like(word: str, name_parts: Sequence[str]) -> bool:
    """Check if word looks like a nickname for any of the given name parts.

    True when word starts with an uppercase letter, has 3+ letters, and for some
    name part p (3+ letters): the first 3 letters match (case-insensitive) and
    len(word) <= len(p) + 1. A name part equal to the word also counts.
    """
    if not (len(word) >= 3 and word[0].isupper() and word.isalpha()):
        return False
    word_3 = word[:3].casefold()
    word_len = len(word)
    for p in name_parts:
        if len(p) < 3:
            continue
        if word.casefold() == p.casefold():
            return True
        if word_3 == p[:3].casefold() and word_len <= len(p) + 1:
            return True
    return False


def line_problems(text: str, *, original: str, name_parts: Sequence[str]) -> list[str]:
    """Scan a brief line for privacy and policy violations, returning sorted problem codes only."""
    problems: set[str] = set()

    # 1. Email check
    if _EMAIL_RE.search(text):
        problems.add("email")

    # 2. Phone check (7+ digits, excluding valid dates)
    for match in _PHONE_CANDIDATE_RE.finditer(text):
        m_str = match.group(0)
        digits = [c for c in m_str if c.isdigit()]
        num_digits = len(digits)
        # 7+ digits, stricter than handover's rule on purpose
        is_phone = 7 <= num_digits <= 15
        if is_phone and not _DATE_RE.match(m_str.strip()):
            problems.add("phone")
            break

    # 3. URL check
    if _URL_RE.search(text):
        problems.add("url")

    # 4. Name part check (whole word, case-insensitive, 3+ chars)
    for p in name_parts:
        if len(p) >= 3:
            start_b = r"\b" if p[0].isalnum() or p[0] == "_" else ""
            end_b = r"\b" if p[-1].isalnum() or p[-1] == "_" else ""
            if re.search(rf"{start_b}{re.escape(p)}{end_b}", text, re.IGNORECASE):
                problems.add("name")
                break

    # 5. Nickname check
    for w in re.findall(r"[A-Za-z]+", text):
        if nickname_like(w, name_parts):
            problems.add("nickname")
            break

    # 6. Injection check
    if scan_injection(text, extra=BRIEF_EXTRA_PATTERNS):
        problems.add("injection")

    # 7. File name check
    if _FILE_RE.search(text):
        problems.add("file_name")

    # 8. New digits check
    text_digits = set(re.findall(r"\d+", text))
    orig_digits = set(re.findall(r"\d+", original))
    if text_digits - orig_digits:
        problems.add("new_digits")

    # 9. Too long check
    if len(text) > min(300, len(original) + 40):
        problems.add("too_long")

    return sorted(problems)
