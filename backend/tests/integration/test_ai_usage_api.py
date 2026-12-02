"""Integration tests for admin AI usage HTTP API endpoint."""

from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import AiRun
from app.db.seed import ADMIN_ID, CLIENT_ID
from app.domain.ai_run import AiRunStatus
from tests.integration.conftest import FIXED_NOW, as_user


def _collect_keys(obj: Any) -> set[str]:
    """Recursively collect all dictionary keys from a JSON-like structure."""
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(str(k))
            keys.update(_collect_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            keys.update(_collect_keys(item))
    return keys


def test_admin_gets_ai_usage_without_error_or_user_id(
    client: TestClient,
    db_session: Session,
) -> None:
    """Admin receives 200 UsageSummaryOut with micro-USD and display strings, no error/user_id."""
    secret_error = "LEAKED_ERROR_TEXT_SHOULD_NOT_APPEAR"
    run = AiRun(
        id=uuid4(),
        feature="clarity_gate",
        prompt_version="v1",
        provider="ollama",
        model="qwen3:4b",
        status=AiRunStatus.INVALID_OUTPUT,
        attempts=1,
        input_tokens=10_000,
        output_tokens=2_000,
        thought_tokens=1_720,
        cost_micro_usd=0,
        latency_ms=420,
        error=secret_error,
        user_id=CLIENT_ID,
        created_at=FIXED_NOW - timedelta(hours=1),
    )
    db_session.add(run)
    db_session.flush()

    res = client.get("/admin/ai-usage?days=30", headers=as_user(ADMIN_ID))
    assert res.status_code == 200
    data = res.json()

    # 10_000 * 0.3 + (2_000 + 1_720) * 2.5 = 3_000 + 9_300 = 12_300 -> "$0.0123"
    assert data["total_runs"] == 1
    assert data["total_cost_micro_usd"] == 0
    assert data["total_cost_display"] == "$0.0000"
    assert data["total_reference_cost_micro_usd"] == 12_300
    assert data["total_reference_cost_display"] == "$0.0123"
    assert data["deals_with_ai"] == 0
    assert data["reference_cost_per_deal_micro_usd"] == 0
    assert data["reference_cost_per_deal_display"] == "$0.0000"

    assert len(data["features"]) == 1
    feat = data["features"][0]
    assert feat["feature"] == "clarity_gate"
    assert feat["cost_display"] == "$0.0000"
    assert feat["reference_cost_micro_usd"] == 12_300
    assert feat["reference_cost_display"] == "$0.0123"

    all_keys = _collect_keys(data)
    assert "error" not in all_keys
    assert "user_id" not in all_keys
    assert secret_error not in res.text


def test_non_admin_gets_403(client: TestClient) -> None:
    """A non-admin user receives 403 'Admins only'."""
    res = client.get("/admin/ai-usage", headers=as_user(CLIENT_ID))
    assert res.status_code == 403
    assert res.json()["detail"] == "Admins only"


def test_unauthenticated_gets_401(client: TestClient) -> None:
    """Missing authentication header returns 401."""
    res = client.get("/admin/ai-usage")
    assert res.status_code == 401


@pytest.mark.parametrize("bad_days", [0, -5, 366])
def test_days_outside_range_returns_422(client: TestClient, bad_days: int) -> None:
    """Query parameter days outside 1-365 returns 422."""
    res = client.get(f"/admin/ai-usage?days={bad_days}", headers=as_user(ADMIN_ID))
    assert res.status_code == 422
