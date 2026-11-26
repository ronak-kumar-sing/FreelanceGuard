"""m7 transfer foundations

Revision ID: 60eb8a169c9d
Revises: 4b630fe8d5d4
Create Date: 2026-11-26 18:08:27.397250

Autogenerate added the 3 columns and 2 foreign keys. Alembic does not see CHECK
constraint changes, so the CHECK parts are written by hand:
- ck_milestones_status gets 'transferred';
- ck_ledger_transactions_kind gets 'transfer';
- ck_rescue_requests_rescue_status gets 'confirmed'.

Existing ghosted milestones get ghosted_at from their mark_ghosted event, so the
abandoned record is not lost.

The downgrade refuses to run if any row uses a new value. Money rows must never
be deleted by a downgrade.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "60eb8a169c9d"
down_revision: str | Sequence[str] | None = "4b630fe8d5d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_MILESTONE_STATUSES = (
    "'draft', 'funded', 'submitted', 'revision', 'paid', 'disputed', 'ghosted', 'refunded'"
)
OLD_LEDGER_KINDS = "'top_up', 'fund', 'release', 'refund'"
OLD_RESCUE_STATUSES = "'draft', 'matched', 'closed'"

# (constraint, table, column, old values, new value)
CHECKS = (
    ("ck_milestones_status", "milestones", "status", OLD_MILESTONE_STATUSES, "transferred"),
    ("ck_ledger_transactions_kind", "ledger_transactions", "kind", OLD_LEDGER_KINDS, "transfer"),
    (
        "ck_rescue_requests_rescue_status",
        "rescue_requests",
        "status",
        OLD_RESCUE_STATUSES,
        "confirmed",
    ),
)


def upgrade() -> None:
    """Add the 3 columns, 2 foreign keys and the 3 new CHECK values."""
    op.add_column("deals", sa.Column("rescued_from_deal_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_deals_rescued_from_deal_id_deals"),
        "deals",
        "deals",
        ["rescued_from_deal_id"],
        ["id"],
    )
    op.add_column("milestones", sa.Column("ghosted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("rescue_requests", sa.Column("new_deal_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_rescue_requests_new_deal_id_deals"),
        "rescue_requests",
        "deals",
        ["new_deal_id"],
        ["id"],
    )

    # Keep the ghosting record for milestones that were ghosted before this column existed.
    op.execute(
        """
        UPDATE milestones AS m
        SET ghosted_at = (
            SELECT max(e.created_at) FROM events AS e
            WHERE e.event_type = 'milestone_mark_ghosted'
              AND e.payload->>'milestone_id' = m.id::text
        )
        WHERE m.status = 'ghosted' AND m.ghosted_at IS NULL
        """
    )
    op.execute(
        "UPDATE milestones SET ghosted_at = now() WHERE status = 'ghosted' AND ghosted_at IS NULL"
    )

    for name, table, column, old_values, new_value in CHECKS:
        op.drop_constraint(op.f(name), table, type_="check")
        op.create_check_constraint(op.f(name), table, f"{column} IN ({old_values}, '{new_value}')")


def downgrade() -> None:
    """Refuse if any row uses a new value; otherwise restore the old CHECKs and drop columns."""
    bind = op.get_bind()
    for _name, table, column, _old_values, new_value in CHECKS:
        count = bind.execute(
            sa.text(f"SELECT count(*) FROM {table} WHERE {column} = :value"),
            {"value": new_value},
        ).scalar_one()
        if count:
            raise RuntimeError(
                f"Cannot downgrade: {count} row(s) in {table} have {column} = '{new_value}'. "
                "Money and rescue records must never be deleted by a downgrade."
            )

    for name, table, column, old_values, _new_value in CHECKS:
        op.drop_constraint(op.f(name), table, type_="check")
        op.create_check_constraint(op.f(name), table, f"{column} IN ({old_values})")

    op.drop_constraint(
        op.f("fk_rescue_requests_new_deal_id_deals"), "rescue_requests", type_="foreignkey"
    )
    op.drop_column("rescue_requests", "new_deal_id")
    op.drop_column("milestones", "ghosted_at")
    op.drop_constraint(op.f("fk_deals_rescued_from_deal_id_deals"), "deals", type_="foreignkey")
    op.drop_column("deals", "rescued_from_deal_id")
