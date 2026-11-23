"""WhatsApp chat export parsing, contact redaction, and prompt fencing."""

import re
from dataclasses import dataclass

_ANDROID_PREFIX_RE = re.compile(
    r"^\s*(\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4},?\s+\d{1,2}:\d{2}"
    r"(?::\d{2})?(?:\s*[apAP]\.?[mM]\.?)?)\s+[-–—]\s+(.*)$"
)
_IOS_PREFIX_RE = re.compile(
    r"^\s*\[(\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4},?\s+\d{1,2}:\d{2}"
    r"(?::\d{2})?(?:\s*[apAP]\.?[mM]\.?)?)\]\s*(.*)$"
)
_SENDER_RE = re.compile(r"^([^:\n]+?):(?:\s+(.*)|\s*$)")

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z0-9-]{2,}\b")
_DATE_RE = re.compile(r"^(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})$")
_PHONE_CANDIDATE_RE = re.compile(
    r"(?<![\w@])(?:\+?\d[\d\s\-()]{6,}\d|\(\d{2,4}\)[\d\s\-]{4,}\d)(?![\w])"
)


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """A single parsed message from a chat export."""

    timestamp: str | None
    sender: str
    text: str


def redact_contacts(text: str) -> str:
    """Redact email addresses and phone numbers from chat text."""
    redacted = _EMAIL_RE.sub("[email]", text)

    def _replace_phone(match: re.Match[str]) -> str:
        s = match.group(0)
        digits = [c for c in s if c.isdigit()]
        num_digits = len(digits)
        starts_with_plus = s.strip().startswith("+")
        is_phone = (starts_with_plus and 8 <= num_digits <= 15) or (10 <= num_digits <= 15)
        if not is_phone:
            return s
        if _DATE_RE.match(s.strip()):
            return s
        return "[phone]"

    return _PHONE_CANDIDATE_RE.sub(_replace_phone, redacted)


def parse_chat(text: str, max_messages: int = 2000) -> list[ChatMessage]:
    """Parse WhatsApp export or pasted chat text into structured messages."""
    cleaned = text.removeprefix("\ufeff").replace("\u200e", "")
    lines = cleaned.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    has_timestamps = any(
        bool(_ANDROID_PREFIX_RE.match(line) or _IOS_PREFIX_RE.match(line))
        for line in lines
        if line.strip()
    )

    messages: list[ChatMessage] = []
    current_timestamp: str | None = None
    current_sender: str | None = None
    current_lines: list[str] = []
    is_system = False

    def _commit_current() -> None:
        nonlocal current_timestamp, current_sender, current_lines
        if current_sender is not None:
            msg_text = "\n".join(current_lines).strip()
            messages.append(
                ChatMessage(
                    timestamp=current_timestamp,
                    sender=current_sender,
                    text=msg_text,
                )
            )
        current_timestamp = None
        current_sender = None
        current_lines = []

    if has_timestamps:
        for line in lines:
            if not line.strip() and current_sender is None:
                continue

            m_android = _ANDROID_PREFIX_RE.match(line)
            m_ios = _IOS_PREFIX_RE.match(line)
            if m_android or m_ios:
                _commit_current()
                m = m_android or m_ios
                assert m is not None
                timestamp = m.group(1).strip()
                rest = m.group(2)
                m_sender = _SENDER_RE.match(rest)
                if m_sender:
                    is_system = False
                    current_timestamp = timestamp
                    current_sender = m_sender.group(1).strip()
                    text_part = m_sender.group(2)
                    current_lines = [text_part] if text_part is not None else []
                else:
                    is_system = True
            else:
                if is_system:
                    continue
                if current_sender is not None:
                    current_lines.append(line)
        _commit_current()
    else:
        for line in lines:
            if not line.strip() and current_sender is None:
                continue
            m_sender = _SENDER_RE.match(line)
            if m_sender:
                _commit_current()
                current_timestamp = None
                current_sender = m_sender.group(1).strip()
                text_part = m_sender.group(2)
                current_lines = [text_part] if text_part is not None else []
            else:
                if current_sender is not None:
                    current_lines.append(line)
        _commit_current()

    if not messages:
        clean_strip = cleaned.strip()
        if clean_strip:
            return [ChatMessage(timestamp=None, sender="unknown", text=clean_strip)]
        return []

    if max_messages > 0 and len(messages) > max_messages:
        messages = messages[-max_messages:]
    return messages


def fence_chat(messages: list[ChatMessage]) -> str:
    """Format chat messages with redaction and enclose within <untrusted_chat> tags."""
    lines: list[str] = []
    for msg in messages:
        formatted = f"{msg.sender}: {msg.text}"
        redacted = redact_contacts(formatted)
        neutralized = re.sub(
            r"</untrusted_chat>", "</untrusted_chat_>", redacted, flags=re.IGNORECASE
        )
        lines.append(neutralized)

    if not lines:
        return "<untrusted_chat>\n</untrusted_chat>"
    content = "\n".join(lines)
    return f"<untrusted_chat>\n{content}\n</untrusted_chat>"
