"""Atomic daily AI budget tracking backed by Postgres."""

from datetime import date
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import AiBudgetUsageRow


class AiBudgetExceeded(Exception):
    """Raised when a user reaches their daily AI request limit."""


def use_ai_budget(
    session: Session,
    user_id: UUID,
    today: date,
    limit: int,
) -> int:
    """Atomically increment today's AI usage count up to limit, or raise AiBudgetExceeded."""
    if limit <= 0:
        raise AiBudgetExceeded(f"Daily AI limit reached ({limit})")

    table = AiBudgetUsageRow.__table__
    stmt = (
        pg_insert(table)
        .values(user_id=user_id, day=today, count=1)
        .on_conflict_do_update(
            index_elements=[table.c.user_id, table.c.day],
            set_={"count": table.c.count + 1},
            where=table.c.count < limit,
        )
        .returning(table.c.count)
    )
    new_count = session.execute(stmt).scalar_one_or_none()
    if new_count is None:
        raise AiBudgetExceeded(f"Daily AI limit reached ({limit})")
    return int(new_count)
