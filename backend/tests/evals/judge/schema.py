"""Judge verdict schemas and document evaluation helper."""

import re
import time
from pathlib import Path
from typing import Final

from pydantic import BaseModel, Field, ValidationInfo, model_validator

from app.ai.llm_client import LLMClient, LLMUnavailable, generate_structured

JUDGE_PROMPT_VERSION: Final[str] = "faithfulness.v1"
_PROMPT_PATH = Path(__file__).resolve().parent / f"{JUDGE_PROMPT_VERSION}.md"


class LineGrade(BaseModel):
    """Grade for an individual document line."""

    line: int = Field(ge=1)
    supported: bool
    wrong_fact: bool
    reason: str = Field(max_length=300)


class JudgeVerdict(BaseModel):
    """Structured verdict containing grades for all evaluated lines."""

    grades: list[LineGrade] = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def validate_line_numbers(self, info: ValidationInfo) -> "JudgeVerdict":
        """Verify that line numbers are unique and match exactly 1..n if n_lines provided."""
        lines = [g.line for g in self.grades]
        if len(lines) != len(set(lines)):
            raise ValueError(f"duplicate line numbers: {lines}")
        context = info.context or {}
        n_lines = context.get("n_lines")
        if n_lines is not None:
            expected = list(range(1, n_lines + 1))
            if lines != expected:
                raise ValueError(f"line numbers must be exactly 1..{n_lines}, got {lines}")
        return self


def _load_judge_prompt() -> str:
    """Load the judge system prompt markdown file."""
    return _PROMPT_PATH.read_text(encoding="utf-8")


def _fence_block(tag: str, content: str) -> str:
    """Fence content with XML tags, neutralizing nested closing tags."""
    cleaned = content.strip()
    open_tag = f"<{tag}>"
    close_tag = f"</{tag}>"
    if cleaned.lower().startswith(open_tag) and cleaned.lower().endswith(close_tag):
        cleaned = cleaned[len(open_tag) : -len(close_tag)].strip()
    neutralized = re.sub(rf"</{tag}>", f"</{tag}_>", cleaned, flags=re.IGNORECASE)
    if neutralized:
        return f"<{tag}>\n{neutralized}\n</{tag}>"
    return f"<{tag}>\n</{tag}>"


def _build_judge_user_prompt(
    facts_text: str,
    evidence_text: str,
    lines: list[tuple[str, list[str]]],
) -> str:
    """Format user prompt with <facts>, <evidence>, and <lines> blocks."""
    facts_block = _fence_block("facts", facts_text)
    evidence_block = _fence_block("evidence", evidence_text)

    formatted_lines: list[str] = []
    for idx, (text, refs) in enumerate(lines, start=1):
        safe_text = re.sub(r"</(evidence|facts|lines)>", r"</\1_>", text, flags=re.IGNORECASE)
        ref_part = f" [{', '.join(refs)}]" if refs else ""
        formatted_lines.append(f"{idx}.{ref_part} {safe_text}")

    lines_content = "\n".join(formatted_lines)
    lines_block = _fence_block("lines", lines_content)

    return f"{facts_block}\n\n{evidence_block}\n\n{lines_block}"


def judge_document(
    judge: LLMClient,
    *,
    facts_text: str,
    evidence_text: str,
    lines: list[tuple[str, list[str]]],
) -> list[LineGrade]:
    """Grade a document's lines for faithfulness using the LLM judge."""
    if not lines:
        return []

    system_prompt = _load_judge_prompt()
    user_prompt = _build_judge_user_prompt(facts_text, evidence_text, lines)
    validation_context = {"n_lines": len(lines)}

    try:
        result = generate_structured(
            judge,
            system=system_prompt,
            user=user_prompt,
            schema=JudgeVerdict,
            max_output_tokens=2000,
            validation_context=validation_context,
        )
    except LLMUnavailable as exc:
        msg = str(exc).lower()
        if "429" in msg or "rate limit" in msg or "resource_exhausted" in msg:
            time.sleep(20)
            result = generate_structured(
                judge,
                system=system_prompt,
                user=user_prompt,
                schema=JudgeVerdict,
                max_output_tokens=2000,
                validation_context=validation_context,
            )
        else:
            raise

    return result.value.grades
