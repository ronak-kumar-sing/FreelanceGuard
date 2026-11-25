"""m6 rulebook_check kind

Revision ID: af01368897b6
Revises: 835be4d64db7
Create Date: 2026-11-24 23:15:20.914284

Alembic autogenerate does not see CHECK constraint changes, so this migration
is written by hand: drop ck_ai_documents_kind and create it again with the
new value 'rulebook_check'.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "af01368897b6"
down_revision: str | Sequence[str] | None = "835be4d64db7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT = "ck_ai_documents_kind"


def upgrade() -> None:
    """Allow kind = 'rulebook_check'."""
    op.drop_constraint(op.f(CONSTRAINT), "ai_documents", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT),
        "ai_documents",
        "kind IN ('evidence_pack', 'breach_notice', 'rulebook_check')",
    )


def downgrade() -> None:
    """Remove rulebook_check rows, then restore the two-value constraint."""
    op.execute("DELETE FROM ai_documents WHERE kind = 'rulebook_check'")
    op.drop_constraint(op.f(CONSTRAINT), "ai_documents", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT),
        "ai_documents",
        "kind IN ('evidence_pack', 'breach_notice')",
    )
