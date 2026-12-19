import logging
import smtplib
from email.message import EmailMessage

from app.core.config import get_settings

logger = logging.getLogger("campuscare.email")
settings = get_settings()


def send_email(to_email: str, subject: str, body_text: str) -> bool:
    """
    Sends email via SMTP when configured; otherwise logs a notice safely in development.
    Never logs passwords or full tokens in production.
    """
    if not settings.SMTP_HOST:
        if not settings.is_production:
            logger.info("[DEV EMAIL] To=%s | Subject=%s", to_email, subject)
        else:
            logger.warning("SMTP_HOST is not configured; email delivery skipped.")
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.SMTP_FROM_EMAIL
    msg["To"] = to_email
    msg.set_content(body_text)

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
            if settings.SMTP_USE_TLS:
                server.starttls()
            if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.error("Failed to send email via SMTP: %s", type(exc).__name__)
        return False
