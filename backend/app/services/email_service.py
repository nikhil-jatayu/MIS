from __future__ import annotations

import logging
import smtplib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from email.message import EmailMessage
from email.utils import formataddr
from html import escape
from typing import Literal
from zoneinfo import ZoneInfo

from app.core.config import settings

logger = logging.getLogger(__name__)

PasswordChangeReason = Literal["self", "reset_link", "admin"]


class EmailDeliveryError(RuntimeError):
    """Raised when an outbound email cannot be delivered."""


@dataclass(frozen=True)
class AlertEmailItem:
    message: str
    alert_date: date


def email_configured() -> bool:
    """True when an SMTP relay and sender address are configured."""
    return bool(settings.smtp_host and settings.smtp_from_email)


def _require_configuration() -> None:
    if not email_configured():
        raise EmailDeliveryError("SMTP_HOST and SMTP_FROM_EMAIL must be configured")


def _build_message(
    *,
    recipient: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((settings.smtp_from_name, settings.smtp_from_email or ""))
    message["To"] = recipient
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")
    return message


def _deliver(message: EmailMessage) -> None:
    try:
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            ) as server:
                if settings.smtp_username:
                    server.login(settings.smtp_username, settings.smtp_password or "")
                server.send_message(message)
        else:
            with smtplib.SMTP(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            ) as server:
                server.ehlo()
                if settings.smtp_starttls:
                    server.starttls()
                    server.ehlo()
                if settings.smtp_username:
                    server.login(settings.smtp_username, settings.smtp_password or "")
                server.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        logger.exception("SMTP delivery failed")
        raise EmailDeliveryError("Unable to deliver email") from exc


def _local_timestamp() -> str:
    return datetime.now(ZoneInfo(settings.scheduler_timezone)).strftime(
        "%d %b %Y, %I:%M %p %Z"
    )


def send_password_reset_email(*, recipient: str, reset_url: str) -> None:
    """Send a reset link through the configured SMTP relay."""
    _require_configuration()

    minutes = settings.password_reset_token_expire_minutes
    message = EmailMessage()
    message["Subject"] = "Reset your MIS password"
    message["From"] = formataddr((settings.smtp_from_name, settings.smtp_from_email or ""))
    message["To"] = recipient
    message.set_content(
        "A password reset was requested for your MIS account.\n\n"
        f"Open this one-time link to choose a new password: {reset_url}\n\n"
        f"The link expires in {minutes} minutes and can only be used once.\n"
        "If you did not request this change, you can ignore this email."
    )
    safe_reset_url = escape(reset_url, quote=True)
    message.add_alternative(
        "<p>A password reset was requested for your MIS account.</p>"
        f'<p><a href="{safe_reset_url}">Reset your MIS password</a></p>'
        f"<p>This one-time link expires in {minutes} minutes.</p>"
        "<p>If you did not request this change, you can ignore this email.</p>",
        subtype="html",
    )
    _deliver(message)


_PASSWORD_CHANGE_COPY: dict[PasswordChangeReason, tuple[str, str]] = {
    "self": (
        "Your MIS password was changed",
        "Your MIS password was changed successfully.",
    ),
    "reset_link": (
        "Your MIS password was reset",
        "Your MIS password was reset using the one-time link you requested.",
    ),
    "admin": (
        "Your MIS password was reset by an administrator",
        "An administrator reset your MIS password. Sign in with the temporary "
        "password you were given; you will be asked to set a new password.",
    ),
}


def send_password_changed_email(*, recipient: str, changed_via: PasswordChangeReason) -> None:
    """Confirm a completed password change so unexpected resets are noticed."""
    _require_configuration()

    subject, summary = _PASSWORD_CHANGE_COPY[changed_via]
    moment = _local_timestamp()
    text = (
        f"{summary}\n\n"
        f"When: {moment}\n\n"
        "If you did not expect this change, contact your MIS administrator immediately."
    )
    html = (
        f"<p>{escape(summary)}</p>"
        f"<p><strong>When:</strong> {escape(moment)}</p>"
        "<p>If you did not expect this change, contact your MIS administrator immediately.</p>"
    )
    _deliver(
        _build_message(
            recipient=recipient,
            subject=subject,
            text_body=text,
            html_body=html,
        )
    )


def send_alert_digest_email(
    *,
    recipient: str,
    recipient_name: str,
    alerts: Sequence[AlertEmailItem],
    alerts_url: str,
) -> None:
    """Send one digest of escalated alerts to a recipient."""
    _require_configuration()

    count = len(alerts)
    noun = "alert" if count == 1 else "alerts"
    greeting = f"Hello {recipient_name},"
    lines = [
        greeting,
        "",
        f"The daily Time Counter found {count} delayed project {noun}:",
        "",
    ]
    lines.extend(f"- {item.message} ({item.alert_date.isoformat()})" for item in alerts)
    lines.extend(
        [
            "",
            f"Open the alert center: {alerts_url}",
            "",
            "Alerts remain available in the MIS app.",
        ]
    )
    items_html = "".join(
        f"<li>{escape(item.message)} <span>({item.alert_date.isoformat()})</span></li>"
        for item in alerts
    )
    html = (
        f"<p>{escape(greeting)}</p>"
        f"<p>The daily Time Counter found {count} delayed project {noun}:</p>"
        f"<ul>{items_html}</ul>"
        f'<p><a href="{escape(alerts_url, quote=True)}">Open the alert center</a></p>'
        "<p>Alerts remain available in the MIS app.</p>"
    )
    _deliver(
        _build_message(
            recipient=recipient,
            subject=f"MIS: {count} delayed project {noun}",
            text_body="\n".join(lines),
            html_body=html,
        )
    )
