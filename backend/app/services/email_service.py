"""Transactional email through Brevo's HTTP API.

Only short notification emails are sent (candidate invites, reminders, low-credit
notices). Without BREVO_API_KEY and EMAIL_FROM nothing is sent and callers get
``"not_configured"`` back, so the product still works: HR copies each candidate's
personal link and shares it themselves.
"""

from __future__ import annotations

import html
import logging
from typing import Literal

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)

BREVO_URL = "https://api.brevo.com/v3/smtp/email"

SendResult = Literal["sent", "failed", "not_configured"]


def is_configured(settings: Settings) -> bool:
    return bool(settings.brevo_api_key and settings.email_from)


async def send_email(
    settings: Settings,
    *,
    to_email: str,
    to_name: str | None,
    subject: str,
    html_body: str,
    reply_to: str | None = None,
) -> SendResult:
    if not is_configured(settings):
        return "not_configured"
    payload: dict[str, object] = {
        "sender": {"email": settings.email_from, "name": settings.email_from_name},
        "to": [{"email": to_email, **({"name": to_name} if to_name else {})}],
        "subject": subject,
        "htmlContent": html_body,
    }
    if reply_to:
        payload["replyTo"] = {"email": reply_to}
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                BREVO_URL,
                headers={"api-key": settings.brevo_api_key, "accept": "application/json"},
                json=payload,
            )
        if resp.status_code >= 400:
            # Brevo explains the refusal (bad key, unknown IP, unverified sender) in code/message.
            # It never echoes the API key, so this is safe to log.
            try:
                info = resp.json()
            except ValueError:
                info = {}
            logger.warning(
                "email_send_failed status=%s code=%s message=%s",
                resp.status_code,
                str(info.get("code", ""))[:60],
                str(info.get("message", ""))[:200],
            )
            return "failed"
        return "sent"
    except httpx.HTTPError as exc:
        logger.warning("email_send_error error=%s", type(exc).__name__)
        return "failed"


# ---------------------------------------------------------------- templates


def _layout(title: str, body_html: str) -> str:
    return f"""<!doctype html><html><body style="margin:0;background:#f5f5f4;font-family:Arial,Helvetica,sans-serif;color:#1c1917">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:32px 16px">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:12px;border:1px solid #e7e5e4">
<tr><td style="padding:28px 32px">
<h1 style="margin:0 0 16px;font-size:20px;line-height:1.3">{html.escape(title)}</h1>
{body_html}
</td></tr></table>
<p style="font-size:12px;color:#78716c;margin:16px 0 0">Sent by Mock Interview on behalf of the hiring team.</p>
</td></tr></table></body></html>"""


def _button(url: str, label: str) -> str:
    return (
        f'<p style="margin:24px 0"><a href="{html.escape(url, quote=True)}" '
        'style="background:#1c1917;color:#ffffff;text-decoration:none;padding:12px 20px;'
        f'border-radius:8px;font-weight:bold;display:inline-block">{html.escape(label)}</a></p>'
        f'<p style="font-size:12px;color:#78716c;word-break:break-all">Or open this link: {html.escape(url)}</p>'
    )


def invite_email(
    *,
    candidate_name: str,
    org_name: str,
    title: str,
    job_role: str,
    duration_minutes: int,
    link: str,
    deadline_text: str | None,
    reminder: bool = False,
) -> tuple[str, str]:
    e = html.escape
    subject = (
        f"Reminder: your interview with {org_name} for {job_role}"
        if reminder
        else f"{org_name} invites you to a first-round interview for {job_role}"
    )
    lead = (
        "This is a friendly reminder that your first-round interview is still waiting for you."
        if reminder
        else f"{e(org_name)} would like you to take a short first-round interview for the <strong>{e(job_role)}</strong> role."
    )
    deadline = f"<p>Please complete it by <strong>{e(deadline_text)}</strong>.</p>" if deadline_text else ""
    body = f"""<p>Hi {e(candidate_name)},</p>
<p>{lead}</p>
<p><strong>{e(title)}</strong><br>About {duration_minutes} minutes · voice interview in your browser · no account needed.</p>
{deadline}
<p>An AI interviewer asks questions about the role and your resume, one at a time. Find a quiet place, keep your resume (PDF or Word) ready and allow microphone access when asked. You get one attempt.</p>
{_button(link, "Start your interview")}
<p style="font-size:13px;color:#57534e">This link is personal to you. If you weren't expecting this email, you can ignore it.</p>"""
    return subject, _layout(subject, body)


def low_credit_email(*, org_name: str, balance: int, billing_link: str) -> tuple[str, str]:
    e = html.escape
    subject = f"{org_name}: interview credits running low ({balance} left)"
    body = f"""<p>Your company <strong>{e(org_name)}</strong> has <strong>{balance}</strong> interview credit{"s" if balance != 1 else ""} left.</p>
<p>When credits run out, candidates who open your screening links can't start their interview. Add credits to keep your screenings open.</p>
{_button(billing_link, "Add credits")}"""
    return subject, _layout(subject, body)


def hr_welcome_email(*, org_name: str, role: str, email: str, signup_link: str, login_link: str) -> tuple[str, str]:
    e = html.escape
    subject = f"You've been added to {org_name} on Mock Interview"
    role_text = "the owner" if role == "owner" else "a team member"
    body = f"""<p>Hi,</p>
<p>You've been added as {role_text} of <strong>{e(org_name)}</strong> on Mock Interview, so you can screen candidates with an AI first-round interview.</p>
<p>Create your account with <strong>{e(email)}</strong>, this email address, and confirm it. Your company dashboard opens straight after.</p>
{_button(signup_link, "Create your account")}
<p>Already have an account with this email? <a href="{e(login_link, quote=True)}">Sign in here</a>.</p>
<p>Once you're in, you can create a screening link from a job description, invite candidates by email, and review each candidate's scored report and transcript.</p>"""
    return subject, _layout(subject, body)


def decision_email(
    *, decision: str, candidate_name: str, org_name: str, job_role: str
) -> tuple[str, str]:
    """Shortlisted, rejected or saved-for-future news for a screened candidate."""
    e = html.escape
    first = e(candidate_name.split()[0] if candidate_name.strip() else "there")
    role = e(job_role)
    org = e(org_name)
    if decision == "shortlisted":
        subject = f"Good news: you've been shortlisted for {job_role} at {org_name}"
        body = f"""<p>Hi {first},</p>
<p>Thank you for completing the first-round interview for the <strong>{role}</strong> role. We're happy to tell you that <strong>{org}</strong> has shortlisted you for the next stage.</p>
<p>The hiring team will contact you soon with the next steps. You can reply to this email if you have any questions.</p>
<p>Best of luck!</p>"""
    elif decision == "saved":
        subject = f"Your application for {job_role} at {org_name}"
        body = f"""<p>Hi {first},</p>
<p>Thank you for completing the first-round interview for the <strong>{role}</strong> role at <strong>{org}</strong>.</p>
<p>We aren't moving forward with your application for this opening right now, but the hiring team liked your profile and has saved it for future roles. They may contact you when a suitable position opens.</p>
<p>Thank you for your time and interest.</p>"""
    else:
        subject = f"Update on your application for {job_role} at {org_name}"
        body = f"""<p>Hi {first},</p>
<p>Thank you for taking the time to complete the first-round interview for the <strong>{role}</strong> role at <strong>{org}</strong>.</p>
<p>After careful review, the hiring team has decided not to move forward with your application for this role. This was not an easy decision, and we appreciate the effort you put in.</p>
<p>We wish you all the best in your job search.</p>"""
    return subject, _layout(subject, body)
