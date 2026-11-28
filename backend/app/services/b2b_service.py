"""B2B screening links: organizations, HR access, org credits and candidate interviews.

Design rules (so the practice app is unaffected):
* A screening interview is an ordinary ``Interview`` row with ``kind='screening'``, owned
  by the candidate's own (usually anonymous) session. The existing planner, live
  interviewer, evaluation worker and report pipeline run on it unchanged.
* Screening interviews never touch the personal credit ledger. The organization's
  balance is ``granted - used``, where "used" counts screening interviews that started
  (or were created in the last two hours and may still start). An interview that is
  cancelled, or never starts, stops counting on its own, so no refund job is needed.
* HR access is by verified email listed in ``org_members``.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Forbidden, NotFound, PaymentRequired, ValidationFailed
from app.models import (
    Candidate,
    Document,
    Interview,
    OrgCreditGrant,
    Organization,
    OrgMember,
    Report,
    Screening,
)
from app.services.auth_service import get_owned_document
from app.services.billing_service import calculate_interview_cost

# An unstarted screening interview holds its credits for this long, then releases them.
RESERVATION_WINDOW = timedelta(hours=2)
NOT_STARTED_STATES = ("created", "preparing", "ready", "connecting")


def now_utc() -> datetime:
    return datetime.now(UTC)


def new_public_token() -> str:
    # 12 url-safe characters (~72 bits): unguessable, still short enough to share.
    return secrets.token_urlsafe(9)


# ---------------------------------------------------------------- credits


def _counts_as_used(now: datetime):
    """SQL condition: this screening interview consumes the organization's credits."""
    return and_(
        Interview.kind == "screening",
        Interview.status != "cancelled",
        or_(
            Interview.started_at.is_not(None),
            and_(
                Interview.status.in_(NOT_STARTED_STATES),
                Interview.created_at >= now - RESERVATION_WINDOW,
            ),
        ),
    )


async def org_credit_totals(db: AsyncSession, org_id: uuid.UUID) -> tuple[int, int]:
    """Return (granted, used) for an organization."""
    granted = (
        await db.execute(
            select(func.coalesce(func.sum(OrgCreditGrant.credits), 0)).where(OrgCreditGrant.org_id == org_id)
        )
    ).scalar_one()
    durations = (
        await db.execute(
            select(Interview.duration_minutes)
            .join(Candidate, Candidate.interview_id == Interview.id)
            .join(Screening, Screening.id == Candidate.screening_id)
            .where(Screening.org_id == org_id, _counts_as_used(now_utc()))
        )
    ).scalars()
    used = sum(calculate_interview_cost(d) for d in durations)
    return int(granted or 0), used


async def org_balance(db: AsyncSession, org_id: uuid.UUID) -> int:
    granted, used = await org_credit_totals(db, org_id)
    return granted - used


# ---------------------------------------------------------------- HR access


async def member_orgs(db: AsyncSession, email: str) -> list[tuple[Organization, OrgMember]]:
    rows = (
        await db.execute(
            select(Organization, OrgMember)
            .join(OrgMember, OrgMember.org_id == Organization.id)
            .where(OrgMember.email == email.lower(), Organization.is_active.is_(True))
            .order_by(Organization.name)
        )
    ).all()
    return [(o, m) for o, m in rows]


