"""Prompt loading utilities for FreelanceGuard AI features."""

from pathlib import Path

_PROMPTS_DIR = Path(__file__).resolve().parent


def load_prompt(name: str, version: str) -> str:
    """Read <name>.<version>.md next to this file in UTF-8 encoding."""
    filename = f"{name}.{version}.md"
    prompt_path = _PROMPTS_DIR / filename
    if not prompt_path.is_file():
        raise FileNotFoundError(filename)
    return prompt_path.read_text(encoding="utf-8")
