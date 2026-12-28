"""Transactional email service supporting console (dev), SMTP, and Resend (prod)."""

from email.message import EmailMessage
import logging
import smtplib

from flask import current_app
import requests

logger = logging.getLogger(__name__)


def send_email(to_email: str, subject: str, text_body: str, html_body: str | None = None) -> bool:
    provider = current_app.config.get("EMAIL_PROVIDER", "console")
    sender = current_app.config.get("EMAIL_FROM", "noreply@lumoraexchange.com")

    if provider == "console":
        logger.info("[EMAIL:CONSOLE] To=%s | Subject=%s\n%s", to_email, subject, text_body)
        if current_app.config.get("DEBUG") and not current_app.config.get("TESTING"):
            print(
                f"\n--- [DEV EMAIL] To: {to_email} | Subject: {subject} ---\n{text_body}\n---\n",
                flush=True,
            )
        return True

    if provider == "resend":
        api_key = current_app.config.get("RESEND_API_KEY", "")
        if not api_key:
            logger.error("EMAIL_PROVIDER=resend but RESEND_API_KEY is missing.")
            return False
        payload = {
            "from": sender,
            "to": [to_email],
            "subject": subject,
            "text": text_body,
        }
        if html_body:
            payload["html"] = html_body
        try:
            resp = requests.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
                timeout=10,
            )
            if 200 <= resp.status_code < 300:
                return True
            logger.error("Resend email failed (%s): %s", resp.status_code, resp.text[:300])
            return False
        except requests.RequestException as exc:
            logger.error("Resend request error: %s", exc)
            return False

    if provider == "smtp":
        host = current_app.config.get("SMTP_HOST", "")
        port = current_app.config.get("SMTP_PORT", 587)
        user = current_app.config.get("SMTP_USER", "")
        password = current_app.config.get("SMTP_PASSWORD", "")
        use_tls = current_app.config.get("SMTP_USE_TLS", True)
        if not host:
            logger.error("EMAIL_PROVIDER=smtp but SMTP_HOST is missing.")
            return False
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = to_email
        msg.set_content(text_body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")
        try:
            with smtplib.SMTP(host, port, timeout=10) as server:
                if use_tls:
                    server.starttls()
                if user and password:
                    server.login(user, password)
                server.send_message(msg)
            return True
        except Exception as exc:
            logger.error("SMTP email failed: %s", exc)
            return False

    logger.error("Unknown EMAIL_PROVIDER: %s", provider)
    return False
