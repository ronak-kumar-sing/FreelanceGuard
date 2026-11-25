"""m7 submission_check kind

Revision ID: 7a6b5b59fcc4
Revises: 31129b337bf2
Create Date: 2026-11-25 17:31:54.690214

Alembic autogenerate does not see CHECK constraint changes, so this migration
is written by hand: drop ck_ai_documents_kind and create it again with the
new value 'submission_check'.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7a6b5b59fcc4"
down_revision: str | Sequence[str] | None = "31129b337bf2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "ck_ai_documents_kind"


def upgrade() -> None:
    """Allow kind = 'submission_check'."""
    op.drop_constraint(op.f(CONSTRAINT), "ai_documents", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT),
        "ai_documents",
        "kind IN ('evidence_pack', 'breach_notice', 'rulebook_check', 'submission_check')",
    )


def downgrade() -> None:
    """Remove submission_check rows, then restore the three-value constraint."""
    op.execute("DELETE FROM ai_documents WHERE kind = 'submission_check'")
    op.drop_constraint(op.f(CONSTRAINT), "ai_documents", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT),
        "ai_documents",
        "kind IN ('evidence_pack', 'breach_notice', 'rulebook_check')",
    )
