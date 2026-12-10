"""Automated SMTP email sender with allowlisted hosts, header sanitization, and safe error handling."""

from __future__ import annotations

import smtplib
import time
from email.message import EmailMessage
from pathlib import Path

from src.config import Settings

ALLOWED_SMTP_HOSTS = {
    "smtp.gmail.com",
    "smtp.office365.com",
    "smtp-mail.outlook.com",
    "smtp.mail.yahoo.com",
    "smtp.zoho.com",
}


def _clean_header(value: str) -> str:
    return value.replace("\r", " ").replace("\n", " ").strip()


def send_application_email(
    settings: Settings,
    to_email: str,
    subject: str,
    body: str,
    attachment_path: Path | None = None,
    dry_run: bool = False,
    delay_seconds: float = 2.0,
) -> tuple[bool, str]:
    """Send an application email via allowlisted SMTP with optional tailored CV PDF attachment."""
    clean_to = _clean_header(to_email or "")
    if not clean_to or "@" not in clean_to:
        return False, "No valid recipient email address."

    if dry_run:
        return True, f"[DRY RUN] Would send email to {clean_to} with subject '{_clean_header(subject)}'"

    host = (settings.smtp_host or "").strip().lower()
    if host not in ALLOWED_SMTP_HOSTS:
        return False, f"Unsupported SMTP host '{host}'. Allowed: {', '.join(sorted(ALLOWED_SMTP_HOSTS))}."

    if not (settings.smtp_user and settings.smtp_password):
        return False, "Email or App Password is not configured in the sidebar."

    msg = EmailMessage()
    clean_sender = _clean_header(settings.sender_name or "")
    clean_user = _clean_header(settings.smtp_user)
    msg["From"] = f"{clean_sender} <{clean_user}>" if clean_sender else clean_user
    msg["To"] = clean_to
    msg["Subject"] = _clean_header(subject)
    msg.set_content(body)

    if attachment_path and attachment_path.exists():
        data = attachment_path.read_bytes()
        msg.add_attachment(
            data,
            maintype="application",
            subtype="pdf",
            filename=attachment_path.name,
        )

    try:
        with smtplib.SMTP(host, int(settings.smtp_port), timeout=20) as server:
            server.starttls()
            server.login(clean_user, settings.smtp_password)
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        return False, "Authentication failed: check your email and 16-character Gmail App Password."
    except Exception as exc:
        return False, f"Email delivery failed ({type(exc).__name__})."

    if delay_seconds > 0:
        time.sleep(delay_seconds)

    return True, f"Sent to {clean_to}"
