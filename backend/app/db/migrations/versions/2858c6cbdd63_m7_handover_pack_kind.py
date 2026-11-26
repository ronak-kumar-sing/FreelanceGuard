"""m7 handover_pack kind

Revision ID: 2858c6cbdd63
Revises: 4d2cfc6fed6a
Create Date: 2026-11-26 13:52:41.426559

Alembic autogenerate does not see CHECK constraint changes, so this migration
is written by hand: drop ck_ai_documents_kind and create it again with the
new value 'handover_pack'.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2858c6cbdd63"
down_revision: str | Sequence[str] | None = "4d2cfc6fed6a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "ck_ai_documents_kind"


def upgrade() -> None:
    """Allow kind = 'handover_pack'."""
    op.drop_constraint(op.f(CONSTRAINT), "ai_documents", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT),
        "ai_documents",
        "kind IN ('evidence_pack', 'breach_notice', 'rulebook_check', "
        "'submission_check', 'handover_pack')",
    )


def downgrade() -> None:
    """Remove handover_pack rows, then restore the four-value constraint."""
    op.execute("DELETE FROM ai_documents WHERE kind = 'handover_pack'")
    op.drop_constraint(op.f(CONSTRAINT), "ai_documents", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT),
        "ai_documents",
        "kind IN ('evidence_pack', 'breach_notice', 'rulebook_check', 'submission_check')",
    )
