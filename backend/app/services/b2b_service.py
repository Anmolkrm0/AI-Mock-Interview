"""B2B screening links: organizations, HR access, org credits and candidate interviews.

Design rules (so the practice app is unaffected):
* A screening interview is an ordinary ``Interview`` row with ``kind='screening'``, owned
  by the candidate's own (usually anonymous) session. The existing planner, live
  interviewer, evaluation worker and report pipeline run on it unchanged.
* Screening interviews never touch the personal credit ledger. The organization's
  balance is ``granted - used``, where "used" counts screening interviews that started
  (or were created in the last two hours and may still start). An interview that is
  cancelled, or never starts, stops counting on its own, so no refund job is needed.
* HR access is by verified email listed in ``org_members``. A signed-up HR user can
  create their own company (self-serve) and buy credit packs for it.
* Invites are personal links (``/apply/<screening token>?i=<invite token>``) that carry
  the candidate's name and email and an optional deadline.
"""

from __future__ import annotations

import logging
import secrets
from urllib.parse import quote
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import Conflict, Forbidden, NotFound, PaymentRequired, ValidationFailed
from app.models import (
    Candidate,
    Document,
    Interview,
    OrgCreditGrant,
    Organization,
    OrgMember,
    PaymentOrder,
    Report,
    Screening,
    ScreeningInvite,
)
from app.services import email_service
from app.services.auth_service import get_owned_document
from app.services.billing_service import calculate_interview_cost

logger = logging.getLogger(__name__)

# Company credit packs. Prices include all taxes. Codes start with "org_" so they can
# never be bought through the personal /billing/orders endpoint.
ORG_PACKAGES: list[dict[str, Any]] = [
    {"code": "org_25", "name": "Team 25", "credits": 25, "price_inr": 1999, "description": "25 credits · ₹80 per credit"},
    {"code": "org_100", "name": "Team 100", "credits": 100, "price_inr": 6999, "description": "100 credits · ₹70 per credit", "popular": True},
    {"code": "org_300", "name": "Team 300", "credits": 300, "price_inr": 17999, "description": "300 credits · ₹60 per credit"},
]
for _p in ORG_PACKAGES:
    _p["amount_paise"] = _p["price_inr"] * 100
    _p.setdefault("popular", False)
ORG_PACKAGE_BY_CODE = {p["code"]: p for p in ORG_PACKAGES}

MAX_OWNED_ORGS = 3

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
    invite_token: str | None = None,
) -> tuple[Candidate, Interview, bool]:
    """Register the candidate and create their screening interview (idempotent per email)."""
    screening, org = await get_public_screening(db, token)
    # Serialize starts for one screening so the candidate limit and the credit check hold.
    screening = (
        await db.execute(select(Screening).where(Screening.id == screening.id).with_for_update())
    ).scalar_one()

    invite = await get_invite_for_screening(db, screening, invite_token)
    if invite_token and invite is None:
        raise NotFound("This invitation link isn't valid.", code="INVITE_NOT_FOUND")
    if invite is not None:
        # The invite decides who this is; a personal link can't be reused for someone else.
        email = invite.email
    else:
        invite = (
            await db.execute(
                select(ScreeningInvite).where(
                    ScreeningInvite.screening_id == screening.id, ScreeningInvite.email == email
                )
            )
        ).scalar_one_or_none()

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
    if invite is not None and invite_expired(invite):
        raise Forbidden(
            "The deadline for this interview has passed. Please contact the recruiter.", code="INVITE_EXPIRED"
        )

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
    if invite is not None:
        await db.flush()
        invite.candidate_id = candidate.id
        invite.opened_at = invite.opened_at or now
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


# ---------------------------------------------------------------- self-serve companies


