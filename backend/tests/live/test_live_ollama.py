"""Live test calling real local Ollama model."""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.ai.features.clarity_gate import ClarityResult, Goal, check_goal
from app.ai.providers.ollama import OllamaClient


@pytest.mark.live
def test_live_ollama_clarity_check(db_session: Session) -> None:
    """Test Clarity Gate check on a fake clear goal using local Ollama qwen3:4b."""
    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen3:4b",
        timeout_seconds=120,
    )
    goal = Goal(
        title="Logo design",
        done_when=(
            "3 logo options as PNG, 2000x2000 px",
            "Final logo as SVG sent by email",
        ),
    )
    try:
        result = check_goal(client, db_session, goal, today=date.today())
        assert isinstance(result, ClarityResult)
        assert 0 <= result.score <= 100
    finally:
        client.close()