async def require_member(db: AsyncSession, email: str, org_id: uuid.UUID) -> Organization:
    row = (
        await db.execute(
            select(Organization)
            .join(OrgMember, OrgMember.org_id == Organization.id)
            .where(
                Organization.id == org_id,
                Organization.is_active.is_(True),
                OrgMember.email == email.lower(),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFound("Organization not found.", code="ORG_NOT_FOUND")
    return row


async def get_member_screening(db: AsyncSession, email: str, screening_id: uuid.UUID) -> Screening:
    screening = await db.get(Screening, screening_id)
    if screening is None:
        raise NotFound("Screening not found.", code="SCREENING_NOT_FOUND")
    await require_member(db, email, screening.org_id)
    return screening


async def get_member_candidate(
    db: AsyncSession, email: str, candidate_id: uuid.UUID
) -> tuple[Candidate, Screening]:
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise NotFound("Candidate not found.", code="CANDIDATE_NOT_FOUND")
    screening = await get_member_screening(db, email, candidate.screening_id)
    return candidate, screening


# ---------------------------------------------------------------- screenings


async def create_screening(
    db: AsyncSession,
    *,
    org: Organization,
    created_by: uuid.UUID,
    title: str,
    job_role: str,
    job_description_document_id: uuid.UUID,
    duration_minutes: int,
    evaluation_rigor: str,
    expires_at: datetime | None,
    max_candidates: int | None,
) -> Screening:
    job = await get_owned_document(db, created_by, job_description_document_id)
    if job.document_type != "job_description":
        raise ValidationFailed("Choose a job description.", code="DOCUMENT_TYPE_MISMATCH")
    if job.parsing_status != "parsed" or not job.extracted_data or not job.extracted_text:
        raise ValidationFailed("The job description hasn't been parsed yet.", code="JOB_NOT_PARSED")
    expires_at = expiry_ok(expires_at)
    if expires_at is not None and expires_at <= now_utc():
        raise ValidationFailed("The expiry date must be in the future.", code="EXPIRY_IN_PAST")
    screening = Screening(
        id=uuid.uuid4(),
        org_id=org.id,
        created_by=created_by,
        title=title,
        job_role=job_role,
        duration_minutes=duration_minutes,
        evaluation_rigor=evaluation_rigor,
        jd_text=job.extracted_text,
        jd_extracted=job.extracted_data,
        public_token=new_public_token(),
        status="open",
        expires_at=expires_at,
        max_candidates=max_candidates,
    )
    db.add(screening)
    await db.commit()
    return screening


async def candidate_counts(db: AsyncSession, screening_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    """screening_id -> (candidates, completed interviews)."""
    if not screening_ids:
        return {}
    rows = (
        await db.execute(
            select(
                Candidate.screening_id,
                func.count(Candidate.id),
                func.count(Interview.id).filter(Interview.status == "completed"),
            )
            .outerjoin(Interview, Interview.id == Candidate.interview_id)
            .where(Candidate.screening_id.in_(screening_ids))
            .group_by(Candidate.screening_id)
        )
    ).all()
    return {sid: (int(total), int(done)) for sid, total, done in rows}


def closed_reason(screening: Screening, candidates_total: int, org: Organization | None = None) -> str | None:
    if org is not None and not org.is_active:
        return "This link is no longer active."
    if screening.status != "open":
        return "This screening is closed and isn't accepting candidates."
    if screening.expires_at is not None and screening.expires_at <= now_utc():
        return "This screening link has expired."
    if screening.max_candidates is not None and candidates_total >= screening.max_candidates:
        return "This screening has reached its candidate limit."
    return None


async def get_public_screening(db: AsyncSession, token: str) -> tuple[Screening, Organization]:
    if not token or len(token) > 64:
        raise NotFound("This link isn't valid.", code="SCREENING_NOT_FOUND")
    row = (
        await db.execute(
            select(Screening, Organization)
            .join(Organization, Organization.id == Screening.org_id)
            .where(Screening.public_token == token)
        )
    ).first()
    if row is None:
        raise NotFound("This link isn't valid.", code="SCREENING_NOT_FOUND")
    return row[0], row[1]


# ---------------------------------------------------------------- candidates


async def start_candidate(
    db: AsyncSession,
    *,
    token: str,
    user_id: uuid.UUID,
    full_name: str,
    email: str,
    phone: str | None,
    resume_document_id: uuid.UUID,
) -> tuple[Candidate, Interview, bool]:
    """Register the candidate and create their screening interview (idempotent per email)."""
    screening, org = await get_public_screening(db, token)
    # Serialize starts for one screening so the candidate limit and the credit check hold.
    screening = (
        await db.execute(select(Screening).where(Screening.id == screening.id).with_for_update())
    ).scalar_one()

    existing = (
        await db.execute(
            select(Candidate).where(Candidate.screening_id == screening.id, Candidate.email == email)
        )
    ).scalar_one_or_none()

    if existing is not None and existing.interview_id is not None:
        interview = await db.get(Interview, existing.interview_id)
        if interview is not None and interview.status != "cancelled":
            if existing.user_id != user_id:
                raise Conflict(
                    "This email has already been used for this screening on another device or browser. "
                    "Open the link on the device where you started.",
                    code="CANDIDATE_OTHER_SESSION",
                )
            if interview.started_at is not None or interview.status not in NOT_STARTED_STATES:
                raise Conflict(
                    "You've already taken this screening. The recruiter will be in touch.",
                    code="CANDIDATE_ALREADY_TAKEN",
                    details={"interview_id": str(interview.id), "status": interview.status},
                )
            await db.commit()
            return existing, interview, False  # resume the same, not yet started interview

    total = (
        await db.execute(select(func.count()).select_from(Candidate).where(Candidate.screening_id == screening.id))
    ).scalar_one()
    reason = closed_reason(screening, total if existing is None else 0, org)
    if reason:
        raise Forbidden(reason, code="SCREENING_CLOSED")

    resume = await get_owned_document(db, user_id, resume_document_id)
    if resume.document_type != "resume":
        raise ValidationFailed("Upload your resume.", code="DOCUMENT_TYPE_MISMATCH")
    if resume.parsing_status != "parsed" or not resume.extracted_data:
        raise ValidationFailed("Your resume hasn't been read successfully yet.", code="RESUME_NOT_PARSED")

    cost = calculate_interview_cost(screening.duration_minutes)
    if await org_balance(db, org.id) < cost:
        raise PaymentRequired(
            "This screening can't accept new candidates right now. Please contact the recruiter.",
            code="ORG_CREDITS_EXHAUSTED",
        )

    # The planner reads the job description from a document the candidate owns, so give
    # the candidate a private copy of the screening's parsed job description.
    job_doc = Document(
        id=uuid.uuid4(),
        user_id=user_id,
        document_type="job_description",
        file_name=None,
        mime_type="text/plain",
        size_bytes=len(screening.jd_text.encode()),
        extracted_text=screening.jd_text,
        extracted_data=screening.jd_extracted,
        parsing_status="parsed",
    )
    db.add(job_doc)

    interview = Interview(
        id=uuid.uuid4(),
        user_id=user_id,
        resume_document_id=resume.id,
        job_description_document_id=job_doc.id,
        job_role=screening.job_role,
        duration_minutes=screening.duration_minutes,
        evaluation_rigor=screening.evaluation_rigor,
        recording_mode="none",
        is_guest=False,
        kind="screening",
        status="created",
    )
    db.add(interview)
    await db.flush()

    now = now_utc()
    if existing is None:
        candidate = Candidate(
            id=uuid.uuid4(),
            screening_id=screening.id,
            user_id=user_id,
            interview_id=interview.id,
            full_name=full_name,
            email=email,
            phone=phone,
            consent_at=now,
            decision="pending",
        )
        db.add(candidate)
    else:
        candidate = existing
        candidate.user_id = user_id
        candidate.interview_id = interview.id
        candidate.full_name = full_name
        candidate.phone = phone
        candidate.consent_at = now
    await db.commit()
    return candidate, interview, True


async def candidate_rows(db: AsyncSession, screening_id: uuid.UUID) -> list[tuple[Candidate, Interview | None, Report | None]]:
    rows = (
        await db.execute(
            select(Candidate, Interview, Report)
            .outerjoin(Interview, Interview.id == Candidate.interview_id)
            .outerjoin(Report, Report.interview_id == Candidate.interview_id)
            .where(Candidate.screening_id == screening_id)
            .order_by(Candidate.created_at.desc())
        )
    ).all()
    return [(c, i, r) for c, i, r in rows]


async def is_candidate_profile(db: AsyncSession, user_id: uuid.UUID) -> bool:
    return (
        await db.execute(select(Candidate.id).where(Candidate.user_id == user_id).limit(1))
    ).first() is not None


def expiry_ok(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value
