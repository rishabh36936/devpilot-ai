"""Outbound email for sign-in codes. SMTP when configured; in development a console fallback logs the code."""

from __future__ import annotations

import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from backend.core.config import Settings
from backend.core.errors import UpstreamError
from backend.observability.logging import get_logger

log = get_logger("mailer")


def _send_smtp(s: Settings, to: str, subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from or s.smtp_user, to, subject
    msg.set_content(body)
    ctx = ssl.create_default_context()
    if s.smtp_port == 465:
        with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=15, context=ctx) as c:
            _login_send(c, s, msg)
    else:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as c:
            if s.smtp_starttls:
                c.starttls(context=ctx)
            _login_send(c, s, msg)


def _login_send(c: smtplib.SMTP, s: Settings, msg: EmailMessage) -> None:
    if s.smtp_user:
        c.login(s.smtp_user, s.smtp_password.get_secret_value())
    c.send_message(msg)


async def send_login_code(s: Settings, to: str, code: str) -> None:
    subject = "Your DevPilot AI sign-in code"
    body = (
        f"Your DevPilot AI sign-in code is: {code}\n\n"
        f"It expires in {s.otp_ttl_s // 60} minutes and can be used once.\n"
        "If you did not request it, you can ignore this email."
    )
    if s.smtp_host:
        try:
            await asyncio.to_thread(_send_smtp, s, to, subject, body)
        except (smtplib.SMTPException, OSError) as e:
            log.error("otp_mail_failed", error=type(e).__name__)
            raise UpstreamError("could not send the sign-in email; try again shortly") from e
        return
    if s.devpilot_env in ("development", "test"):  # never reachable in production (Settings requires SMTP there)
        log.warning("otp_dev_mail", to=to, code=code, note="SMTP_HOST not set: console mailer (development only)")
        return
    raise UpstreamError("email delivery is not configured")
