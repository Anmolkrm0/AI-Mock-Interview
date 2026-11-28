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
Decision = Literal["pending", "shortlisted", "rejected"]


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
    hr_note: str | None
    created_at: datetime
    interview_id: uuid.UUID | None
    interview_status: str | None
    report_status: str | None
    overall_score: float | None
    overall_label: str | None
    started_at: datetime | None
    completed_at: datetime | None


class ScreeningDetail(ScreeningOut):
    candidates: list[CandidateRow] = Field(default_factory=list)


class CandidateUpdate(BaseModel):
    decision: Decision | None = None
    hr_note: str | None = Field(default=None, max_length=2000)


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


class PublicScreeningOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    org_name: str
    title: str
    job_role: str
    duration_minutes: int
    is_open: bool
    closed_reason: str | None = None


class CandidateStartIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: str
    phone: str | None = Field(default=None, max_length=32)
    consent: bool
    resume_document_id: uuid.UUID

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
