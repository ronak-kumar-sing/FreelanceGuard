"""Clarity Gate evaluation service and contract gate verification."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.features.clarity_gate import ClarityResult
from app.db.models import ClarityCheck
from app.domain.deal import Deal
from app.domain.hashing import canonical_json, sha256_hex


def goal_hash(title: str, done_when: Sequence[str]) -> str:
    """Compute 64-character SHA-256 hash of canonical goal representation."""
    return sha256_hex(canonical_json({"title": title, "done_when": list(done_when)}))


def save_results(
    session: Session,
    results: Sequence[ClarityResult],
    user_id: UUID,
) -> list[ClarityCheck]:
    """Save Clarity Gate evaluation results for a user."""
    checks: list[ClarityCheck] = []
    for r in results:
        check = ClarityCheck(
            id=uuid4(),
            goal_hash=goal_hash(r.goal.title, r.goal.done_when),
            score=r.score,
            passed=r.passed,
            ai_run_id=r.ai_run_id,
            user_id=user_id,
        )
        session.add(check)
        checks.append(check)
    session.flush()
    return checks


def require_clarity(
    session: Session,
    deal: Deal,
    user_id: UUID,
    now: datetime,
    max_age_days: int = 30,
) -> None:
    """Verify that every milestone goal has passed clarity gate within max_age_days."""
    from app.services.contracts import ContractError

    cutoff = now - timedelta(days=max_age_days)
    for milestone in deal.milestones:
        h = goal_hash(milestone.title, milestone.done_when)
        stmt = (
            select(ClarityCheck.id)
            .where(
                ClarityCheck.goal_hash == h,
                ClarityCheck.user_id == user_id,
                ClarityCheck.passed.is_(True),
                ClarityCheck.created_at >= cutoff,
            )
            .limit(1)
        )
        has_passed = session.execute(stmt).scalar_one_or_none() is not None
        if not has_passed:
            raise ContractError(
                f"Goal '{milestone.title}' has not passed the Clarity Gate: "
                "run a clarity check first"
            )
