"""B2B screening links: admin setup, HR screenings, candidate flow, credits and isolation."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.models import Candidate, Interview, Profile
from app.workers.jobs import cleanup_unclaimed_guests
from tests.conftest import make_token
from tests.test_api_integration import DOCX_MIME, JD, RESUME, docx_bytes, drain_jobs, ev

ADMIN = "admin@example.com"
HR = "hr@acme.example"


def h(user: uuid.UUID, **claims) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(user, **claims)}"}


@pytest.fixture
def b2b_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "b2b_enabled", True)
    monkeypatch.setattr(get_settings(), "admin_emails", [ADMIN])


async def _setup_org(client, *, credits: int = 5) -> tuple[str, dict]:
    admin = uuid.uuid4()
    ah = h(admin, email=ADMIN, email_verified=True)
    r = await client.post("/api/v1/b2b/admin/orgs", headers=ah, json={"name": "Acme Hiring", "owner_email": HR})
    assert r.status_code == 201, r.text
    org = r.json()
    if credits:
        r = await client.post(f"/api/v1/b2b/admin/orgs/{org['id']}/credits", headers=ah, json={"credits": credits})
        assert r.status_code == 200 and r.json()["balance"] == credits
    return org["id"], ah


async def _create_screening(client, org_id: str, hr_headers, **extra) -> dict:
    r = await client.post("/api/v1/documents/job-description", headers=hr_headers, data={"text": JD})
    assert r.status_code == 201, r.text
    body = {
        "org_id": org_id,
        "title": "Backend Engineer, first round",
        "job_role": "Senior Backend Engineer",
        "job_description_document_id": r.json()["id"],
        "duration_minutes": 10,
        **extra,
    }
    r = await client.post("/api/v1/b2b/screenings", headers=hr_headers, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _candidate_start(client, token: str, cand: uuid.UUID, email: str = "asha@example.com"):
    ch = h(cand, is_anonymous=True, email=None)
    r = await client.post(
        "/api/v1/documents/resume", headers=ch, files={"file": ("resume.docx", docx_bytes(RESUME), DOCX_MIME)}
    )
    assert r.status_code == 201, r.text
    body = {
        "full_name": "Asha Rao",
        "email": email,
        "phone": "+91 98765 43210",
        "consent": True,
        "resume_document_id": r.json()["id"],
    }
    return ch, await client.post(f"/api/v1/b2b/apply/{token}/start", headers=ch, json=body)


async def test_b2b_is_hidden_when_disabled(client) -> None:
    r = await client.get("/api/v1/b2b/apply/anything")
    assert r.status_code == 404
    r = await client.get("/api/v1/b2b/me", headers=h(uuid.uuid4(), email=HR, email_verified=True))
    assert r.status_code == 404


async def test_full_screening_flow(client, fakes, b2b_on) -> None:
    org_id, _ = await _setup_org(client, credits=5)

    hr = uuid.uuid4()
    hrh = h(hr, email=HR, email_verified=True)
    me = (await client.get("/api/v1/b2b/me", headers=hrh)).json()
    assert me["orgs"][0]["id"] == org_id and me["orgs"][0]["balance"] == 5

    # Not a member / unverified / anonymous: no access.
    outsider = h(uuid.uuid4(), email="someone@else.example", email_verified=True)
    assert (await client.get("/api/v1/b2b/me", headers=outsider)).json()["orgs"] == []
    assert (await client.get("/api/v1/b2b/me", headers=h(hr, email=HR, email_verified=False))).status_code == 403

    screening = await _create_screening(client, org_id, hrh)
    token = screening["public_token"]
    assert screening["credits_per_candidate"] == 1

    # Outsider can't read this screening.
    assert (await client.get(f"/api/v1/b2b/screenings/{screening['id']}", headers=outsider)).status_code == 404

    # Public page needs no sign-in.
    pub = (await client.get(f"/api/v1/b2b/apply/{token}")).json()
    assert pub["is_open"] is True and pub["org_name"] == "Acme Hiring"

    cand = uuid.uuid4()
    ch, r = await _candidate_start(client, token, cand)
    assert r.status_code == 201, r.text
    iid = r.json()["interview_id"]

    # Starting again (refresh) returns the same interview.
    _, r2 = await _candidate_start(client, token, cand)
    assert r2.status_code == 200 and r2.json()["interview_id"] == iid

    # The existing interview engine runs unchanged.
    r = await client.post("/api/v1/interviews/plan", headers=ch, json={"interview_id": iid})
    assert r.status_code == 200, r.text
    detail = r.json()
    assert detail["kind"] == "screening" and detail["recording_mode"] == "none"
    q = detail["questions"]
    assert (await client.post(f"/api/v1/interviews/{iid}/live-token", headers=ch)).status_code == 200
    r = await client.post(
        f"/api/v1/interviews/{iid}/events",
        headers=ch,
        json={
            "events": [
                ev("session_started"),
                ev("question_asked", question_id=q[0]["id"]),
                ev("transcript_segment", speaker="candidate", text="I built a payments API.", question_id=q[0]["id"]),
                ev("answer_submitted", question_id=q[0]["id"], answer_source="text", transcript_text="I built a payments API."),
            ]
        },
    )
    assert r.status_code == 200, r.text

    # Retakes are not allowed in screenings.
    r = await client.post(
        f"/api/v1/interviews/{iid}/events",
        headers=ch,
        json={"events": [ev("answer_retake", question_id=q[0]["id"])]},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "RETAKE_NOT_ALLOWED"

    r = await client.post(f"/api/v1/interviews/{iid}/complete", headers=ch, json={"reason": "user_ended"})
    assert r.status_code == 200, r.text
    await drain_jobs(fakes)

    # Candidate can't open the report; it isn't in their practice list either.
    assert (await client.get(f"/api/v1/interviews/{iid}/report", headers=ch)).status_code == 404

    # Once started, the same email can't take it again.
    _, r = await _candidate_start(client, token, cand)
    assert r.status_code == 409 and r.json()["error"]["code"] == "CANDIDATE_ALREADY_TAKEN"

    # HR sees the candidate, score and full report.
    detail = (await client.get(f"/api/v1/b2b/screenings/{screening['id']}", headers=hrh)).json()
    assert detail["candidates_total"] == 1 and detail["candidates_completed"] == 1
    row = detail["candidates"][0]
    assert row["email"] == "asha@example.com" and row["interview_status"] == "completed"
    rep = (await client.get(f"/api/v1/b2b/candidates/{row['id']}", headers=hrh)).json()
    assert rep["report"]["report_status"] == "completed"
    assert any(t["text"] == "I built a payments API." for t in rep["transcript"])

    r = await client.patch(f"/api/v1/b2b/candidates/{row['id']}", headers=hrh, json={"decision": "shortlisted"})
    assert r.status_code == 200 and r.json()["decision"] == "shortlisted"

    # One credit used.
    assert (await client.get("/api/v1/b2b/me", headers=hrh)).json()["orgs"][0]["balance"] == 4


async def test_screening_limits_and_credits(client, b2b_on) -> None:
    org_id, _ = await _setup_org(client, credits=1)
    hrh = h(uuid.uuid4(), email=HR, email_verified=True)
    screening = await _create_screening(client, org_id, hrh, max_candidates=5)
    token = screening["public_token"]

    _, r = await _candidate_start(client, token, uuid.uuid4(), "one@example.com")
    assert r.status_code == 201
    # The only credit is reserved by the first candidate.
    _, r = await _candidate_start(client, token, uuid.uuid4(), "two@example.com")
    assert r.status_code == 402 and r.json()["error"]["code"] == "ORG_CREDITS_EXHAUSTED"

    # Same email from another browser is refused.
    _, r = await _candidate_start(client, token, uuid.uuid4(), "one@example.com")
    assert r.status_code == 409 and r.json()["error"]["code"] == "CANDIDATE_OTHER_SESSION"

    # Closing the link stops new candidates.
    r = await client.patch(f"/api/v1/b2b/screenings/{screening['id']}", headers=hrh, json={"status": "closed"})
    assert r.status_code == 200
    assert (await client.get(f"/api/v1/b2b/apply/{token}")).json()["is_open"] is False
    _, r = await _candidate_start(client, token, uuid.uuid4(), "three@example.com")
    assert r.status_code == 403 and r.json()["error"]["code"] == "SCREENING_CLOSED"


async def test_guest_cleanup_keeps_candidates(client, fakes, b2b_on) -> None:
    registry, storage = fakes
    org_id, _ = await _setup_org(client)
    hrh = h(uuid.uuid4(), email=HR, email_verified=True)
    screening = await _create_screening(client, org_id, hrh)
    cand = uuid.uuid4()
    _, r = await _candidate_start(client, screening["public_token"], cand)
    assert r.status_code == 201

    async with get_sessionmaker()() as db:
        profile = await db.get(Profile, cand)
        profile.created_at = profile.created_at - timedelta(days=3)
        await db.commit()
        await cleanup_unclaimed_guests(db, storage, get_settings())
    async with get_sessionmaker()() as db:
        assert await db.get(Profile, cand) is not None
        c = (await db.execute(select(Candidate))).scalar_one()
        assert c.interview_id is not None
        assert (await db.get(Interview, c.interview_id)).kind == "screening"
