"""Scheduled and on-read timer checks for FreelanceGuard milestones."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Deal as DealRow
from app.db.models import DealVersion, MilestoneRow, SubmissionRow
from app.db.session import make_engine, make_session_factory
from app.domain.contract import deal_from_content
from app.domain.deal import DealStatus, MilestoneStatus
from app.domain.state_machine import Action
from app.services.breach import detect_abandonment
from app.services.milestones import perform_action

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TimerReport:
    """Summary of milestone IDs transitioned by a timer pass."""

    auto_released: list[UUID]
    ghosted: list[UUID]


def _as_utc(dt: datetime) -> datetime:
    """Normalize a datetime to UTC-aware."""
    return dt.astimezone(UTC) if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _is_auto_release_due(
    session: Session,
    deal_row: DealRow,
    milestone_id: UUID,
    now: datetime,
) -> bool:
    """Return True if the milestone's latest submission is past auto_release_days."""
    if deal_row.locked_version_id is None:
        return False
    locked_version = session.get(DealVersion, deal_row.locked_version_id)
    if locked_version is None:
        return False
    auto_release_days = deal_from_content(locked_version.content).terms.auto_release_days

    sub_stmt = (
        select(SubmissionRow)
        .where(
            SubmissionRow.deal_id == deal_row.id,
            SubmissionRow.milestone_id == milestone_id,
        )
        .order_by(SubmissionRow.round.desc(), SubmissionRow.created_at.desc())
        .limit(1)
    )
    latest_submission = session.execute(sub_stmt).scalar_one_or_none()
    if latest_submission is None:
        return False

    submitted_at = _as_utc(latest_submission.created_at)
    now_utc = _as_utc(now)
    return now_utc - submitted_at >= timedelta(days=auto_release_days)


def run_timers(
    session: Session,
    *,
    now: datetime,
    deal_id: UUID | None = None,
) -> TimerReport:
    """Apply due auto-releases and ghosting across locked deals (or one deal)."""
    stmt = (
        select(MilestoneRow.id, MilestoneRow.deal_id)
        .join(DealRow, DealRow.id == MilestoneRow.deal_id)
        .where(
            DealRow.status == DealStatus.LOCKED,
            MilestoneRow.status.in_(
                (
                    MilestoneStatus.SUBMITTED,
                    MilestoneStatus.FUNDED,
                    MilestoneStatus.REVISION,
                )
            ),
        )
        .order_by(MilestoneRow.deal_id.asc(), MilestoneRow.id.asc())
    )
    if deal_id is not None:
        stmt = stmt.where(MilestoneRow.deal_id == deal_id)

    candidates = session.execute(stmt).all()

    auto_released: list[UUID] = []
    ghosted: list[UUID] = []

    for milestone_id, candidate_deal_id in candidates:
        try:
            executed_action: Action | None = None
            with session.begin_nested():
                deal_row = session.execute(
                    select(DealRow)
                    .where(DealRow.id == candidate_deal_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                ).scalar_one_or_none()
                milestone_row = session.execute(
                    select(MilestoneRow)
                    .where(
                        MilestoneRow.id == milestone_id,
                        MilestoneRow.deal_id == candidate_deal_id,
                    )
                    .with_for_update()
                    .execution_options(populate_existing=True)
                ).scalar_one_or_none()

                if (
                    deal_row is None
                    or deal_row.status != DealStatus.LOCKED
                    or milestone_row is None
                ):
                    continue

                if milestone_row.status == MilestoneStatus.SUBMITTED:
                    if _is_auto_release_due(session, deal_row, milestone_row.id, now):
                        perform_action(
                            session,
                            candidate_deal_id,
                            milestone_row.id,
                            Action.AUTO_RELEASE,
                            None,
                            now,
                        )
                        executed_action = Action.AUTO_RELEASE
                elif milestone_row.status in (
                    MilestoneStatus.FUNDED,
                    MilestoneStatus.REVISION,
                ):
                    facts = detect_abandonment(session, candidate_deal_id, milestone_row.id, now)
                    if facts is not None:
                        perform_action(
                            session,
                            candidate_deal_id,
                            milestone_row.id,
                            Action.MARK_GHOSTED,
                            None,
                            now,
                        )
                        executed_action = Action.MARK_GHOSTED

            if executed_action is Action.AUTO_RELEASE:
                auto_released.append(milestone_id)
            elif executed_action is Action.MARK_GHOSTED:
                ghosted.append(milestone_id)
        except Exception as exc:
            logger.warning(
                "Timer failed for milestone %s: %s",
                milestone_id,
                type(exc).__name__,
            )

    logger.info(
        "Timers finished: auto_released=%d ghosted=%d",
        len(auto_released),
        len(ghosted),
    )
    return TimerReport(auto_released=auto_released, ghosted=ghosted)


def main() -> None:
    """Open a session, run timers across all deals, commit, and log counts."""
    settings = get_settings()
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    try:
        with session_factory() as session:
            report = run_timers(session, now=datetime.now(UTC))
            session.commit()
            logger.info(
                "Scheduled timers committed: auto_released=%d ghosted=%d",
                len(report.auto_released),
                len(report.ghosted),
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
