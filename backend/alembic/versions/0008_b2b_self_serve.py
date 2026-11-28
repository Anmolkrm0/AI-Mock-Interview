"""B2B phase 2: self-serve companies, company credit packs and candidate invites.

Additive only. Existing payment orders keep org_id NULL and are credited to the payer
exactly as before.

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("organizations", sa.Column("legal_name", sa.String(200), nullable=True))
    op.add_column("organizations", sa.Column("gstin", sa.String(15), nullable=True))
    op.add_column("organizations", sa.Column("billing_address", sa.Text(), nullable=True))
    op.add_column("organizations", sa.Column("billing_email", sa.String(255), nullable=True))
    op.add_column(
        "organizations", sa.Column("low_credit_notified_at", sa.DateTime(timezone=True), nullable=True)
    )

    op.add_column(
        "payment_orders",
        sa.Column("org_id", UUID, sa.ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_payment_orders_org_id", "payment_orders", ["org_id"])

    op.add_column(
        "org_credit_grants",
        sa.Column("source", sa.String(16), nullable=False, server_default=sa.text("'admin'")),
    )
    op.create_check_constraint(
        "ck_org_credit_grants_source", "org_credit_grants", "source in ('admin','purchase','trial')"
    )
    op.add_column(
        "org_credit_grants",
        sa.Column(
            "payment_order_id", UUID, sa.ForeignKey("payment_orders.id", ondelete="SET NULL"), nullable=True
        ),
    )
    op.create_index(
        "uq_org_credit_grants_payment_order",
        "org_credit_grants",
        ["payment_order_id"],
        unique=True,
        postgresql_where=sa.text("payment_order_id IS NOT NULL"),
    )

    op.create_table(
        "screening_invites",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("screening_id", UUID, sa.ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_id", UUID, sa.ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("invited_by", UUID, sa.ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("email_status", sa.String(16), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminders_sent", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("last_reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "email_status in ('pending','sent','failed','not_configured')",
            name="ck_screening_invites_email_status",
        ),
        sa.UniqueConstraint("screening_id", "email", name="uq_screening_invites_email"),
    )
    op.create_index(
        "ix_screening_invites_screening_created", "screening_invites", ["screening_id", "created_at"]
    )
    op.execute(
        """
        do $$
        begin
          if exists (select 1 from pg_namespace where nspname = 'auth') then
            execute 'alter table public.screening_invites enable row level security';
          end if;
        end $$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_screening_invites_screening_created", table_name="screening_invites")
    op.drop_table("screening_invites")
    op.drop_index("uq_org_credit_grants_payment_order", table_name="org_credit_grants")
    op.drop_column("org_credit_grants", "payment_order_id")
    op.drop_constraint("ck_org_credit_grants_source", "org_credit_grants", type_="check")
    op.drop_column("org_credit_grants", "source")
    op.drop_index("ix_payment_orders_org_id", table_name="payment_orders")
    op.drop_column("payment_orders", "org_id")
    for col in ("low_credit_notified_at", "billing_email", "billing_address", "gstin", "legal_name"):
        op.drop_column("organizations", col)
