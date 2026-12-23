"""Low-level delivery adapters. Email goes through SMTP (mailhog locally). SMS is only used for
pending fee reminders; the default provider just logs the message so everything can be tested
locally. To plug in a real SMS provider later, add a branch in `send_sms` and set SMS_PROVIDER."""
import logging
from email.message import EmailMessage

import aiosmtplib

from app.core.config import settings

log = logging.getLogger("messaging")


async def send_email(to: str, subject: str, body: str) -> tuple[bool, str | None]:
    """Returns (ok, error). Never raises: delivery problems must not break a request."""
    if not settings.email_enabled:
        log.info("EMAIL disabled | to=%s | %s", to, subject)
        return True, None
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        await aiosmtplib.send(
            msg, hostname=settings.smtp_host, port=settings.smtp_port, timeout=5
        )
        return True, None
    except Exception as exc:  # noqa: BLE001
        log.warning("EMAIL failed | to=%s | %s | %s", to, subject, exc)
        return False, str(exc)[:300]


async def send_sms(phone: str, text: str) -> tuple[bool, str | None]:
    """SMS is used only for pending fee reminders."""
    provider = settings.sms_provider
    if provider == "console":
        log.info("SMS (console provider) | to=%s | %s", phone, text)
        print(f"[SMS console] to={phone}: {text}")
        return True, None
    return False, f"SMS provider '{provider}' is not configured"
