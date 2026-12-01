"""B2B phase 2: self-serve companies, company credit packs, invoices and candidate invites."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.models import CreditLedger, Organization, ScreeningInvite
from app.services import b2b_service, email_service
from tests.test_b2b import _create_screening, _candidate_start, h

HR = "owner@newco.example"


@pytest.fixture
def b2b_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "b2b_enabled", True)
    monkeypatch.setattr(get_settings(), "b2b_trial_credits", 2)
    monkeypatch.setattr(get_settings(), "brevo_api_key", "")
    monkeypatch.setattr(get_settings(), "email_from", "")


@pytest.fixture
def email_on(monkeypatch):
    """Pretend email is configured and capture what would be sent."""
    sent: list[dict] = []

    async def fake_send(settings, *, to_email, to_name, subject, html_body, reply_to=None):
        sent.append({"to": to_email, "subject": subject, "html": html_body})
        return "sent"

    monkeypatch.setattr(get_settings(), "brevo_api_key", "test-key")
    monkeypatch.setattr(get_settings(), "email_from", "hiring@example.com")
    monkeypatch.setattr(email_service, "send_email", fake_send)
    return sent


async def _signup(client, user=None, email=HR, name="NewCo Pvt Ltd"):
    user = user or uuid.uuid4()
    hh = h(user, email=email, email_verified=True)
    r = await client.post("/api/v1/b2b/orgs", headers=hh, json={"name": name})
    return user, hh, r


async def test_self_serve_signup_and_trial_once(client, b2b_on) -> None:
    user, hh, r = await _signup(client)
    assert r.status_code == 201, r.text
    org = r.json()
    assert org["role"] == "owner" and org["balance"] == 2 and org["billing_email"] == HR

    me = (await client.get("/api/v1/b2b/me", headers=hh)).json()
    assert [o["id"] for o in me["orgs"]] == [org["id"]]

    # A second company by the same person gets no second trial.
    _, _, r2 = await _signup(client, user=user, name="NewCo Two")
    assert r2.status_code == 201 and r2.json()["balance"] == 0

    # Anonymous / unverified users can't create companies.
    anon = h(uuid.uuid4(), is_anonymous=True, email=None)
    assert (await client.post("/api/v1/b2b/orgs", headers=anon, json={"name": "X Co"})).status_code == 403


async def test_owner_billing_details_and_member_limits(client, b2b_on) -> None:
    _, hh, r = await _signup(client)
    org_id = r.json()["id"]
    r = await client.patch(
        f"/api/v1/b2b/orgs/{org_id}",
        headers=hh,
        json={"legal_name": "NewCo Private Limited", "gstin": "29abcde1234f1z5", "billing_address": "Bengaluru"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["gstin"] == "29ABCDE1234F1Z5"
    bad = await client.patch(f"/api/v1/b2b/orgs/{org_id}", headers=hh, json={"gstin": "123"})
    assert bad.status_code == 422

    outsider = h(uuid.uuid4(), email="x@else.example", email_verified=True)
    assert (await client.get(f"/api/v1/b2b/orgs/{org_id}", headers=outsider)).status_code == 404


async def test_company_credit_pack_purchase_and_invoice(client, b2b_on, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "payments_enabled", True)
    monkeypatch.setattr(get_settings(), "seller_gstin", "29AAAAA0000A1Z5")
    monkeypatch.setattr(get_settings(), "seller_name", "Mock Interview")
    user, hh, r = await _signup(client)
    org_id = r.json()["id"]
    await client.patch(f"/api/v1/b2b/orgs/{org_id}", headers=hh, json={"gstin": "29ABCDE1234F1Z5"})

    packs = (await client.get("/api/v1/b2b/packages", headers=hh)).json()
    assert {p["code"] for p in packs} == {"org_25", "org_100", "org_300"}

    # Company packs can't be bought through the personal checkout.
    personal = await client.post("/api/v1/billing/orders", headers=hh, json={"package_code": "org_25"})
    assert personal.status_code == 422

    with patch("app.services.billing_service.create_cashfree_order", new_callable=AsyncMock) as mc, patch(
        "app.services.billing_service.get_cashfree_order", new_callable=AsyncMock
    ) as mg:
        mc.return_value = {"cf_order_id": "cf_1", "payment_session_id": "sess_1"}
        r = await client.post(f"/api/v1/b2b/orgs/{org_id}/orders", headers=hh, json={"package_code": "org_25"})
        assert r.status_code == 201, r.text
        order_id = r.json()["order_id"]
        assert "/hire/billing/return" in mc.call_args.kwargs["return_url"]

        # Not paid yet: no invoice.
        assert (
            await client.get(f"/api/v1/b2b/orgs/{org_id}/orders/{order_id}/invoice", headers=hh)
        ).status_code == 404

        mg.return_value = {"order_status": "PAID", "order_amount": 1999.0}
        r = await client.post(f"/api/v1/b2b/orgs/{org_id}/orders/{order_id}/confirm", headers=hh)
        assert r.status_code == 200 and r.json()["status"] == "paid" and r.json()["invoice_number"]
        # Confirming twice doesn't double-credit.
        await client.post(f"/api/v1/b2b/orgs/{org_id}/orders/{order_id}/confirm", headers=hh)

    org = (await client.get(f"/api/v1/b2b/orgs/{org_id}", headers=hh)).json()
    assert org["balance"] == 2 + 25

    # The payer's personal wallet is untouched.
    async with get_sessionmaker()() as db:
        purchases = (
            await db.execute(select(CreditLedger).where(CreditLedger.user_id == user, CreditLedger.reason == "purchase"))
        ).scalars().all()
        assert purchases == []

    inv = (await client.get(f"/api/v1/b2b/orgs/{org_id}/orders/{order_id}/invoice", headers=hh)).json()
    assert inv["total_inr"] == 1999.0 and inv["gst_registered"] is True
    assert [t["label"] for t in inv["tax_lines"]] == ["CGST 9%", "SGST 9%"]  # same state code 29
    assert round(inv["taxable_inr"] + sum(t["amount_inr"] for t in inv["tax_lines"]), 2) == 1999.0

    orders = (await client.get(f"/api/v1/b2b/orgs/{org_id}/orders", headers=hh)).json()
    assert orders[0]["status"] == "paid"


async def test_payments_disabled_blocks_company_checkout(client, b2b_on, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "payments_enabled", False)
    _, hh, r = await _signup(client)
    r = await client.post(f"/api/v1/b2b/orgs/{r.json()['id']}/orders", headers=hh, json={"package_code": "org_25"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "PAYMENTS_DISABLED"


async def test_invites_without_email_give_shareable_links(client, b2b_on) -> None:
    _, hh, r = await _signup(client)
    org_id = r.json()["id"]
    screening = await _create_screening(client, org_id, hh)
    body = {
        "people": [
            {"full_name": "Asha Rao", "email": "Asha@Example.com"},
            {"full_name": "Ravi K", "email": "ravi@example.com"},
            {"full_name": "Asha again", "email": "asha@example.com"},
        ]
    }
    r = await client.post(f"/api/v1/b2b/screenings/{screening['id']}/invites", headers=hh, json=body)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["created"] == 2 and out["skipped"] == ["asha@example.com"] and out["email_enabled"] is False
    link = out["invites"][0]["link"]
    assert f"/apply/{screening['public_token']}?i=" in link

    invites = (await client.get(f"/api/v1/b2b/screenings/{screening['id']}/invites", headers=hh)).json()
    assert {i["email_status"] for i in invites} == {"not_configured"}
    assert {i["status"] for i in invites} == {"invited"}


async def test_invite_prefill_start_and_status(client, b2b_on, email_on) -> None:
    _, hh, r = await _signup(client)
    org_id = r.json()["id"]
    screening = await _create_screening(client, org_id, hh)
    deadline = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    r = await client.post(
        f"/api/v1/b2b/screenings/{screening['id']}/invites",
        headers=hh,
        json={"people": [{"full_name": "Asha Rao", "email": "asha@example.com"}], "expires_at": deadline},
    )
    assert r.status_code == 201
    # The invite email went out (background task) with the personal link.
    assert len(email_on) == 1 and email_on[0]["to"] == "asha@example.com"
    invite = (await client.get(f"/api/v1/b2b/screenings/{screening['id']}/invites", headers=hh)).json()[0]
    assert invite["email_status"] == "sent"
    itoken = invite["link"].split("?i=")[1]
    assert itoken in email_on[0]["html"]

    pub = (await client.get(f"/api/v1/b2b/apply/{screening['public_token']}?i={itoken}")).json()
    assert pub["invite"]["email"] == "asha@example.com" and pub["invite"]["expired"] is False
    invite = (await client.get(f"/api/v1/b2b/screenings/{screening['id']}/invites", headers=hh)).json()[0]
    assert invite["status"] == "opened"

    # Starting through the invite uses the invite's email, whatever is typed.
    cand = uuid.uuid4()
    ch = h(cand, is_anonymous=True, email=None)
    from tests.test_api_integration import DOCX_MIME, RESUME, docx_bytes

    up = await client.post(
        "/api/v1/documents/resume", headers=ch, files={"file": ("resume.docx", docx_bytes(RESUME), DOCX_MIME)}
    )
    r = await client.post(
        f"/api/v1/b2b/apply/{screening['public_token']}/start",
        headers=ch,
        json={
            "full_name": "Asha Rao",
            "email": "someone-else@example.com",
            "consent": True,
            "resume_document_id": up.json()["id"],
            "invite_token": itoken,
        },
    )
    assert r.status_code == 201, r.text
    detail = (await client.get(f"/api/v1/b2b/screenings/{screening['id']}", headers=hh)).json()
    assert detail["candidates"][0]["email"] == "asha@example.com"
    invite = (await client.get(f"/api/v1/b2b/screenings/{screening['id']}/invites", headers=hh)).json()[0]
    assert invite["candidate_id"] is not None

    # A started invite can't be withdrawn.
    assert (await client.delete(f"/api/v1/b2b/invites/{invite['id']}", headers=hh)).status_code == 422


async def test_expired_invite_blocks_start(client, b2b_on) -> None:
    _, hh, r = await _signup(client)
    screening = await _create_screening(client, r.json()["id"], hh)
    r = await client.post(
        f"/api/v1/b2b/screenings/{screening['id']}/invites",
        headers=hh,
        json={"people": [{"full_name": "Late Person", "email": "late@example.com"}]},
    )
    itoken = r.json()["invites"][0]["link"].split("?i=")[1]
    async with get_sessionmaker()() as db:
        inv = (await db.execute(select(ScreeningInvite))).scalar_one()
        inv.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await db.commit()

    pub = (await client.get(f"/api/v1/b2b/apply/{screening['public_token']}?i={itoken}")).json()
    assert pub["invite"]["expired"] is True

    from tests.test_api_integration import DOCX_MIME, RESUME, docx_bytes

    ch = h(uuid.uuid4(), is_anonymous=True, email=None)
    up = await client.post(
        "/api/v1/documents/resume", headers=ch, files={"file": ("resume.docx", docx_bytes(RESUME), DOCX_MIME)}
    )
    r = await client.post(
        f"/api/v1/b2b/apply/{screening['public_token']}/start",
        headers=ch,
        json={
            "full_name": "Late Person",
            "email": "late@example.com",
            "consent": True,
            "resume_document_id": up.json()["id"],
            "invite_token": itoken,
        },
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "INVITE_EXPIRED"

    # A made-up invite token is rejected.
    r = await client.post(
        f"/api/v1/b2b/apply/{screening['public_token']}/start",
        headers=ch,
        json={
            "full_name": "Xavier Paul",
            "email": "x@example.com",
            "consent": True,
            "resume_document_id": up.json()["id"],
            "invite_token": "nope",
        },
    )
    assert r.status_code == 404 and r.json()["error"]["code"] == "INVITE_NOT_FOUND"


async def test_reminders_sent_once_due_and_capped(client, b2b_on, email_on, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "b2b_invite_max_reminders", 1)
    _, hh, r = await _signup(client)
    screening = await _create_screening(client, r.json()["id"], hh)
    await client.post(
        f"/api/v1/b2b/screenings/{screening['id']}/invites",
        headers=hh,
        json={"people": [{"full_name": "Slow Person", "email": "slow@example.com"}]},
    )
    assert len(email_on) == 1
    settings = get_settings()
    async with get_sessionmaker()() as db:
        assert await b2b_service.send_due_reminders(db, settings) == 0  # not due yet
        inv = (await db.execute(select(ScreeningInvite))).scalar_one()
        inv.sent_at = datetime.now(UTC) - timedelta(hours=settings.b2b_invite_reminder_hours + 1)
        await db.commit()
        assert await b2b_service.send_due_reminders(db, settings) == 1
        assert "Reminder" in email_on[-1]["subject"]
        inv.last_reminded_at = datetime.now(UTC) - timedelta(days=5)
        await db.commit()
        assert await b2b_service.send_due_reminders(db, settings) == 0  # capped at 1


async def test_low_credit_email_once_until_topped_up(client, b2b_on, email_on, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "b2b_low_credit_threshold", 1)
    _, hh, r = await _signup(client)  # 2 trial credits
    org_id = r.json()["id"]
    screening = await _create_screening(client, org_id, hh)
    _, r = await _candidate_start(client, screening["public_token"], uuid.uuid4(), "c1@example.com")
    assert r.status_code == 201
    low = [m for m in email_on if "running low" in m["subject"]]
    assert len(low) == 1 and low[0]["to"] == HR

    async with get_sessionmaker()() as db:
        org = await db.get(Organization, uuid.UUID(org_id))
        assert org.low_credit_notified_at is not None
        # Already notified: no second email.
        assert await b2b_service.maybe_notify_low_credit(db, get_settings(), org.id) is False


async def test_admin_added_hr_gets_welcome_email(client, b2b_on, email_on, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_emails", ["admin@example.com"])
    ah = h(uuid.uuid4(), email="admin@example.com", email_verified=True)
    r = await client.post(
        "/api/v1/b2b/admin/orgs", headers=ah, json={"name": "Acme Hiring", "owner_email": "Priya@Acme.example"}
    )
    assert r.status_code == 201, r.text
    org = r.json()
    assert org["welcome_email"] == "sent"
    assert "/signup?next=%2Fhire&email=priya%40acme.example" in org["welcome_link"]
    assert email_on[-1]["to"] == "priya@acme.example"
    assert "Acme Hiring" in email_on[-1]["subject"] and org["welcome_link"].replace("&", "&amp;") in email_on[-1]["html"]

    # Adding a teammate emails them too; re-adding an existing member doesn't.
    r = await client.post(
        f"/api/v1/b2b/admin/orgs/{org['id']}/members", headers=ah, json={"email": "ravi@acme.example"}
    )
    assert r.json()["welcome_email"] == "sent" and email_on[-1]["to"] == "ravi@acme.example"
    sent_before = len(email_on)
    r = await client.post(
        f"/api/v1/b2b/admin/orgs/{org['id']}/members", headers=ah, json={"email": "ravi@acme.example"}
    )
    assert r.json()["welcome_email"] is None and len(email_on) == sent_before

    # Resend on request.
    r = await client.post(f"/api/v1/b2b/admin/orgs/{org['id']}/members/ravi@acme.example/welcome", headers=ah)
    assert r.status_code == 200 and r.json()["welcome_email"] == "sent"


async def test_welcome_without_email_setup_returns_link(client, b2b_on, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_emails", ["admin@example.com"])
    ah = h(uuid.uuid4(), email="admin@example.com", email_verified=True)
    r = await client.post("/api/v1/b2b/admin/orgs", headers=ah, json={"name": "Beta Co", "owner_email": "hr@beta.example"})
    assert r.status_code == 201
    assert r.json()["welcome_email"] == "not_configured" and "/signup?" in r.json()["welcome_link"]


async def test_decision_emails_candidate_once(client, fakes, b2b_on, email_on) -> None:
    _, hh, r = await _signup(client)
    screening = await _create_screening(client, r.json()["id"], hh)
    _, r = await _candidate_start(client, screening["public_token"], uuid.uuid4(), "cand@example.com")
    assert r.status_code == 201
    cid = (await client.get(f"/api/v1/b2b/screenings/{screening['id']}", headers=hh)).json()["candidates"][0]["id"]

    # Deciding without notify sends nothing.
    sent = len(email_on)
    r = await client.patch(f"/api/v1/b2b/candidates/{cid}", headers=hh, json={"decision": "saved"})
    assert r.status_code == 200 and r.json()["decision"] == "saved" and r.json()["decision_email"] is None
    assert len(email_on) == sent

    # Notify sends the matching email, replying to the HR person.
    r = await client.patch(f"/api/v1/b2b/candidates/{cid}", headers=hh, json={"decision": "saved", "notify": True})
    assert r.json()["decision_email"] == "sent" and r.json()["decision_emailed"] == "saved"
    assert email_on[-1]["to"] == "cand@example.com" and "saved it for future roles" in email_on[-1]["html"]

    # The same news isn't sent twice.
    r = await client.patch(f"/api/v1/b2b/candidates/{cid}", headers=hh, json={"decision": "saved", "notify": True})
    assert r.json()["decision_email"] == "already_sent"

    r = await client.patch(f"/api/v1/b2b/candidates/{cid}", headers=hh, json={"decision": "shortlisted", "notify": True})
    assert r.json()["decision_email"] == "sent" and "shortlisted" in email_on[-1]["subject"]
    r = await client.patch(f"/api/v1/b2b/candidates/{cid}", headers=hh, json={"decision": "rejected", "notify": True})
    assert r.json()["decision_email"] == "sent" and "Update on your application" in email_on[-1]["subject"]

    # Pending never emails.
    sent = len(email_on)
    r = await client.patch(f"/api/v1/b2b/candidates/{cid}", headers=hh, json={"decision": "pending", "notify": True})
    assert r.json()["decision_email"] is None and len(email_on) == sent