async def create_self_serve_org(
    db: AsyncSession, *, user_id: uuid.UUID, email: str, name: str, settings: Settings
) -> Organization:
    owned = (
        await db.execute(
            select(func.count()).select_from(OrgMember).where(OrgMember.email == email, OrgMember.role == "owner")
        )
    ).scalar_one()
    if owned >= MAX_OWNED_ORGS:
        raise Conflict(
            f"You can own up to {MAX_OWNED_ORGS} companies. Contact us if you need more.", code="ORG_LIMIT"
        )
    org = Organization(id=uuid.uuid4(), name=name, is_active=True, billing_email=email)
    db.add(org)
    await db.flush()
    db.add(OrgMember(id=uuid.uuid4(), org_id=org.id, email=email, role="owner"))
    if settings.b2b_trial_credits > 0:
        had_trial = (
            await db.execute(
                select(OrgCreditGrant.id)
                .where(OrgCreditGrant.source == "trial", OrgCreditGrant.created_by == user_id)
                .limit(1)
            )
        ).first()
        if had_trial is None:
            db.add(
                OrgCreditGrant(
                    id=uuid.uuid4(),
                    org_id=org.id,
                    credits=settings.b2b_trial_credits,
                    source="trial",
                    note="Free trial credits",
                    created_by=user_id,
                )
            )
    await db.commit()
    return org


async def require_owner(db: AsyncSession, email: str, org_id: uuid.UUID) -> Organization:
    org = await require_member(db, email, org_id)
    role = (
        await db.execute(select(OrgMember.role).where(OrgMember.org_id == org_id, OrgMember.email == email))
    ).scalar_one()
    if role != "owner":
        raise Forbidden("Only the company owner can change this.", code="OWNER_ONLY")
    return org


async def clear_low_credit_flag(db: AsyncSession, org_id: uuid.UUID) -> None:
    org = await db.get(Organization, org_id)
    if org is not None:
        org.low_credit_notified_at = None


def invoice_number(order: PaymentOrder) -> str:
    when = order.paid_at or order.created_at
    return f"MI-{when:%Y%m}-{order.cf_order_id.removeprefix('order_')[:8].upper()}"


def tax_breakdown(amount_paise: int, seller_gstin: str, buyer_gstin: str | None) -> dict[str, Any]:
    """Split a tax-inclusive price into taxable value and GST (18%)."""
    if not seller_gstin:
        return {"gst_registered": False, "taxable_paise": amount_paise, "lines": []}
    taxable = round(amount_paise / 1.18)
    tax = amount_paise - taxable
    same_state = bool(buyer_gstin) and buyer_gstin[:2] == seller_gstin[:2]
    if same_state:
        half = tax // 2
        lines = [{"label": "CGST 9%", "paise": half}, {"label": "SGST 9%", "paise": tax - half}]
    else:
        lines = [{"label": "IGST 18%", "paise": tax}]
    return {"gst_registered": True, "taxable_paise": taxable, "lines": lines}


async def maybe_notify_low_credit(db: AsyncSession, settings: Settings, org_id: uuid.UUID) -> bool:
    """Email the company owners once when the balance drops to the threshold."""
    org = await db.get(Organization, org_id)
    if org is None or org.low_credit_notified_at is not None:
        return False
    balance = await org_balance(db, org_id)
    if balance > settings.b2b_low_credit_threshold:
        return False
    owners = (
        await db.execute(select(OrgMember.email).where(OrgMember.org_id == org_id, OrgMember.role == "owner"))
    ).scalars().all()
    recipients = set(owners) | ({org.billing_email} if org.billing_email else set())
    subject, body = email_service.low_credit_email(
        org_name=org.name, balance=balance, billing_link=f"{settings.frontend_url.rstrip('/')}/hire/billing?org={org.id}"
    )
    sent_any = False
    for to in sorted(recipients):
        result = await email_service.send_email(settings, to_email=to, to_name=None, subject=subject, html_body=body)
        sent_any = sent_any or result == "sent"
    if sent_any:
        org.low_credit_notified_at = now_utc()
        await db.commit()
    return sent_any


