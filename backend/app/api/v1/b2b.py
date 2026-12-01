"""B2B screening links.

Three audiences, one router (all under /api/v1/b2b, all 404 while B2B_ENABLED is off):
* admins: create organizations, add HR members, add credits;
* HR members (verified email listed in org_members): create their own company, buy
  credit packs, create screenings, invite candidates, review candidates;
* candidates: read a public screening (or personal invite) and start their interview.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Response
from sqlalchemy import func, select

from app.api.deps import DB, AdminUser, CurrentUser, Providers, SettingsDep, _is_email_verified
from app.api.v1.interviews import _score_to_label
from app.core.errors import Forbidden, NotFound, ValidationFailed
from app.core.rate_limit import rate_limiter
from app.core.security import AuthenticatedUser
from app.db.session import get_sessionmaker
from app.models import (
    Candidate,
    Interview,
    OrgCreditGrant,
    Organization,
    OrgMember,
    PaymentOrder,
    Report,
    Screening,
    ScreeningInvite,
)
from app.schemas.b2b import (
    B2BMeOut,
    CandidateReportOut,
    CandidateRow,
    CandidateStartIn,
    CandidateStartOut,
    CandidateUpdate,
    InviteCreateIn,
    InviteCreateOut,
    InviteOut,
    InvitePrefill,
    InvoiceOut,
    MyOrgOut,
    OrgBillingIn,
    OrgDetailOut,
    OrgOrderCreateIn,
    OrgOrderCreateOut,
    OrgOrderOut,
    OrgPackageOut,
    OrgSignupIn,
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
    TaxLine,
    TranscriptTurn,
)
from app.schemas.report import ReportOut
from app.services import b2b_service, billing_service, email_service, interview_service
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
        decision_emailed=c.decision_emailed,
        decision_emailed_at=c.decision_emailed_at,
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


async def _welcome(db, settings, org: Organization, email: str, role: str) -> OrgOut:
    """Email the HR member their sign-up link and return the org with the result."""
    out = await _org_out(db, org)
    out.welcome_email = await b2b_service.send_hr_welcome(settings, org_name=org.name, email=email, role=role)
    out.welcome_link = b2b_service.hr_links(settings, email)[0]
    return out


@router.post("/admin/orgs", response_model=OrgOut, status_code=201)
async def admin_create_org(body: OrgCreateIn, _: AdminUser, db: DB, settings: SettingsDep) -> OrgOut:
    org = Organization(id=uuid.uuid4(), name=body.name, is_active=True, billing_email=body.owner_email)
    db.add(org)
    await db.flush()
    db.add(OrgMember(id=uuid.uuid4(), org_id=org.id, email=body.owner_email, role="owner"))
    await db.commit()
    return await _welcome(db, settings, org, body.owner_email, "owner")


@router.post("/admin/orgs/{org_id}/members", response_model=OrgOut)
async def admin_add_member(
    org_id: uuid.UUID, body: OrgMemberIn, _: AdminUser, db: DB, settings: SettingsDep
) -> OrgOut:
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
    if existing is not None:
        return await _org_out(db, org)
    return await _welcome(db, settings, org, body.email, body.role)


@router.post("/admin/orgs/{org_id}/members/{email}/welcome", response_model=OrgOut)
async def admin_resend_welcome(
    org_id: uuid.UUID, email: str, _: AdminUser, db: DB, settings: SettingsDep
) -> OrgOut:
    org = await db.get(Organization, org_id)
    if org is None:
        raise NotFound("Organization not found.", code="ORG_NOT_FOUND")
    member = (
        await db.execute(
            select(OrgMember).where(OrgMember.org_id == org.id, OrgMember.email == email.strip().lower())
        )
    ).scalar_one_or_none()
    if member is None:
        raise NotFound("That email isn't a member of this company.", code="MEMBER_NOT_FOUND")
    rate_limiter.check(f"b2b_welcome:{org.id}:{member.email}", 3)
    return await _welcome(db, settings, org, member.email, member.role)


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
    if body.credits > 0:
        org.low_credit_notified_at = None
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
    candidate_id: uuid.UUID, body: CandidateUpdate, user: HRUser, db: DB, settings: SettingsDep
) -> CandidateRow:
    hr_email = _email_of(user)
    candidate, screening = await b2b_service.get_member_candidate(db, hr_email, candidate_id)
    if body.decision is not None:
        candidate.decision = body.decision
    if body.hr_note is not None:
        candidate.hr_note = body.hr_note.strip() or None
    await db.commit()
    email_result: str | None = None
    if body.notify and candidate.decision in ("shortlisted", "rejected", "saved"):
        if candidate.decision_emailed == candidate.decision:
            email_result = "already_sent"
        else:
            rate_limiter.check(f"b2b_decision_email:{candidate.id}", 5)
            org = await db.get(Organization, screening.org_id)
            subject, html_body = email_service.decision_email(
                decision=candidate.decision,
                candidate_name=candidate.full_name,
                org_name=org.name if org else "the hiring team",
                job_role=screening.job_role,
            )
            # Replies go to the HR person who made the decision.
            email_result = await email_service.send_email(
                settings,
                to_email=candidate.email,
                to_name=candidate.full_name,
                subject=subject,
                html_body=html_body,
                reply_to=hr_email,
            )
            if email_result == "sent":
                candidate.decision_emailed = candidate.decision
                candidate.decision_emailed_at = b2b_service.now_utc()
                await db.commit()
    interview = await db.get(Interview, candidate.interview_id) if candidate.interview_id else None
    report = (
        (await db.execute(select(Report).where(Report.interview_id == candidate.interview_id))).scalar_one_or_none()
        if candidate.interview_id
        else None
    )
    row = _candidate_row(candidate, interview, report)
    row.decision_email = email_result
    return row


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
async def public_screening(token: str, db: DB, i: str | None = None) -> PublicScreeningOut:
    rate_limiter.check(f"b2b_view:{token}", 120)
    screening, org = await b2b_service.get_public_screening(db, token)
    counts = await b2b_service.candidate_counts(db, [screening.id])
    reason = b2b_service.closed_reason(screening, counts.get(screening.id, (0, 0))[0], org)
    prefill = None
    invite = await b2b_service.get_invite_for_screening(db, screening, i)
    if invite is not None:
        if invite.opened_at is None:
            invite.opened_at = b2b_service.now_utc()
            await db.commit()
        prefill = InvitePrefill(
            full_name=invite.full_name,
            email=invite.email,
            expires_at=invite.expires_at,
            expired=b2b_service.invite_expired(invite),
        )
    return PublicScreeningOut(
        org_name=org.name,
        title=screening.title,
        job_role=screening.job_role,
        duration_minutes=screening.duration_minutes,
        is_open=reason is None,
        closed_reason=reason,
        invite=prefill,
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
    background: BackgroundTasks,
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
        invite_token=body.invite_token,
    )
    if not created:
        response.status_code = 200
    else:
        screening = await db.get(Screening, candidate.screening_id)
        if screening is not None:
            background.add_task(_notify_low_credit, settings, screening.org_id)
    return CandidateStartOut(candidate_id=candidate.id, interview_id=interview.id, interview_status=interview.status)


async def _notify_low_credit(settings, org_id: uuid.UUID) -> None:
    try:
        async with get_sessionmaker()() as db:
            await b2b_service.maybe_notify_low_credit(db, settings, org_id)
    except Exception:  # pragma: no cover - a notice must never break a candidate start
        import logging

        logging.getLogger(__name__).exception("low_credit_notice_failed")


async def _send_pending_invites(settings) -> None:
    try:
        async with get_sessionmaker()() as db:
            await b2b_service.send_pending_invites(db, settings)
    except Exception:  # pragma: no cover
        import logging

        logging.getLogger(__name__).exception("invite_send_failed")


# ---------------------------------------------------------------- self-serve companies


async def _org_detail(db, org: Organization, role: str, settings) -> OrgDetailOut:
    granted, used = await b2b_service.org_credit_totals(db, org.id)
    return OrgDetailOut(
        id=org.id,
        name=org.name,
        role=role,
        balance=granted - used,
        credits_granted=granted,
        credits_used=used,
        legal_name=org.legal_name,
        gstin=org.gstin,
        billing_address=org.billing_address,
        billing_email=org.billing_email,
        payments_enabled=settings.payments_enabled,
        email_enabled=email_service.is_configured(settings),
    )


async def _role(db, org_id: uuid.UUID, email: str) -> str:
    return (
        await db.execute(select(OrgMember.role).where(OrgMember.org_id == org_id, OrgMember.email == email))
    ).scalar_one()


@router.post("/orgs", response_model=OrgDetailOut, status_code=201)
async def hr_create_org(body: OrgSignupIn, user: HRUser, db: DB, settings: SettingsDep) -> OrgDetailOut:
    rate_limiter.check(f"b2b_org_create:{user.id}", 3)
    org = await b2b_service.create_self_serve_org(
        db, user_id=user.id, email=_email_of(user), name=body.name, settings=settings
    )
    return await _org_detail(db, org, "owner", settings)


@router.get("/orgs/{org_id}", response_model=OrgDetailOut)
async def hr_get_org(org_id: uuid.UUID, user: HRUser, db: DB, settings: SettingsDep) -> OrgDetailOut:
    email = _email_of(user)
    org = await b2b_service.require_member(db, email, org_id)
    return await _org_detail(db, org, await _role(db, org_id, email), settings)


@router.patch("/orgs/{org_id}", response_model=OrgDetailOut)
async def hr_update_org(
    org_id: uuid.UUID, body: OrgBillingIn, user: HRUser, db: DB, settings: SettingsDep
) -> OrgDetailOut:
    email = _email_of(user)
    org = await b2b_service.require_owner(db, email, org_id)
    if body.name is not None:
        org.name = body.name
    if body.legal_name is not None:
        org.legal_name = body.legal_name or None
    if body.gstin is not None:
        org.gstin = body.gstin or None
    if body.billing_address is not None:
        org.billing_address = body.billing_address.strip() or None
    if body.billing_email is not None:
        org.billing_email = body.billing_email or None
    await db.commit()
    return await _org_detail(db, org, "owner", settings)


@router.get("/packages", response_model=list[OrgPackageOut])
async def hr_packages(_: HRUser) -> list[OrgPackageOut]:
    return [OrgPackageOut(**{k: p[k] for k in OrgPackageOut.model_fields if k in p}) for p in b2b_service.ORG_PACKAGES]


def _order_out(o: PaymentOrder) -> OrgOrderOut:
    return OrgOrderOut(
        order_id=o.cf_order_id,
        package_code=o.package_code,
        credits=o.credits,
        amount_inr=o.amount_paise / 100,
        status=o.status,
        created_at=o.created_at,
        paid_at=o.paid_at if o.status == "paid" else None,
        invoice_number=b2b_service.invoice_number(o) if o.status == "paid" else None,
    )


@router.post("/orgs/{org_id}/orders", response_model=OrgOrderCreateOut, status_code=201)
async def hr_create_order(
    org_id: uuid.UUID, body: OrgOrderCreateIn, user: HRUser, db: DB, settings: SettingsDep
) -> OrgOrderCreateOut:
    org = await b2b_service.require_member(db, _email_of(user), org_id)
    if not settings.payments_enabled:
        raise Forbidden("Online payments aren't switched on yet. Contact us to add credits.", code="PAYMENTS_DISABLED")
    pkg = b2b_service.ORG_PACKAGE_BY_CODE.get(body.package_code)
    if pkg is None:
        raise ValidationFailed("Unknown credit pack.", code="UNKNOWN_PACKAGE")
    rate_limiter.check(f"b2b_order:{user.id}", 10)
    order_id = f"order_{uuid.uuid4().hex[:16]}"
    cf = await billing_service.create_cashfree_order(
        settings,
        order_id=order_id,
        amount_inr=pkg["price_inr"],
        customer_id=str(user.id),
        customer_email=org.billing_email or _email_of(user),
        return_url=f"{settings.frontend_url.rstrip('/')}/hire/billing/return?org={org.id}&order_id={order_id}",
        notify_url=f"{settings.backend_url.rstrip('/')}/api/v1/billing/cashfree/webhook",
    )
    db.add(
        PaymentOrder(
            id=uuid.uuid4(),
            user_id=user.id,
            org_id=org.id,
            package_code=pkg["code"],
            credits=pkg["credits"],
            amount_paise=pkg["amount_paise"],
            currency="INR",
            cf_order_id=order_id,
            status="created",
        )
    )
    await db.commit()
    return OrgOrderCreateOut(
        order_id=order_id, payment_session_id=str(cf.get("payment_session_id", "")), mode=settings.cashfree_env
    )


async def _org_order(db, org_id: uuid.UUID, order_id: str) -> PaymentOrder:
    order = (
        await db.execute(
            select(PaymentOrder).where(PaymentOrder.org_id == org_id, PaymentOrder.cf_order_id == order_id)
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFound("Order not found.", code="ORDER_NOT_FOUND")
    return order


@router.post("/orgs/{org_id}/orders/{order_id}/confirm", response_model=OrgOrderOut)
async def hr_confirm_order(
    org_id: uuid.UUID, order_id: str, user: HRUser, db: DB, settings: SettingsDep
) -> OrgOrderOut:
    await b2b_service.require_member(db, _email_of(user), org_id)
    order = await _org_order(db, org_id, order_id)
    if order.status != "paid":
        cf = await billing_service.get_cashfree_order(settings, order_id=order_id)
        status = str(cf.get("order_status", "")).upper()
        if abs(float(cf.get("order_amount", 0)) - order.amount_paise / 100) > 0.01:
            raise ValidationFailed("The paid amount doesn't match this pack.", code="PAYMENT_AMOUNT_MISMATCH")
        if status == "PAID":
            await billing_service.credit_paid_order(db, order=order)
        elif status in ("FAILED", "EXPIRED"):
            order.status = status.lower()
            await db.commit()
    await db.refresh(order)
    return _order_out(order)


@router.get("/orgs/{org_id}/orders", response_model=list[OrgOrderOut])
async def hr_list_orders(org_id: uuid.UUID, user: HRUser, db: DB) -> list[OrgOrderOut]:
    await b2b_service.require_member(db, _email_of(user), org_id)
    orders = (
        await db.execute(
            select(PaymentOrder)
            .where(PaymentOrder.org_id == org_id, PaymentOrder.status.in_(("paid", "created")))
            .order_by(PaymentOrder.created_at.desc())
            .limit(100)
        )
    ).scalars().all()
    return [_order_out(o) for o in orders]


@router.get("/orgs/{org_id}/orders/{order_id}/invoice", response_model=InvoiceOut)
async def hr_invoice(org_id: uuid.UUID, order_id: str, user: HRUser, db: DB, settings: SettingsDep) -> InvoiceOut:
    org = await b2b_service.require_member(db, _email_of(user), org_id)
    order = await _org_order(db, org_id, order_id)
    if order.status != "paid" or order.paid_at is None:
        raise NotFound("An invoice is available once the payment is complete.", code="INVOICE_NOT_READY")
    tax = b2b_service.tax_breakdown(order.amount_paise, settings.seller_gstin, org.gstin)
    pkg = b2b_service.ORG_PACKAGE_BY_CODE.get(order.package_code, {"name": order.package_code})
    return InvoiceOut(
        invoice_number=b2b_service.invoice_number(order),
        order_id=order.cf_order_id,
        paid_at=order.paid_at,
        seller_name=settings.seller_name or "Mock Interview",
        seller_address=settings.seller_address,
        seller_gstin=settings.seller_gstin or None,
        buyer_name=org.legal_name or org.name,
        buyer_address=org.billing_address,
        buyer_gstin=org.gstin,
        buyer_email=org.billing_email,
        description=f"AI interview credits: {pkg['name']} ({order.credits} credits)",
        credits=order.credits,
        total_inr=order.amount_paise / 100,
        taxable_inr=tax["taxable_paise"] / 100,
        tax_lines=[TaxLine(label=line["label"], amount_inr=line["paise"] / 100) for line in tax["lines"]],
        gst_registered=tax["gst_registered"],
    )


# ---------------------------------------------------------------- invites


def _invite_out(settings, screening: Screening, inv: ScreeningInvite, interview: Interview | None) -> InviteOut:
    return InviteOut(
        id=inv.id,
        full_name=inv.full_name,
        email=inv.email,
        status=b2b_service.invite_status(inv, interview),
        email_status=inv.email_status,
        link=b2b_service.invite_link(settings, screening, inv),
        expires_at=inv.expires_at,
        sent_at=inv.sent_at,
        opened_at=inv.opened_at,
        reminders_sent=inv.reminders_sent,
        candidate_id=inv.candidate_id,
        created_at=inv.created_at,
    )


@router.get("/screenings/{screening_id}/invites", response_model=list[InviteOut])
async def hr_list_invites(screening_id: uuid.UUID, user: HRUser, db: DB, settings: SettingsDep) -> list[InviteOut]:
    screening = await b2b_service.get_member_screening(db, _email_of(user), screening_id)
    return [_invite_out(settings, screening, i, iv) for i, iv in await b2b_service.invite_rows(db, screening.id)]


@router.post("/screenings/{screening_id}/invites", response_model=InviteCreateOut, status_code=201)
async def hr_create_invites(
    screening_id: uuid.UUID,
    body: InviteCreateIn,
    user: HRUser,
    db: DB,
    settings: SettingsDep,
    background: BackgroundTasks,
) -> InviteCreateOut:
    screening = await b2b_service.get_member_screening(db, _email_of(user), screening_id)
    if len(body.people) > settings.b2b_max_invites_per_request:
        raise ValidationFailed(
            f"Invite up to {settings.b2b_max_invites_per_request} people at a time.", code="TOO_MANY_INVITES"
        )
    if screening.status != "open":
        raise Forbidden("Reopen this screening before inviting candidates.", code="SCREENING_CLOSED")
    rate_limiter.check(f"b2b_invite:{user.id}", 20)
    created, skipped = await b2b_service.create_invites(
        db,
        screening=screening,
        invited_by=user.id,
        people=[(p.full_name, p.email) for p in body.people],
        expires_at=body.expires_at,
    )
    if created:
        background.add_task(_send_pending_invites, settings)
    return InviteCreateOut(
        created=len(created),
        skipped=skipped,
        email_enabled=email_service.is_configured(settings),
        invites=[_invite_out(settings, screening, i, None) for i in created],
    )


async def _member_invite(db, email: str, invite_id: uuid.UUID) -> tuple[ScreeningInvite, Screening]:
    invite = await db.get(ScreeningInvite, invite_id)
    if invite is None:
        raise NotFound("Invite not found.", code="INVITE_NOT_FOUND")
    screening = await b2b_service.get_member_screening(db, email, invite.screening_id)
    return invite, screening


@router.post("/invites/{invite_id}/resend", response_model=InviteOut)
async def hr_resend_invite(invite_id: uuid.UUID, user: HRUser, db: DB, settings: SettingsDep) -> InviteOut:
    invite, screening = await _member_invite(db, _email_of(user), invite_id)
    if invite.candidate_id is not None:
        raise ValidationFailed("This candidate has already started.", code="INVITE_USED")
    if not email_service.is_configured(settings):
        raise Forbidden("Email isn't set up yet. Copy the link and send it yourself.", code="EMAIL_NOT_CONFIGURED")
    rate_limiter.check(f"b2b_resend:{invite.id}", 3)
    await b2b_service.send_invite_email(db, settings, invite)
    return _invite_out(settings, screening, invite, None)


@router.delete("/invites/{invite_id}", status_code=204)
async def hr_revoke_invite(invite_id: uuid.UUID, user: HRUser, db: DB) -> Response:
    invite, _ = await _member_invite(db, _email_of(user), invite_id)
    if invite.candidate_id is not None:
        raise ValidationFailed("This candidate has already started, so the invite can't be withdrawn.", code="INVITE_USED")
    await db.delete(invite)
    await db.commit()
    return Response(status_code=204)
