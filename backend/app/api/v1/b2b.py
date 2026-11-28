"""B2B screening links.

Three audiences, one router (all under /api/v1/b2b, all 404 while B2B_ENABLED is off):
* admins: create organizations, add HR members, add credits;
* HR members (verified email listed in org_members): create screenings, review candidates;
* candidates: read a public screening by its token and start their interview.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select

from app.api.deps import DB, AdminUser, CurrentUser, Providers, SettingsDep, _is_email_verified
from app.api.v1.interviews import _score_to_label
from app.core.errors import Forbidden, NotFound
from app.core.rate_limit import rate_limiter
from app.core.security import AuthenticatedUser
from app.models import Candidate, Interview, OrgCreditGrant, Organization, OrgMember, Report, Screening
from app.schemas.b2b import (
    B2BMeOut,
    CandidateReportOut,
    CandidateRow,
    CandidateStartIn,
    CandidateStartOut,
    CandidateUpdate,
    MyOrgOut,
    OrgCreateIn,
    OrgCreditIn,
    OrgMemberIn,
    OrgMemberOut,
    OrgOut,
    PublicScreeningOut,
    ScreeningCreate,
    ScreeningDetail,
    ScreeningOut,
    ScreeningUpdate,
    TranscriptTurn,
)
from app.schemas.report import ReportOut
from app.services import b2b_service, interview_service
from app.services.billing_service import calculate_interview_cost


def require_b2b(settings: SettingsDep) -> None:
    if not settings.b2b_enabled:
        raise NotFound()


router = APIRouter(prefix="/b2b", tags=["b2b"], dependencies=[Depends(require_b2b)])


def _email_of(user: AuthenticatedUser) -> str:
    claims = user.claims if isinstance(user.claims, dict) else {}
    return (user.email or str(claims.get("email") or "")).strip().lower()


async def require_hr(user: CurrentUser) -> AuthenticatedUser:
    """A signed-up user with a verified email. Org membership is checked per request."""
    claims = user.claims if isinstance(user.claims, dict) else {}
    if user.is_anonymous or not _email_of(user) or not _is_email_verified(claims):
        raise Forbidden("Sign in with your verified work email to use the hiring dashboard.", code="HR_SIGNIN")
    return user


HRUser = Annotated[AuthenticatedUser, Depends(require_hr)]


# ---------------------------------------------------------------- helpers


def _candidate_row(c: Candidate, i: Interview | None, r: Report | None) -> CandidateRow:
    score = r.overall_score if r is not None and r.report_status == "completed" else None
    return CandidateRow(
        id=c.id,
        full_name=c.full_name,
        email=c.email,
        phone=c.phone,
        decision=c.decision,
        hr_note=c.hr_note,
        created_at=c.created_at,
        interview_id=c.interview_id,
        interview_status=i.status if i is not None else None,
        report_status=r.report_status if r is not None else None,
        overall_score=score,
        overall_label=_score_to_label(score),
        started_at=i.started_at if i is not None else None,
        completed_at=i.completed_at if i is not None else None,
    )


def _screening_out(s: Screening, org_name: str, counts: tuple[int, int] = (0, 0)) -> ScreeningOut:
    return ScreeningOut(
        id=s.id,
        org_id=s.org_id,
        org_name=org_name,
        title=s.title,
        job_role=s.job_role,
        duration_minutes=s.duration_minutes,
        evaluation_rigor=s.evaluation_rigor,
        public_token=s.public_token,
        status=s.status,
        expires_at=s.expires_at,
        max_candidates=s.max_candidates,
        created_at=s.created_at,
        credits_per_candidate=calculate_interview_cost(s.duration_minutes),
        candidates_total=counts[0],
        candidates_completed=counts[1],
    )


async def _org_out(db, org: Organization) -> OrgOut:
    members = (
        await db.execute(select(OrgMember).where(OrgMember.org_id == org.id).order_by(OrgMember.created_at))
    ).scalars()
    granted, used = await b2b_service.org_credit_totals(db, org.id)
    screenings = (
        await db.execute(select(func.count()).select_from(Screening).where(Screening.org_id == org.id))
    ).scalar_one()
    candidates = (
        await db.execute(
            select(func.count())
            .select_from(Candidate)
            .join(Screening, Screening.id == Candidate.screening_id)
            .where(Screening.org_id == org.id)
        )
    ).scalar_one()
    return OrgOut(
        id=org.id,
        name=org.name,
        is_active=org.is_active,
        created_at=org.created_at,
        members=[OrgMemberOut(email=m.email, role=m.role) for m in members],
        credits_granted=granted,
        credits_used=used,
        balance=granted - used,
        screenings=int(screenings),
        candidates=int(candidates),
    )


# ---------------------------------------------------------------- admin


@router.get("/admin/orgs", response_model=list[OrgOut])
async def admin_list_orgs(_: AdminUser, db: DB) -> list[OrgOut]:
    orgs = (await db.execute(select(Organization).order_by(Organization.created_at.desc()))).scalars().all()
    return [await _org_out(db, o) for o in orgs]


@router.post("/admin/orgs", response_model=OrgOut, status_code=201)
async def admin_create_org(body: OrgCreateIn, _: AdminUser, db: DB) -> OrgOut:
    org = Organization(id=uuid.uuid4(), name=body.name, is_active=True)
    db.add(org)
    await db.flush()
    db.add(OrgMember(id=uuid.uuid4(), org_id=org.id, email=body.owner_email, role="owner"))
    await db.commit()
    return await _org_out(db, org)


@router.post("/admin/orgs/{org_id}/members", response_model=OrgOut)
async def admin_add_member(org_id: uuid.UUID, body: OrgMemberIn, _: AdminUser, db: DB) -> OrgOut:
    org = await db.get(Organization, org_id)
    if org is None:
        raise NotFound("Organization not found.", code="ORG_NOT_FOUND")
    existing = (
        await db.execute(select(OrgMember).where(OrgMember.org_id == org.id, OrgMember.email == body.email))
    ).scalar_one_or_none()
    if existing is None:
        db.add(OrgMember(id=uuid.uuid4(), org_id=org.id, email=body.email, role=body.role))
    else:
        existing.role = body.role
    await db.commit()
    return await _org_out(db, org)


@router.delete("/admin/orgs/{org_id}/members/{email}", response_model=OrgOut)
async def admin_remove_member(org_id: uuid.UUID, email: str, _: AdminUser, db: DB) -> OrgOut:
    org = await db.get(Organization, org_id)
    if org is None:
        raise NotFound("Organization not found.", code="ORG_NOT_FOUND")
    member = (
        await db.execute(
            select(OrgMember).where(OrgMember.org_id == org.id, OrgMember.email == email.strip().lower())
        )
    ).scalar_one_or_none()
    if member is not None:
        await db.delete(member)
        await db.commit()
    return await _org_out(db, org)


@router.post("/admin/orgs/{org_id}/credits", response_model=OrgOut)
async def admin_add_credits(org_id: uuid.UUID, body: OrgCreditIn, admin: AdminUser, db: DB) -> OrgOut:
    org = await db.get(Organization, org_id)
    if org is None:
        raise NotFound("Organization not found.", code="ORG_NOT_FOUND")
    db.add(
        OrgCreditGrant(id=uuid.uuid4(), org_id=org.id, credits=body.credits, note=body.note, created_by=admin.id)
    )
    await db.commit()
    return await _org_out(db, org)


@router.post("/admin/orgs/{org_id}/active", response_model=OrgOut)
async def admin_set_active(org_id: uuid.UUID, active: bool, _: AdminUser, db: DB) -> OrgOut:
    org = await db.get(Organization, org_id)
    if org is None:
        raise NotFound("Organization not found.", code="ORG_NOT_FOUND")
    org.is_active = active
    await db.commit()
    return await _org_out(db, org)


# ---------------------------------------------------------------- HR


@router.get("/me", response_model=B2BMeOut)
async def hr_me(user: HRUser, db: DB) -> B2BMeOut:
    email = _email_of(user)
    orgs = await b2b_service.member_orgs(db, email)
    return B2BMeOut(
        email=email,
        orgs=[
            MyOrgOut(id=o.id, name=o.name, role=m.role, balance=await b2b_service.org_balance(db, o.id))
            for o, m in orgs
        ],
    )


@router.get("/screenings", response_model=list[ScreeningOut])
async def hr_list_screenings(user: HRUser, db: DB) -> list[ScreeningOut]:
    orgs = await b2b_service.member_orgs(db, _email_of(user))
    names = {o.id: o.name for o, _ in orgs}
    if not names:
        return []
    screenings = (
        await db.execute(
            select(Screening).where(Screening.org_id.in_(list(names))).order_by(Screening.created_at.desc())
        )
    ).scalars().all()
    counts = await b2b_service.candidate_counts(db, [s.id for s in screenings])
    return [_screening_out(s, names[s.org_id], counts.get(s.id, (0, 0))) for s in screenings]


@router.post("/screenings", response_model=ScreeningOut, status_code=201)
async def hr_create_screening(body: ScreeningCreate, user: HRUser, db: DB) -> ScreeningOut:
    org = await b2b_service.require_member(db, _email_of(user), body.org_id)
    screening = await b2b_service.create_screening(
        db,
        org=org,
        created_by=user.id,
        title=body.title,
        job_role=body.job_role,
        job_description_document_id=body.job_description_document_id,
        duration_minutes=body.duration_minutes,
        evaluation_rigor=body.evaluation_rigor,
        expires_at=body.expires_at,
        max_candidates=body.max_candidates,
    )
    return _screening_out(screening, org.name)


@router.get("/screenings/{screening_id}", response_model=ScreeningDetail)
async def hr_get_screening(screening_id: uuid.UUID, user: HRUser, db: DB) -> ScreeningDetail:
    screening = await b2b_service.get_member_screening(db, _email_of(user), screening_id)
    org = await db.get(Organization, screening.org_id)
    rows = await b2b_service.candidate_rows(db, screening.id)
    completed = sum(1 for _, i, _ in rows if i is not None and i.status == "completed")
    base = _screening_out(screening, org.name if org else "", (len(rows), completed)).model_dump()
    return ScreeningDetail(**base, candidates=[_candidate_row(c, i, r) for c, i, r in rows])


@router.patch("/screenings/{screening_id}", response_model=ScreeningOut)
async def hr_update_screening(
    screening_id: uuid.UUID, body: ScreeningUpdate, user: HRUser, db: DB
) -> ScreeningOut:
    screening = await b2b_service.get_member_screening(db, _email_of(user), screening_id)
    if body.title is not None:
        screening.title = " ".join(body.title.split())
    if body.status is not None:
        screening.status = body.status
    if body.clear_expiry:
        screening.expires_at = None
    elif body.expires_at is not None:
        screening.expires_at = b2b_service.expiry_ok(body.expires_at)
    if body.clear_max_candidates:
        screening.max_candidates = None
    elif body.max_candidates is not None:
        screening.max_candidates = body.max_candidates
    await db.commit()
    org = await db.get(Organization, screening.org_id)
    counts = await b2b_service.candidate_counts(db, [screening.id])
    return _screening_out(screening, org.name if org else "", counts.get(screening.id, (0, 0)))


@router.patch("/candidates/{candidate_id}", response_model=CandidateRow)
async def hr_update_candidate(
    candidate_id: uuid.UUID, body: CandidateUpdate, user: HRUser, db: DB
) -> CandidateRow:
    candidate, _ = await b2b_service.get_member_candidate(db, _email_of(user), candidate_id)
    if body.decision is not None:
        candidate.decision = body.decision
    if body.hr_note is not None:
        candidate.hr_note = body.hr_note.strip() or None
    await db.commit()
    interview = await db.get(Interview, candidate.interview_id) if candidate.interview_id else None
    report = (
        (await db.execute(select(Report).where(Report.interview_id == candidate.interview_id))).scalar_one_or_none()
        if candidate.interview_id
        else None
    )
    return _candidate_row(candidate, interview, report)


@router.get("/candidates/{candidate_id}", response_model=CandidateReportOut)
async def hr_candidate_report(candidate_id: uuid.UUID, user: HRUser, db: DB) -> CandidateReportOut:
    candidate, screening = await b2b_service.get_member_candidate(db, _email_of(user), candidate_id)
    interview = await db.get(Interview, candidate.interview_id) if candidate.interview_id else None
    report = None
    transcript: list[TranscriptTurn] = []
    if interview is not None:
        report = (
            await db.execute(select(Report).where(Report.interview_id == interview.id))
        ).scalar_one_or_none()
        transcript = [
            TranscriptTurn(role=str(t.get("speaker") or ""), text=str(t.get("text") or ""))
            for t in await interview_service.build_transcript(db, interview.id)
            if t.get("text")
        ]
    report_out = None
    if report is not None and interview is not None:
        report_out = ReportOut(
            interview_id=interview.id,
            report_status=report.report_status,
            overall_score=report.overall_score,
            overall_label=_score_to_label(report.overall_score),
            highlighted_quote=None,
            locked=False,
            evidence_sufficiency=report.evidence_sufficiency,
            competency_scores=report.competency_scores,
            question_evaluations=report.question_evaluations,
            strengths=report.strengths,
            improvement_areas=report.improvement_areas,
            recommendations=report.recommendations,
            summary=report.summary,
            unevaluated_questions=report.unevaluated_questions,
            job_role=interview.job_role,
            evaluation_rigor=interview.evaluation_rigor,
            duration_minutes=interview.duration_minutes,
            created_at=report.created_at,
            feedback=None,
        )
    return CandidateReportOut(
        candidate=_candidate_row(candidate, interview, report),
        screening_id=screening.id,
        screening_title=screening.title,
        job_role=screening.job_role,
        report=report_out,
        transcript=transcript,
    )


# ---------------------------------------------------------------- candidates (public link)


@router.get("/apply/{token}", response_model=PublicScreeningOut)
async def public_screening(token: str, db: DB) -> PublicScreeningOut:
    rate_limiter.check(f"b2b_view:{token}", 120)
    screening, org = await b2b_service.get_public_screening(db, token)
    counts = await b2b_service.candidate_counts(db, [screening.id])
    reason = b2b_service.closed_reason(screening, counts.get(screening.id, (0, 0))[0], org)
    return PublicScreeningOut(
        org_name=org.name,
        title=screening.title,
        job_role=screening.job_role,
        duration_minutes=screening.duration_minutes,
        is_open=reason is None,
        closed_reason=reason,
    )


@router.post("/apply/{token}/start", response_model=CandidateStartOut, status_code=201)
async def candidate_start(
    token: str,
    body: CandidateStartIn,
    user: CurrentUser,
    db: DB,
    settings: SettingsDep,
    providers: Providers,
    response: Response,
) -> CandidateStartOut:
    if not providers.live.is_configured() or not providers.text.is_configured():
        from app.providers.base import not_configured

        raise not_configured("The AI provider", "GEMINI_API_KEY")
    rate_limiter.check(f"b2b_start:{token}", settings.b2b_candidate_starts_per_minute)
    rate_limiter.check(f"b2b_start_user:{user.id}", 5)
    candidate, interview, created = await b2b_service.start_candidate(
        db,
        token=token,
        user_id=user.id,
        full_name=body.full_name,
        email=body.email,
        phone=body.phone,
        resume_document_id=body.resume_document_id,
    )
    if not created:
        response.status_code = 200
    return CandidateStartOut(candidate_id=candidate.id, interview_id=interview.id, interview_status=interview.status)