# ---------------------------------------------------------------- invites


def invite_link(settings: Settings, screening: Screening, invite: ScreeningInvite) -> str:
    return f"{settings.frontend_url.rstrip('/')}/apply/{screening.public_token}?i={invite.token}"


def invite_expired(invite: ScreeningInvite) -> bool:
    return invite.expires_at is not None and expiry_ok(invite.expires_at) <= now_utc()


async def create_invites(
    db: AsyncSession,
    *,
    screening: Screening,
    invited_by: uuid.UUID,
    people: list[tuple[str, str]],
    expires_at: datetime | None,
) -> tuple[list[ScreeningInvite], list[str]]:
    """Create invites; returns (created, skipped emails that were already invited or applied)."""
    expires_at = expiry_ok(expires_at)
    if expires_at is not None and expires_at <= now_utc():
        raise ValidationFailed("The deadline must be in the future.", code="EXPIRY_IN_PAST")
    emails = [e for _, e in people]
    taken = set(
        (
            await db.execute(
                select(ScreeningInvite.email).where(
                    ScreeningInvite.screening_id == screening.id, ScreeningInvite.email.in_(emails)
                )
            )
        ).scalars()
    ) | set(
        (
            await db.execute(
                select(Candidate.email).where(Candidate.screening_id == screening.id, Candidate.email.in_(emails))
            )
        ).scalars()
    )
    created: list[ScreeningInvite] = []
    skipped: list[str] = []
    seen: set[str] = set()
    for name, email in people:
        if email in taken or email in seen:
            skipped.append(email)
            continue
        seen.add(email)
        invite = ScreeningInvite(
            id=uuid.uuid4(),
            screening_id=screening.id,
            invited_by=invited_by,
            full_name=name,
            email=email,
            token=secrets.token_urlsafe(18),
            expires_at=expires_at,
            email_status="pending",
        )
        db.add(invite)
        created.append(invite)
    await db.commit()
    return created, skipped


def _deadline_text(invite: ScreeningInvite) -> str | None:
    if invite.expires_at is None:
        return None
    # Candidates are mostly in India; show the deadline in IST.
    ist = expiry_ok(invite.expires_at) + timedelta(hours=5, minutes=30)
    return f"{ist:%d %b %Y, %I:%M %p} IST"


async def send_invite_email(
    db: AsyncSession, settings: Settings, invite: ScreeningInvite, *, reminder: bool = False
) -> str:
    screening = await db.get(Screening, invite.screening_id)
    org = await db.get(Organization, screening.org_id) if screening else None
    if screening is None or org is None:
        return "failed"
    subject, body = email_service.invite_email(
        candidate_name=invite.full_name,
        org_name=org.name,
        title=screening.title,
        job_role=screening.job_role,
        duration_minutes=screening.duration_minutes,
        link=invite_link(settings, screening, invite),
        deadline_text=_deadline_text(invite),
        reminder=reminder,
    )
    result = await email_service.send_email(
        settings, to_email=invite.email, to_name=invite.full_name, subject=subject, html_body=body
    )
    now = now_utc()
    if reminder:
        if result == "sent":
            invite.reminders_sent += 1
            invite.last_reminded_at = now
    else:
        invite.email_status = result
        if result == "sent":
            invite.sent_at = now
    await db.commit()
    return result


async def send_pending_invites(db: AsyncSession, settings: Settings, limit: int = 50) -> int:
    if not email_service.is_configured(settings):
        # Mark them so HR sees "share the link yourself" rather than "sending…".
        pending = (
            await db.execute(select(ScreeningInvite).where(ScreeningInvite.email_status == "pending").limit(500))
        ).scalars().all()
        for inv in pending:
            inv.email_status = "not_configured"
        if pending:
            await db.commit()
        return 0
    pending = (
        await db.execute(
            select(ScreeningInvite)
            .where(ScreeningInvite.email_status == "pending")
            .order_by(ScreeningInvite.created_at)
            .limit(limit)
        )
    ).scalars().all()
    sent = 0
    for inv in pending:
        if await send_invite_email(db, settings, inv) == "sent":
            sent += 1
    return sent


