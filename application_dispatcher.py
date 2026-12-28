"""Application dispatcher.

Uses free direct email when configured, otherwise supported browser automation.
Paid bids and security challenges are never silently accepted or bypassed.
"""

import os
import smtplib
import re
from urllib.parse import urlsplit, unquote
from email.message import EmailMessage

from application_schedule import application_time_allowed
from application_approval import live_applications_approved
from browser_apply import dispatch_browser
from browser_executor import normalize_browser_result
from freelancehunt_adapter import add_bid


def _send_email(lead, proposal):
    if not live_applications_approved():
        return {"status": "SKIPPED", "reason": "auto_apply_not_approved"}
    email = lead.get("apply_email")
    apply_url = str(lead.get("apply_url") or "")
    if not email and apply_url:
        try:
            parsed_apply_url = urlsplit(apply_url)
        except ValueError:
            # Malformed URLs (for example, an unmatched IPv6 bracket) are
            # not application email addresses; let normal fallback handling
            # report that the delivery channel needs review.
            parsed_apply_url = None
        if parsed_apply_url is not None and parsed_apply_url.scheme.lower() == "mailto":
            email = unquote(parsed_apply_url.path)
    if not email:
        return None

    if not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+", str(email)):
        return {"status": "NEEDS_CONFIRMATION", "reason": "invalid_application_email"}

    if os.getenv("AUTO_SEND_EMAIL", "0") != "1":
        return {"status": "SHORTLISTED", "reason": "email_send_disabled"}

    host = os.getenv("SMTP_HOST")
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    if not all((host, user, password)):
        return {"status": "SHORTLISTED", "reason": "smtp_not_configured"}

    msg = EmailMessage()
    msg["From"] = user
    msg["To"] = email
    prefix = "Application" if lead.get("language") == "en" else "Отклик"
    msg["Subject"] = f"{prefix}: {lead.get('title', 'проект')}"
    msg.set_content(proposal + "\n\nGitHub: https://github.com/Kolomiets94\n"
                    + str(lead.get("url") or ""))

    with smtplib.SMTP_SSL(
        host,
        int(os.getenv("SMTP_PORT") or "465"),
        timeout=30,
    ) as smtp:
        smtp.login(user, password)
        if not application_time_allowed():
            return {"status": "SKIPPED", "reason": "outside_application_hours"}
        rejected = smtp.send_message(msg)
        if rejected:
            return {"status": "FAILED", "reason": "email_recipient_rejected"}

    return {"status": "SUBMITTED", "reason": "email_sent"}


def dispatch(lead, proposal):
    # Defense in depth: direct callers cannot bypass the user's global approval.
    if not live_applications_approved():
        return {"status": "SKIPPED", "reason": "auto_apply_not_approved"}

    if not application_time_allowed():
        return {"status": "SKIPPED", "reason": "outside_application_hours"}

    if lead.get("paid_bid") is True:
        return {"status": "SKIPPED", "reason": "paid_bid"}

    # The worker enforces the explicit AUTO_APPLY_APPROVED gate before dispatch.
    if lead.get("source") == "freelancehunt" and lead.get("can_api_bid"):
        return add_bid(lead, proposal)

    email_result = _send_email(lead, proposal)
    if email_result is not None:
        return email_result

    browser_result = normalize_browser_result(dispatch_browser(lead, proposal))
    if browser_result.get("reason") != "unsupported_browser_source":
        return browser_result

    if lead.get("apply_url"):
        return {"status": "NEEDS_CONFIRMATION", "reason": "external_application_form_not_supported",
                "apply_url": lead["apply_url"]}
    return {"status": "NEEDS_CONFIRMATION", "reason": "no_free_direct_channel"}
