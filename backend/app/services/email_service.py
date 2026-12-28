"""Real SMTP email service for OTP verification, smart journey reminders, and disruption alerts."""

from __future__ import annotations

import asyncio
from email.message import EmailMessage
import html
import logging
import smtplib
import ssl
from typing import Iterable

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
RESEND_API_URL = "https://api.resend.com/emails"


class EmailConfigError(RuntimeError):
    """Raised when no email provider environment variables are configured."""


class EmailDeliveryError(RuntimeError):
    """Raised when the email provider rejects or fails to deliver an email."""


def _resolved_from_email() -> str:
    s = get_settings()
    return (s.email_from.strip() or s.smtp_from_email.strip() or s.smtp_username.strip())


def is_brevo_configured() -> bool:
    """Return True when Brevo HTTPS API key and sender email are configured."""
    s = get_settings()
    return bool(s.brevo_api_key.strip() and _resolved_from_email())


def is_resend_configured() -> bool:
    """Return True when Resend HTTPS API key and sender email are configured."""
    s = get_settings()
    return bool(s.resend_api_key.strip() and _resolved_from_email())


def is_smtp_configured() -> bool:
    """Return True when required SMTP environment variables are populated."""
    s = get_settings()
    return bool(
        s.smtp_host.strip()
        and s.smtp_port > 0
        and s.smtp_username.strip()
        and s.smtp_password.strip()
        and s.smtp_from_email.strip()
    )


def is_email_configured() -> bool:
    """Return True when any supported email provider (Brevo, Resend, or SMTP) is configured."""
    return is_brevo_configured() or is_resend_configured() or is_smtp_configured()


