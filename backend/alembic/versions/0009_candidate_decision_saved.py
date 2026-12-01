"""Candidates: "saved for future" decision and decision-email tracking.

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_candidates_decision", "candidates", type_="check")
    op.create_check_constraint(
        "ck_candidates_decision", "candidates", "decision in ('pending','shortlisted','rejected','saved')"
    )
    op.add_column("candidates", sa.Column("decision_emailed", sa.String(16), nullable=True))
    op.add_column("candidates", sa.Column("decision_emailed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("candidates", "decision_emailed_at")
    op.drop_column("candidates", "decision_emailed")
    op.execute("update candidates set decision = 'pending' where decision = 'saved'")
    op.drop_constraint("ck_candidates_decision", "candidates", type_="check")
    op.create_check_constraint(
        "ck_candidates_decision", "candidates", "decision in ('pending','shortlisted','rejected')"
    )
