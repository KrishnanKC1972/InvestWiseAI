from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from ..config import settings

logger = logging.getLogger("investwise.mailer")


def smtp_configured() -> bool:
    return bool(settings.smtp_host and settings.smtp_from)


def send_password_reset_email(to_email: str, name: str, reset_url: str) -> bool:
    if not smtp_configured():
        logger.warning("Password reset requested but SMTP is not configured.")
        return False
    minutes = settings.password_reset_expire_minutes
    text = (
        f"Hi {name or 'Investor'},\n\n"
        "We received a request to reset your InvestWise AI password.\n"
        f"Use the link below within {minutes} minutes to choose a new password:\n\n"
        f"{reset_url}\n\n"
        "If you did not request this, you can safely ignore this email. "
        "Your password will not change until the link is used.\n\n"
        "InvestWise AI provides research and education only, not investment advice.\n"
    )
    message = EmailMessage()
    message["Subject"] = "Reset your InvestWise AI password"
    message["From"] = settings.smtp_from
    message["To"] = to_email
    message.set_content(text)
    try:
        if settings.smtp_use_ssl:
            client = smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, timeout=15,
                context=ssl.create_default_context(),
            )
        else:
            client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
        with client:
            if settings.smtp_starttls and not settings.smtp_use_ssl:
                client.starttls(context=ssl.create_default_context())
            if settings.smtp_username:
                client.login(settings.smtp_username, settings.smtp_password)
            client.send_message(message)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("Password reset email failed: %s", type(exc).__name__)
        return False