async def send_due_reminders(db: AsyncSession, settings: Settings, limit: int = 50) -> int:
    if not email_service.is_configured(settings) or settings.b2b_invite_max_reminders <= 0:
        return 0
    now = now_utc()
    due_before = now - timedelta(hours=settings.b2b_invite_reminder_hours)
    applied = select(Candidate.email).where(Candidate.screening_id == ScreeningInvite.screening_id)
    rows = (
        await db.execute(
            select(ScreeningInvite)
            .join(Screening, Screening.id == ScreeningInvite.screening_id)
            .join(Organization, Organization.id == Screening.org_id)
            .where(
                ScreeningInvite.email_status == "sent",
                ScreeningInvite.candidate_id.is_(None),
                ScreeningInvite.email.not_in(applied),
                ScreeningInvite.reminders_sent < settings.b2b_invite_max_reminders,
                func.coalesce(ScreeningInvite.last_reminded_at, ScreeningInvite.sent_at) <= due_before,
                or_(ScreeningInvite.expires_at.is_(None), ScreeningInvite.expires_at > now),
                Screening.status == "open",
                or_(Screening.expires_at.is_(None), Screening.expires_at > now),
                Organization.is_active.is_(True),
            )
            .order_by(ScreeningInvite.sent_at)
            .limit(limit)
        )
    ).scalars().all()
    sent = 0
    for inv in rows:
        if await send_invite_email(db, settings, inv, reminder=True) == "sent":
            sent += 1
    return sent


async def get_invite_for_screening(
    db: AsyncSession, screening: Screening, invite_token: str | None
) -> ScreeningInvite | None:
    if not invite_token or len(invite_token) > 64:
        return None
    return (
        await db.execute(
            select(ScreeningInvite).where(
                ScreeningInvite.screening_id == screening.id, ScreeningInvite.token == invite_token
            )
        )
    ).scalar_one_or_none()


def invite_status(invite: ScreeningInvite, interview: Interview | None) -> str:
    if interview is not None:
        if interview.status == "completed":
            return "completed"
        if interview.started_at is not None or interview.status not in NOT_STARTED_STATES:
            return "started"
    if invite_expired(invite):
        return "expired"
    if invite.opened_at is not None:
        return "opened"
    return "invited"


async def invite_rows(
    db: AsyncSession, screening_id: uuid.UUID
) -> list[tuple[ScreeningInvite, Interview | None]]:
    rows = (
        await db.execute(
            select(ScreeningInvite, Interview)
            .outerjoin(Candidate, Candidate.id == ScreeningInvite.candidate_id)
            .outerjoin(Interview, Interview.id == Candidate.interview_id)
            .where(ScreeningInvite.screening_id == screening_id)
            .order_by(ScreeningInvite.created_at.desc())
        )
    ).all()
    return [(i, iv) for i, iv in rows]


# ---------------------------------------------------------------- HR welcome emails


def hr_links(settings: Settings, email: str) -> tuple[str, str]:
    base = settings.frontend_url.rstrip("/")
    q = f"?next={quote('/hire', safe='')}&email={quote(email, safe='')}"
    return f"{base}/signup{q}", f"{base}/login{q}"


async def send_hr_welcome(settings: Settings, *, org_name: str, email: str, role: str) -> str:
    """Email a newly added HR member a link to create their account (or sign in)."""
    signup_link, login_link = hr_links(settings, email)
    subject, body = email_service.hr_welcome_email(
        org_name=org_name, role=role, email=email, signup_link=signup_link, login_link=login_link
    )
    return await email_service.send_email(settings, to_email=email, to_name=None, subject=subject, html_body=body)
