"""Schemas for B2B screening links (employers, HR members, candidates)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.report import ReportOut

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
_PHONE = re.compile(r"^[0-9+\-() ]{6,32}$")

Duration = Literal[10, 20, 30, 45]
Rigor = Literal["standard", "target_bar", "stress_test"]
Decision = Literal["pending", "shortlisted", "rejected", "saved"]


def clean_email(value: str) -> str:
    email = (value or "").strip().lower()
    if not _EMAIL.match(email) or len(email) > 255:
        raise ValueError("Enter a valid email address.")
    return email


def _one_line(value: str) -> str:
    return " ".join((value or "").split())


# ---------------------------------------------------------------- admin


class OrgCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    owner_email: str

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        return _one_line(v)

    @field_validator("owner_email")
    @classmethod
    def _clean_email(cls, v: str) -> str:
        return clean_email(v)


class OrgMemberIn(BaseModel):
    email: str
    role: Literal["owner", "member"] = "member"

    @field_validator("email")
    @classmethod
    def _clean_email(cls, v: str) -> str:
        return clean_email(v)


class OrgCreditIn(BaseModel):
    credits: int = Field(ge=-10_000, le=10_000)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("credits")
    @classmethod
    def _non_zero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("Credits must not be zero.")
        return v


class OrgMemberOut(BaseModel):
    email: str
    role: str


class OrgOut(BaseModel):
    id: uuid.UUID
    name: str
    is_active: bool
    created_at: datetime
    members: list[OrgMemberOut]
    credits_granted: int
    credits_used: int
    balance: int
    screenings: int
    candidates: int
    # Set on a create/add-member/resend response: whether the welcome email went out
    # ("sent", "failed" or "not_configured"), and the sign-up link to share by hand.
    welcome_email: str | None = None
    welcome_link: str | None = None


# ---------------------------------------------------------------- HR


class MyOrgOut(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    balance: int


class B2BMeOut(BaseModel):
    email: str
    orgs: list[MyOrgOut]


class ScreeningCreate(BaseModel):
    org_id: uuid.UUID
    title: str = Field(min_length=2, max_length=200)
    job_role: str = Field(min_length=2, max_length=200)
    job_description_document_id: uuid.UUID
    duration_minutes: Duration = 10
    evaluation_rigor: Rigor = "standard"
    expires_at: datetime | None = None
    max_candidates: int | None = Field(default=None, ge=1, le=10_000)

    @field_validator("title", "job_role")
    @classmethod
    def _clean_text(cls, v: str) -> str:
        return _one_line(v)


class ScreeningUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    status: Literal["open", "closed"] | None = None
    expires_at: datetime | None = None
    clear_expiry: bool = False
    max_candidates: int | None = Field(default=None, ge=1, le=10_000)
    clear_max_candidates: bool = False


class ScreeningOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    org_name: str
    title: str
    job_role: str
    duration_minutes: int
    evaluation_rigor: str
    public_token: str
    status: str
    expires_at: datetime | None
    max_candidates: int | None
    created_at: datetime
    credits_per_candidate: int
    candidates_total: int = 0
    candidates_completed: int = 0


class CandidateRow(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    phone: str | None
    decision: str
    decision_emailed: str | None = None
    decision_emailed_at: datetime | None = None
    hr_note: str | None
    created_at: datetime
    interview_id: uuid.UUID | None
    interview_status: str | None
    report_status: str | None
    overall_score: float | None
    overall_label: str | None
    started_at: datetime | None
    completed_at: datetime | None
    # Only on a decision update: "sent", "failed", "not_configured" or "already_sent".
    decision_email: str | None = None


class ScreeningDetail(ScreeningOut):
    candidates: list[CandidateRow] = Field(default_factory=list)


class CandidateUpdate(BaseModel):
    decision: Decision | None = None
    hr_note: str | None = Field(default=None, max_length=2000)
    # Email the candidate about a shortlisted / rejected / saved decision.
    notify: bool = False


class TranscriptTurn(BaseModel):
    role: str
    text: str


class CandidateReportOut(BaseModel):
    candidate: CandidateRow
    screening_id: uuid.UUID
    screening_title: str
    job_role: str
    report: ReportOut | None
    transcript: list[TranscriptTurn] = Field(default_factory=list)


# ---------------------------------------------------------------- candidate (public link)


class InvitePrefill(BaseModel):
    full_name: str
    email: str
    expires_at: datetime | None = None
    expired: bool = False


class PublicScreeningOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    org_name: str
    title: str
    job_role: str
    duration_minutes: int
    is_open: bool
    closed_reason: str | None = None
    # Present when the link was a personal invite (?i=...).
    invite: InvitePrefill | None = None


class CandidateStartIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: str
    phone: str | None = Field(default=None, max_length=32)
    consent: bool
    resume_document_id: uuid.UUID
    invite_token: str | None = Field(default=None, max_length=64)

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        return _one_line(v)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, v: str) -> str:
        return clean_email(v)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if not v:
            return None
        if not _PHONE.match(v):
            raise ValueError("Enter a valid phone number.")
        return v

    @field_validator("consent")
    @classmethod
    def _consent(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("Consent is required to take the interview.")
        return v


class CandidateStartOut(BaseModel):
    candidate_id: uuid.UUID
    interview_id: uuid.UUID
    interview_status: str


# ---------------------------------------------------------------- self-serve companies


class OrgSignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)

    @field_validator("name")
    @classmethod
    def _clean(cls, v: str) -> str:
        return _one_line(v)


_GSTIN = re.compile(r"^[0-9]{2}[A-Z0-9]{10}[0-9A-Z]{3}$")


class OrgBillingIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    legal_name: str | None = Field(default=None, max_length=200)
    gstin: str | None = Field(default=None, max_length=15)
    billing_address: str | None = Field(default=None, max_length=1000)
    billing_email: str | None = None

    @field_validator("name", "legal_name")
    @classmethod
    def _line(cls, v: str | None) -> str | None:
        return _one_line(v) if v is not None else None

    @field_validator("gstin")
    @classmethod
    def _gstin(cls, v: str | None) -> str | None:
        v = (v or "").strip().upper()
        if not v:
            return ""
        if not _GSTIN.match(v):
            raise ValueError("Enter a valid 15-character GSTIN, or leave it empty.")
        return v

    @field_validator("billing_email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return clean_email(v) if v else ""


class OrgDetailOut(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    balance: int
    credits_granted: int
    credits_used: int
    legal_name: str | None
    gstin: str | None
    billing_address: str | None
    billing_email: str | None
    payments_enabled: bool
    email_enabled: bool


class OrgPackageOut(BaseModel):
    code: str
    name: str
    credits: int
    price_inr: int
    description: str
    popular: bool = False


class OrgOrderCreateIn(BaseModel):
    package_code: str = Field(max_length=32)


class OrgOrderCreateOut(BaseModel):
    order_id: str
    payment_session_id: str
    mode: str


class OrgOrderOut(BaseModel):
    order_id: str
    package_code: str
    credits: int
    amount_inr: float
    status: str
    created_at: datetime
    paid_at: datetime | None
    invoice_number: str | None


class TaxLine(BaseModel):
    label: str
    amount_inr: float


class InvoiceOut(BaseModel):
    invoice_number: str
    order_id: str
    paid_at: datetime
    seller_name: str
    seller_address: str
    seller_gstin: str | None
    buyer_name: str
    buyer_address: str | None
    buyer_gstin: str | None
    buyer_email: str | None
    description: str
    credits: int
    total_inr: float
    taxable_inr: float
    tax_lines: list[TaxLine]
    gst_registered: bool


# ---------------------------------------------------------------- invites


class InvitePerson(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: str

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _one_line(v)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return clean_email(v)


class InviteCreateIn(BaseModel):
    people: list[InvitePerson] = Field(min_length=1, max_length=500)
    expires_at: datetime | None = None


class InviteOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    status: Literal["invited", "opened", "started", "completed", "expired"]
    email_status: str
    link: str
    expires_at: datetime | None
    sent_at: datetime | None
    opened_at: datetime | None
    reminders_sent: int
    candidate_id: uuid.UUID | None
    created_at: datetime


class InviteCreateOut(BaseModel):
    created: int
    skipped: list[str]
    email_enabled: bool
    invites: list[InviteOut]
