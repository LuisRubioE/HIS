"""
Email utility using stdlib smtplib — no extra dependencies.
Configure via environment variables:
  SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, APP_URL
If SMTP is not configured the reset token is printed to the server log (useful for dev).
"""
import os
import smtplib
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
APP_URL = os.getenv("APP_URL", "http://localhost:8000").rstrip("/")


def send_password_reset_email(to_email: str, token: str, display_name: str) -> bool:
    reset_url = f"{APP_URL}/?reset_token={token}"

    if not SMTP_HOST or not SMTP_USER:
        # Dev fallback: log the link so the admin can use it manually
        logger.warning(
            "SMTP not configured. Password reset link for %s:\n%s",
            to_email,
            reset_url,
        )
        return True  # Return True so the API doesn't expose that SMTP is missing

    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Here I Stand – Password Reset"
    msg["From"] = SMTP_FROM
    msg["To"] = to_email

    text = f"Hi {display_name},\n\nReset your password here:\n{reset_url}\n\nThis link expires in 1 hour."
    html = f"""
    <html><body style="font-family:Arial,sans-serif;color:#333;max-width:500px;margin:auto">
      <h2 style="color:#8a6820">Here I Stand – Password Reset</h2>
      <p>Hi <strong>{display_name}</strong>,</p>
      <p>Someone requested a password reset for your account. Click the button below:</p>
      <p style="margin:2rem 0">
        <a href="{reset_url}"
           style="background:#8a6820;color:#fff;padding:12px 24px;border-radius:4px;text-decoration:none;font-weight:bold">
          Reset my password
        </a>
      </p>
      <p style="color:#999;font-size:0.85rem">
        This link expires in 1 hour. If you didn't request this, ignore this email.
      </p>
    </body></html>
    """

    msg.attach(MIMEText(text, "plain"))
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(SMTP_FROM, to_email, msg.as_string())
        return True
    except Exception as e:
        logger.error("Failed to send password reset email to %s: %s", to_email, e)
        return False
