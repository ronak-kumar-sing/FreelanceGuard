"""Judge client instantiation for faithfulness evals.

The judge is Gemini by default (D14). For a provisional local run, set the environment
variable EVAL_JUDGE_PROVIDER=ollama: the judge is then the local Ollama model. That judge is
the same small model that wrote the lines, so its scores are weaker evidence, and every saved
result names the judge it used.
"""

import os

from app.ai.llm_client import LLMClient
from app.ai.providers.gemini import GeminiClient
from app.ai.providers.ollama import OllamaClient
from app.config import Settings


def judge_provider() -> str:
    """Return the judge provider chosen for this run: "gemini" (default) or "ollama"."""
    value = os.environ.get("EVAL_JUDGE_PROVIDER", "gemini").strip().lower()
    return "ollama" if value == "ollama" else "gemini"


def judge_label(settings: Settings) -> str:
    """Return the judge name stored in eval results, e.g. "ollama/qwen3:4b"."""
    if judge_provider() == "ollama":
        return f"ollama/{settings.ollama_model}"
    return f"gemini/{settings.gemini_judge_model}"


PROVISIONAL_NOTE = (
    "PROVISIONAL: graded by the local Ollama judge, the same small model that wrote the lines. "
    "It passed calibration on 'supported' (6/6) but not on 'wrong_fact' (0/2), so wrong_fact_rate "
    "is not reported. Rerun with the Gemini judge (D14)."
)


def wrong_fact_trusted() -> bool:
    """Return True only for the Gemini judge; the Ollama judge failed calibration on wrong_fact."""
    return judge_provider() == "gemini"


def judge_note() -> str:
    """Return the note saved with judge eval results for this run."""
    return "" if wrong_fact_trusted() else PROVISIONAL_NOTE


def make_judge_client(settings: Settings) -> LLMClient | None:
    """Create the judge client, or None if the Gemini judge has no API key configured."""
    if judge_provider() == "ollama":
        return OllamaClient(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if settings.gemini_api_key is None:
        return None
    api_key_str = settings.gemini_api_key.get_secret_value().strip()
    if not api_key_str:
        return None
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model=settings.gemini_judge_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )
