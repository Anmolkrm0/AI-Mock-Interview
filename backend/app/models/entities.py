"""SQLAlchemy ORM models.

Every user-owned row carries ``user_id`` (directly or through its interview) so
ownership can be enforced in queries *and* by Postgres Row Level Security.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


def _updated() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Profile(Base):
    __tablename__ = "profiles"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(Text)
    is_anonymous: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("document_type in ('resume','job_description')", name="ck_documents_type"),
        CheckConstraint(
            "parsing_status in ('pending','extracting','parsed','failed')",
            name="ck_documents_parsing_status",
        ),
        Index("ix_documents_user_created", "user_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    document_type: Mapped[str] = mapped_column(String(32), nullable=False)
    file_name: Mapped[str | None] = mapped_column(Text)
    mime_type: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    storage_path: Mapped[str | None] = mapped_column(Text)
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    extracted_text: Mapped[str | None] = mapped_column(Text)
    extracted_data: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    parsing_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    parsing_error: Mapped[str | None] = mapped_column(String(64))
    text_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


INTERVIEW_STATUSES = (
    "created",
    "preparing",
    "ready",
    "connecting",
    "in_progress",
    "paused",
    "finalizing",
    "evaluating",
    "completed",
    "failed",
    "cancelled",
)


class Interview(Base):
    __tablename__ = "interviews"
    __table_args__ = (
        CheckConstraint("duration_minutes in (10,20,30,45)", name="ck_interviews_duration"),
        CheckConstraint(
            "evaluation_rigor in ('standard','target_bar','stress_test')",
            name="ck_interviews_rigor",
        ),
        CheckConstraint(
            "status in (" + ",".join(f"'{s}'" for s in INTERVIEW_STATUSES) + ")",
            name="ck_interviews_status",
        ),
        CheckConstraint("kind in ('practice','screening')", name="ck_interviews_kind"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_interviews_user_idem"),
        Index("ix_interviews_user_created", "user_id", "created_at"),
        Index("ix_interviews_status", "status"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    resume_document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL")
    )
    job_description_document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="SET NULL")
    )
    job_role: Mapped[str] = mapped_column(String(200), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    evaluation_rigor: Mapped[str] = mapped_column(String(16), nullable=False)
    recording_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    is_guest: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    guest_ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # "practice": a candidate's own mock interview. "screening": a B2B first round taken
    # through an employer's link (see Screening / Candidate); billed to the organization.
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False, default="practice", server_default=text("'practice'")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="created")
    failure_stage: Mapped[str | None] = mapped_column(String(32))
    failure_code: Mapped[str | None] = mapped_column(String(64))
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    live_tokens_issued: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()

    questions: Mapped[list[Question]] = relationship(
        back_populates="interview", order_by="Question.sequence_number", lazy="raise"
    )


class InterviewPlan(Base):
    __tablename__ = "interview_plans"
    __table_args__ = (UniqueConstraint("interview_id", "version", name="uq_plans_version"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False
    )
    plan_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = _created()


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        UniqueConstraint("interview_id", "sequence_number", name="uq_questions_sequence"),
        CheckConstraint(
            "status in ('pending','asked','answered','skipped','retaking')",
            name="ck_questions_status",
        ),
        CheckConstraint("difficulty between 1 and 5", name="ck_questions_difficulty"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    competency: Mapped[str] = mapped_column(String(120), nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False)
    question_type: Mapped[str] = mapped_column(String(32), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="core")
    time_allocation_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    expected_evidence: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    follow_up_topics: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()

    interview: Mapped[Interview] = relationship(back_populates="questions", lazy="raise")


class AnswerAttempt(Base):
    __tablename__ = "answer_attempts"
    __table_args__ = (
        UniqueConstraint("question_id", "attempt_number", name="uq_attempts_number"),
        CheckConstraint("answer_source in ('voice','text','none')", name="ck_attempts_source"),
        Index(
            "uq_attempts_one_selected",
            "question_id",
            unique=True,
            postgresql_where=text("selected_for_evaluation"),
        ),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    question_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("questions.id", ondelete="CASCADE"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    answer_source: Mapped[str] = mapped_column(String(8), nullable=False)
    transcript_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    exchange: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    selected_for_evaluation: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_skipped: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class InterviewEvent(Base):
    __tablename__ = "interview_events"
    __table_args__ = (
        UniqueConstraint("interview_id", "sequence_number", name="uq_events_sequence"),
        UniqueConstraint("interview_id", "client_event_id", name="uq_events_client_id"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False
    )
    client_event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    event_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = _created()


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (
        UniqueConstraint("interview_id", name="uq_reports_interview"),
        CheckConstraint(
            "overall_score is null or (overall_score >= 0 and overall_score <= 100)",
            name="ck_reports_score",
        ),
        CheckConstraint("report_status in ('pending','completed','failed')", name="ck_reports_status"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False
    )
    overall_score: Mapped[float | None] = mapped_column(Float)
    evidence_sufficiency: Mapped[str | None] = mapped_column(String(16))
    competency_scores: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    question_evaluations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    strengths: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    improvement_areas: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    recommendations: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, default=list)
    summary: Mapped[str | None] = mapped_column(Text)
    unevaluated_questions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    model_info: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    report_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class Recording(Base):
    """One current recording pointer per user (primary key = user_id)."""

    __tablename__ = "recordings"
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True
    )
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False
    )
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()


class RecordingUpload(Base):
    """Every issued upload slot. Used to validate confirmations and clean orphans."""

    __tablename__ = "recording_uploads"
    __table_args__ = (
        CheckConstraint("status in ('issued','confirmed','rejected','expired')", name="ck_uploads_status"),
        Index("ix_uploads_user_status", "user_id", "status"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False
    )
    storage_path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    expected_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="issued")
    created_at: Mapped[datetime] = _created()
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint("rating between 1 and 5", name="ck_feedback_rating"),
        UniqueConstraint("user_id", "interview_id", name="uq_feedback_user_interview"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comments: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class EvaluationJob(Base):
    """Durable job row so report generation survives restarts."""

    __tablename__ = "evaluation_jobs"
    __table_args__ = (
        UniqueConstraint("interview_id", name="uq_eval_jobs_interview"),
        CheckConstraint("status in ('queued','running','succeeded','failed')", name="ck_eval_jobs_status"),
        Index("ix_eval_jobs_runnable", "status", "next_run_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    interview_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class StorageCleanupTask(Base):
    __tablename__ = "storage_cleanup_tasks"
    __table_args__ = (
        CheckConstraint("status in ('pending','done','failed')", name="ck_cleanup_status"),
        Index("ix_cleanup_pending", "status", "next_run_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    bucket: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = _created()


class AIUsage(Base):
    __tablename__ = "ai_usage"
    __table_args__ = (Index("ix_ai_usage_user_created", "user_id", "created_at"),)
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL")
    )
    interview_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="SET NULL")
    )
    operation: Mapped[str] = mapped_column(String(48), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(96), nullable=False)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()


class GuestConversion(Base):
    __tablename__ = "guest_conversions"
    id: Mapped[uuid.UUID] = _uuid_pk()
    conversion_type: Mapped[str] = mapped_column(String(32), nullable=False)
    guest_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    registered_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = _created()


class PaymentOrder(Base):
    __tablename__ = "payment_orders"
    __table_args__ = (
        CheckConstraint("status in ('created','paid','failed','expired')", name="ck_payment_orders_status"),
        Index("ix_payment_orders_user_created", "user_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    # Set for a company credit pack: the credits go to this organization, not the payer.
    org_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    package_code: Mapped[str] = mapped_column(String(32), nullable=False)
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR", server_default=text("'INR'"))
    cf_order_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    cf_payment_id: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="created")
    created_at: Mapped[datetime] = _created()
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CreditLedger(Base):
    __tablename__ = "credit_ledger"
    __table_args__ = (
        CheckConstraint(
            "reason in ('purchase','interview_use','interview_refund','free_grant','admin_grant')",
            name="ck_credit_ledger_reason",
        ),
        Index("ix_credit_ledger_user_created", "user_id", "created_at"),
        Index(
            "uq_credit_ledger_payment_order",
            "payment_order_id",
            unique=True,
            postgresql_where=text("payment_order_id IS NOT NULL"),
        ),
        Index(
            "uq_credit_ledger_interview_use",
            "interview_id",
            unique=True,
            postgresql_where=text("reason = 'interview_use'"),
        ),
        Index(
            "uq_credit_ledger_interview_refund",
            "interview_id",
            unique=True,
            postgresql_where=text("reason = 'interview_refund'"),
        ),
        Index(
            "uq_credit_ledger_user_free_grant",
            "user_id",
            unique=True,
            postgresql_where=text("reason = 'free_grant'"),
        ),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False
    )
    delta: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    payment_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_orders.id", ondelete="SET NULL"), nullable=True
    )
    interview_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="SET NULL"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _created()


class ContactMessage(Base):
    __tablename__ = "contact_messages"
    __table_args__ = (
        Index("ix_contact_messages_created", "created_at"),
        Index("ix_contact_messages_handled", "handled"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _created()
    handled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class GuestInterviewStat(Base):
    """Outcome of a guest interview kept after the guest account is deleted (no personal data)."""

    __tablename__ = "guest_interview_stats"
    interview_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    job_role: Mapped[str] = mapped_column(String(200), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    questions_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    questions_answered: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    overall_score: Mapped[float | None] = mapped_column(Float)
    archived_at: Mapped[datetime] = _created()


# ---------------------------------------------------------------- B2B screening


class Organization(Base):
    """An employer account. Created by an admin; HR members sign in with their own accounts."""

    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    # Billing details printed on invoices (all optional).
    legal_name: Mapped[str | None] = mapped_column(String(200))
    gstin: Mapped[str | None] = mapped_column(String(15))
    billing_address: Mapped[str | None] = mapped_column(Text)
    billing_email: Mapped[str | None] = mapped_column(String(255))
    # Set when the "credits running low" email goes out; cleared when credits are added.
    low_credit_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class OrgMember(Base):
    """Membership is keyed by verified email so an admin can add HRs before they sign up."""

    __tablename__ = "org_members"
    __table_args__ = (
        CheckConstraint("role in ('owner','member')", name="ck_org_members_role"),
        UniqueConstraint("org_id", "email", name="uq_org_members_email"),
        Index("ix_org_members_email", "email"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="member")
    created_at: Mapped[datetime] = _created()


class OrgCreditGrant(Base):
    """Credits added to an organization's wallet (positive) or corrected (negative)."""

    __tablename__ = "org_credit_grants"
    __table_args__ = (
        Index("ix_org_credit_grants_org", "org_id", "created_at"),
        CheckConstraint("source in ('admin','purchase','trial')", name="ck_org_credit_grants_source"),
        Index(
            "uq_org_credit_grants_payment_order",
            "payment_order_id",
            unique=True,
            postgresql_where=text("payment_order_id IS NOT NULL"),
        ),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    credits: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="admin", server_default=text("'admin'"))
    payment_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_orders.id", ondelete="SET NULL"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _created()


class Screening(Base):
    """One job opening with a shareable link that candidates use to take the AI first round."""

    __tablename__ = "screenings"
    __table_args__ = (
        CheckConstraint("duration_minutes in (10,20,30,45)", name="ck_screenings_duration"),
        CheckConstraint(
            "evaluation_rigor in ('standard','target_bar','stress_test')", name="ck_screenings_rigor"
        ),
        CheckConstraint("status in ('open','closed')", name="ck_screenings_status"),
        Index("ix_screenings_org_created", "org_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    job_role: Mapped[str] = mapped_column(String(200), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    evaluation_rigor: Mapped[str] = mapped_column(String(16), nullable=False)
    # A private copy of the parsed job description, so it outlives document retention.
    jd_text: Mapped[str] = mapped_column(Text, nullable=False)
    jd_extracted: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    public_token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_candidates: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class Candidate(Base):
    """A person who opened a screening link. Owns (through user_id) the screening interview."""

    __tablename__ = "candidates"
    __table_args__ = (
        CheckConstraint(
            "decision in ('pending','shortlisted','rejected','saved')", name="ck_candidates_decision"
        ),
        UniqueConstraint("screening_id", "email", name="uq_candidates_screening_email"),
        Index("ix_candidates_screening_created", "screening_id", "created_at"),
        Index("ix_candidates_user", "user_id"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    screening_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    interview_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    # The last decision the candidate was emailed about, so the same news is never sent twice.
    decision_emailed: Mapped[str | None] = mapped_column(String(16))
    decision_emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hr_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class ScreeningInvite(Base):
    """A personal invitation to one screening, sent by email or shared by HR."""

    __tablename__ = "screening_invites"
    __table_args__ = (
        CheckConstraint(
            "email_status in ('pending','sent','failed','not_configured')", name="ck_screening_invites_email_status"
        ),
        UniqueConstraint("screening_id", "email", name="uq_screening_invites_email"),
        Index("ix_screening_invites_screening_created", "screening_id", "created_at"),
    )
    id: Mapped[uuid.UUID] = _uuid_pk()
    screening_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("screenings.id", ondelete="CASCADE"), nullable=False
    )
    candidate_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("candidates.id", ondelete="SET NULL"), nullable=True
    )
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default=text("'pending'")
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminders_sent: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    last_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
