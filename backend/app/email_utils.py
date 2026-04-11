"""
Email utility using stdlib smtplib — no extra dependencies.
Configure via environment variables:
  SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, APP_URL
  SMTP_USE_SSL=true  — force SSL (port 465 style); auto-detected if SMTP_PORT=465
If SMTP is not configured the reset token is printed to the server log (useful for dev).
"""
import os
import smtplib
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)


def send_password_reset_email(to_email: str, token: str, display_name: str) -> bool:
    # Read env vars at call-time so Railway runtime injection is always picked up
    host      = os.getenv("SMTP_HOST", "")
    port      = int(os.getenv("SMTP_PORT", "587"))
    user      = os.getenv("SMTP_USER", "")
    password  = os.getenv("SMTP_PASSWORD", "")
    from_addr = os.getenv("SMTP_FROM", "") or user
    app_url   = os.getenv("APP_URL", "http://localhost:8000").rstrip("/")
    use_ssl   = port == 465 or os.getenv("SMTP_USE_SSL", "").lower() == "true"

    reset_url = f"{app_url}/?reset_token={token}"

    if not host or not user:
        # Dev fallback: log the link so the admin can use it manually
        logger.warning(
            "SMTP not configured. Password reset link for %s:\n%s",
            to_email,
            reset_url,
        )
        return True  # Return True so the API doesn't expose that SMTP is missing

    msg = MIMEMultipart("alternative")
    msg["Subject"] = "Here I Stand – Password Reset"
    msg["From"] = from_addr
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
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=15) as server:
                server.login(user, password)
                server.sendmail(from_addr, to_email, msg.as_string())
        else:
            with smtplib.SMTP(host, port, timeout=15) as server:
                server.starttls()
                server.login(user, password)
                server.sendmail(from_addr, to_email, msg.as_string())
        logger.info("Password reset email sent to %s (ssl=%s, host=%s, port=%s)", to_email, use_ssl, host, port)
        return True
    except Exception as e:
        logger.error(
            "SMTP error sending to %s — ssl=%s host=%s port=%s user=%s — %s: %s",
            to_email, use_ssl, host, port, user, type(e).__name__, e,
        )
        return False


def smtp_config_summary() -> dict:
    """Return current SMTP config (without password) for diagnostic purposes."""
    host    = os.getenv("SMTP_HOST", "")
    port    = int(os.getenv("SMTP_PORT", "587"))
    user    = os.getenv("SMTP_USER", "")
    use_ssl = port == 465 or os.getenv("SMTP_USE_SSL", "").lower() == "true"
    return {
        "host": host or "(not set)",
        "port": port,
        "user": user or "(not set)",
        "use_ssl": use_ssl,
        "configured": bool(host and user),
    }
