"""Automated SMTP email sender with PDF attachment and rate limiting."""

from __future__ import annotations

import smtplib
import time
from email.message import EmailMessage
from pathlib import Path

from src.config import Settings


def send_application_email(
    settings: Settings,
    to_email: str,
    subject: str,
    body: str,
    attachment_path: Path | None = None,
    dry_run: bool = False,
    delay_seconds: float = 2.0,
) -> tuple[bool, str]:
    """Send an application email via SMTP with optional tailored CV PDF attachment."""
    if not to_email or "@" not in to_email:
        return False, "No valid recipient email address."

    if dry_run:
        return True, f"[DRY RUN] Would send email to {to_email} with subject '{subject}'"

    if not (settings.smtp_user and settings.smtp_password):
        return False, "SMTP_USER or SMTP_PASSWORD is not configured in .env."

    msg = EmailMessage()
    sender_display = f"{settings.sender_name} <{settings.smtp_user}>" if settings.sender_name else settings.smtp_user
    msg["From"] = sender_display
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    if attachment_path and attachment_path.exists():
        data = attachment_path.read_bytes()
        msg.add_attachment(
            data,
            maintype="application",
            subtype="pdf",
            filename=attachment_path.name,
        )

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)

    if delay_seconds > 0:
        time.sleep(delay_seconds)

    return True, f"Sent to {to_email}"