async def _send_via_brevo(to_email: str, subject: str, plain_body: str, html_body: str) -> None:
    s = get_settings()
    from_email = _resolved_from_email()
    payload = {
        "sender": {"name": "HydraTransit AI", "email": from_email},
        "to": [{"email": to_email}],
        "subject": subject,
        "textContent": plain_body,
        "htmlContent": html_body,
    }
    headers = {
        "api-key": s.brevo_api_key.strip(),
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(BREVO_API_URL, json=payload, headers=headers)
    except Exception as exc:
        logger.error("Brevo HTTPS API request failed for %s: %s", to_email, exc)
        raise EmailDeliveryError(f"Failed to send email via Brevo API: {exc}") from exc

    if not resp.is_success:
        logger.error("Brevo API rejected email to %s (%s): %s", to_email, resp.status_code, resp.text[:300])
        detail = ""
        try:
            body = resp.json()
            detail = str(body.get("message") or body.get("code") or "")
        except Exception:
            detail = resp.text[:200]
        raise EmailDeliveryError(f"Brevo email failed ({resp.status_code}): {detail or 'Check BREVO_API_KEY and verified sender.'}")


async def _send_via_resend(to_email: str, subject: str, plain_body: str, html_body: str) -> None:
    s = get_settings()
    from_email = _resolved_from_email()
    payload = {
        "from": f"HydraTransit AI <{from_email}>",
        "to": [to_email],
        "subject": subject,
        "text": plain_body,
        "html": html_body,
    }
    headers = {
        "Authorization": f"Bearer {s.resend_api_key.strip()}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(RESEND_API_URL, json=payload, headers=headers)
    except Exception as exc:
        logger.error("Resend HTTPS API request failed for %s: %s", to_email, exc)
        raise EmailDeliveryError(f"Failed to send email via Resend API: {exc}") from exc

    if not resp.is_success:
        logger.error("Resend API rejected email to %s (%s): %s", to_email, resp.status_code, resp.text[:300])
        detail = ""
        try:
            body = resp.json()
            detail = str(body.get("message") or body.get("name") or "")
        except Exception:
            detail = resp.text[:200]
        raise EmailDeliveryError(f"Resend email failed ({resp.status_code}): {detail or 'Check RESEND_API_KEY and verified sender.'}")


def _send_smtp_sync(to_email: str, subject: str, plain_body: str, html_body: str) -> None:
    s = get_settings()
    if not is_smtp_configured():
        raise EmailConfigError(
            "Email service is not configured. Set BREVO_API_KEY (recommended for Render Free) "
            "or RESEND_API_KEY, or SMTP_HOST/PORT/USERNAME/PASSWORD/FROM_EMAIL."
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"HydraTransit AI <{s.smtp_from_email.strip()}>"
    msg["To"] = to_email
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    context = ssl.create_default_context()
    host = s.smtp_host.strip()
    port = int(s.smtp_port)
    password = s.smtp_password.strip()
    if "gmail" in host.lower():
        password = password.replace(" ", "")

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=15, context=context) as server:
                server.login(s.smtp_username.strip(), password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=15) as server:
                server.ehlo()
                if s.smtp_use_tls:
                    server.starttls(context=context)
                    server.ehlo()
                server.login(s.smtp_username.strip(), password)
                server.send_message(msg)
    except EmailConfigError:
        raise
    except OSError as exc:
        logger.error("SMTP delivery failed to %s: %s", to_email, exc)
        if getattr(exc, "errno", None) == 101 or "network is unreachable" in str(exc).lower():
            raise EmailDeliveryError(
                "Outbound SMTP is blocked on this host ([Errno 101] Network is unreachable). "
                "Set BREVO_API_KEY (or RESEND_API_KEY) in your server environment to send emails over HTTPS."
            ) from exc
        raise EmailDeliveryError(f"Failed to send email: {exc}") from exc
    except Exception as exc:
        logger.error("SMTP delivery failed to %s: %s", to_email, exc)
        raise EmailDeliveryError(f"Failed to send email: {exc}") from exc


async def send_email(to_email: str, subject: str, plain_body: str, html_body: str) -> None:
    """Send an email via Brevo HTTPS API, Resend HTTPS API, or SMTP fallback."""
    if is_brevo_configured():
        await _send_via_brevo(to_email, subject, plain_body, html_body)
        return
    if is_resend_configured():
        await _send_via_resend(to_email, subject, plain_body, html_body)
        return
    if is_smtp_configured():
        await asyncio.to_thread(_send_smtp_sync, to_email, subject, plain_body, html_body)
        return
    raise EmailConfigError(
        "Email service is not configured. Set BREVO_API_KEY (recommended for Render Free) "
        "or RESEND_API_KEY, or SMTP_HOST/PORT/USERNAME/PASSWORD/FROM_EMAIL."
    )


async def send_otp_email(to_email: str, user_name: str, otp_code: str) -> None:
    """Send the 6-digit account verification OTP email."""
    safe_name = html.escape(user_name.strip() or "Commuter")
    subject = "Verify Your HydraTransit AI Account"
    plain_body = (
        f"Hello {user_name},\n\n"
        f"Welcome to HydraTransit AI! Your 6-digit email verification code is:\n\n"
        f"    {otp_code}\n\n"
        f"This OTP expires in 5 minutes.\n"
        f"Security warning: Never share this verification code with anyone. HydraTransit AI staff will never ask for it.\n"
    )
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:520px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:16px;background:#ffffff;color:#0f172a;">
      <div style="display:flex;align-items:center;gap:10px;margin-bottom:16px;">
        <span style="display:inline-block;background:#4f46e5;color:#fff;font-weight:800;padding:8px 12px;border-radius:10px;">HT</span>
        <span style="font-size:18px;font-weight:800;">HydraTransit AI</span>
      </div>
      <h2 style="margin:0 0 8px 0;font-size:20px;">Verify Your Email Address</h2>
      <p style="margin:0 0 16px 0;font-size:14px;color:#334155;">Hello <strong>{safe_name}</strong>, use the six-digit OTP below to activate your HydraTransit AI commuter account:</p>
      <div style="text-align:center;margin:20px 0;padding:16px;background:#eef2ff;border:1px solid #c7d2fe;border-radius:12px;">
        <span style="font-size:28px;font-weight:800;letter-spacing:6px;color:#3730a3;">{html.escape(otp_code)}</span>
      </div>
      <p style="margin:0 0 10px 0;font-size:13px;color:#475569;"><strong>Expiration notice:</strong> This code is valid for <strong>5 minutes</strong>.</p>
      <p style="margin:0;padding:10px 12px;background:#fff7ed;border:1px solid #fed7aa;border-radius:10px;font-size:12px;color:#9a3412;">
        <strong>Security Warning:</strong> Never share this OTP with anyone. HydraTransit AI will never ask for your verification code.
      </p>
    </div>
    """
    await send_email(to_email, subject, plain_body, html_body)


async def send_journey_reminder_email(
    to_email: str,
    user_name: str,
    *,
    source_name: str,
    dest_name: str,
    departure_display: str,
    duration_mins: int,
    fare_inr: float,
    transfers: int,
    instructions: Iterable[str],
    reopen_url: str,
    minutes_before: int,
) -> None:
    """Send Automation 1 smart journey reminder email."""
    subject = "Your HydraTransit AI Journey Reminder"
    steps_list = [s.strip() for s in instructions if s and s.strip()]
    plain_steps = "\n".join(f"  {i+1}. {st}" for i, st in enumerate(steps_list)) or "  Open your saved trip in HydraTransit AI."
    plain_body = (
        f"Hello {user_name},\n\n"
        f"Your saved journey departs in {minutes_before} minutes:\n"
        f"- Route: {source_name} -> {dest_name}\n"
        f"- Departure (IST): {departure_display}\n"
        f"- Estimated Duration: {duration_mins} mins\n"
        f"- Estimated Fare: INR {int(round(fare_inr))}\n"
        f"- Interchanges: {transfers}\n\n"
        f"Journey Instructions:\n{plain_steps}\n\n"
        f"Reopen Journey: {reopen_url}\n"
    )
    html_steps = "".join(f"<li style='margin-bottom:6px;'>{html.escape(st)}</li>" for st in steps_list)
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;padding:24px;border:1px solid #e2e8f0;border-radius:16px;background:#ffffff;color:#0f172a;">
      <div style="font-size:16px;font-weight:800;color:#4f46e5;margin-bottom:8px;">HydraTransit AI · Departure Reminder ({minutes_before} mins before)</div>
      <h2 style="margin:0 0 12px 0;font-size:19px;">{html.escape(source_name)} → {html.escape(dest_name)}</h2>
      <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:14px;font-size:13px;line-height:1.6;">
        <div><strong>Source Station:</strong> {html.escape(source_name)}</div>
        <div><strong>Destination Station:</strong> {html.escape(dest_name)}</div>
        <div><strong>Departure Time (Asia/Kolkata):</strong> {html.escape(departure_display)}</div>
        <div><strong>Estimated Duration:</strong> {duration_mins} mins</div>
        <div><strong>Estimated Fare:</strong> ₹{int(round(fare_inr))}</div>
        <div><strong>Interchanges:</strong> {transfers}</div>
      </div>
      <h3 style="margin:16px 0 8px 0;font-size:14px;">Step-by-Step Instructions</h3>
      <ol style="margin:0;padding-left:20px;font-size:13px;color:#334155;">{html_steps}</ol>
      <div style="margin-top:20px;">
        <a href="{html.escape(reopen_url)}" style="display:inline-block;background:#4f46e5;color:#fff;text-decoration:none;font-weight:700;font-size:13px;padding:10px 18px;border-radius:10px;">
          Reopen Saved Journey
        </a>
      </div>
    </div>
    """
    await send_email(to_email, subject, plain_body, html_body)


async def send_disruption_alert_email(
    to_email: str,
    user_name: str,
    *,
    affected_service: str,
    affected_target: str,
    disruption_description: str,
    expected_impact: str,
    original_journey: str,
    suggested_alternative: str,
    alternative_url: str,
) -> None:
    """Send Automation 2 transport disruption alert email."""
    subject = "Important Update About Your HydraTransit AI Journey"
    plain_body = (
        f"Hello {user_name},\n\n"
        f"A transport disruption may affect your upcoming saved journey.\n"
        f"- Affected Service: {affected_service}\n"
        f"- Affected Route/Station: {affected_target}\n"
        f"- Description: {disruption_description}\n"
        f"- Expected Impact: {expected_impact}\n"
        f"- Original Journey: {original_journey}\n"
        f"- Suggested Alternative: {suggested_alternative}\n\n"
        f"View Alternative Route on Google Maps: {alternative_url}\n"
    )
    html_body = f"""
    <div style="font-family:Inter,Arial,sans-serif;max-width:560px;margin:0 auto;padding:24px;border:1px solid #fecdd3;border-radius:16px;background:#ffffff;color:#0f172a;">
      <div style="font-size:14px;font-weight:800;color:#be123c;margin-bottom:8px;">HydraTransit AI · Transport Disruption Alert</div>
      <h2 style="margin:0 0 12px 0;font-size:18px;">Important Update About Your Saved Journey</h2>
      <div style="background:#fff1f2;border:1px solid #fecdd3;border-radius:12px;padding:14px;font-size:13px;line-height:1.6;">
        <div><strong>Affected Service:</strong> {html.escape(affected_service)}</div>
        <div><strong>Affected Station / Route:</strong> {html.escape(affected_target)}</div>
        <div><strong>Disruption Details:</strong> {html.escape(disruption_description)}</div>
        <div><strong>Expected Impact:</strong> {html.escape(expected_impact)}</div>
      </div>
      <div style="margin-top:14px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:14px;font-size:13px;line-height:1.6;">
        <div><strong>Original Journey:</strong> {html.escape(original_journey)}</div>
        <div><strong>Suggested Alternative (Dijkstra):</strong> {html.escape(suggested_alternative)}</div>
      </div>
      <div style="margin-top:18px;">
        <a href="{html.escape(alternative_url)}" style="display:inline-block;background:#0f172a;color:#fff;text-decoration:none;font-weight:700;font-size:13px;padding:10px 18px;border-radius:10px;">
          View Alternative Route on Google Maps
        </a>
      </div>
    </div>
    """
    await send_email(to_email, subject, plain_body, html_body)
