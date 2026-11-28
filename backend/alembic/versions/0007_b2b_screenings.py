"""B2B screenings: organizations, HR members, org credits, screening links and candidates.

Additive only: existing tables keep working unchanged. ``interviews.kind`` defaults to
'practice', so every existing row and every existing code path stays a practice interview.

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def _id() -> sa.Column:
    return sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()"))


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()"))


def upgrade() -> None:
    op.add_column(
        "interviews",
        sa.Column("kind", sa.String(16), nullable=False, server_default=sa.text("'practice'")),
    )
    op.create_check_constraint("ck_interviews_kind", "interviews", "kind in ('practice','screening')")

    op.create_table(
        "organizations",
        _id(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        _ts("created_at"),
        _ts("updated_at"),
    )

    op.create_table(
        "org_members",
        _id(),
        sa.Column("org_id", UUID, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("role", sa.String(16), nullable=False, server_default=sa.text("'member'")),
        _ts("created_at"),
        sa.CheckConstraint("role in ('owner','member')", name="ck_org_members_role"),
        sa.UniqueConstraint("org_id", "email", name="uq_org_members_email"),
    )
    op.create_index("ix_org_members_email", "org_members", ["email"])

    op.create_table(
        "org_credit_grants",
        _id(),
        sa.Column("org_id", UUID, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by", UUID, sa.ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True),
        _ts("created_at"),
    )
    op.create_index("ix_org_credit_grants_org", "org_credit_grants", ["org_id", "created_at"])

    op.create_table(
        "screenings",
        _id(),
        sa.Column("org_id", UUID, sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by", UUID, sa.ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("job_role", sa.String(200), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("evaluation_rigor", sa.String(16), nullable=False),
        sa.Column("jd_text", sa.Text(), nullable=False),
        sa.Column("jd_extracted", postgresql.JSONB(), nullable=False),
        sa.Column("public_token", sa.String(64), nullable=False, unique=True),
        sa.Column("status", sa.String(16), nullable=False, server_default=sa.text("'open'")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("max_candidates", sa.Integer(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint("duration_minutes in (10,20,30,45)", name="ck_screenings_duration"),
        sa.CheckConstraint(
            "evaluation_rigor in ('standard','target_bar','stress_test')", name="ck_screenings_rigor"
        ),
        sa.CheckConstraint("status in ('open','closed')", name="ck_screenings_status"),
    )
    op.create_index("ix_screenings_org_created", "screenings", ["org_id", "created_at"])

    op.create_table(
        "candidates",
        _id(),
        sa.Column("screening_id", UUID, sa.ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True),
        sa.Column(
            "interview_id", UUID, sa.ForeignKey("interviews.id", ondelete="SET NULL"), nullable=True, unique=True
        ),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("hr_note", sa.Text(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint("decision in ('pending','shortlisted','rejected')", name="ck_candidates_decision"),
        sa.UniqueConstraint("screening_id", "email", name="uq_candidates_screening_email"),
    )
    op.create_index("ix_candidates_screening_created", "candidates", ["screening_id", "created_at"])
    op.create_index("ix_candidates_user", "candidates", ["user_id"])

    # Only the backend (service role) reads these tables. With RLS on and no policies,
    # the public Supabase keys cannot read or write them directly.
    op.execute(
        """
        do $$
        begin
          if exists (select 1 from pg_namespace where nspname = 'auth') then
            execute 'alter table public.organizations enable row level security';
            execute 'alter table public.org_members enable row level security';
            execute 'alter table public.org_credit_grants enable row level security';
            execute 'alter table public.screenings enable row level security';
            execute 'alter table public.candidates enable row level security';
          end if;
        end $$;
        """
    )


def downgrade() -> None:
    op.drop_index("ix_candidates_user", table_name="candidates")
    op.drop_index("ix_candidates_screening_created", table_name="candidates")
    op.drop_table("candidates")
    op.drop_index("ix_screenings_org_created", table_name="screenings")
    op.drop_table("screenings")
    op.drop_index("ix_org_credit_grants_org", table_name="org_credit_grants")
    op.drop_table("org_credit_grants")
    op.drop_index("ix_org_members_email", table_name="org_members")
    op.drop_table("org_members")
    op.drop_table("organizations")
    op.drop_constraint("ck_interviews_kind", "interviews", type_="check")
    op.drop_column("interviews", "kind")
