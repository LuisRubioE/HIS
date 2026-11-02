"""
Email utility — Here I Stand
Supports two modes (auto-detected):
  1. Resend HTTP API  — used when RESEND_API_KEY is set, or SMTP_HOST=smtp.resend.com
                        (Railway blocks SMTP ports; HTTP API always works)
  2. Generic SMTP     — fallback for any other provider
     SMTP_USE_SSL=true or SMTP_PORT=465  →  SMTP_SSL (port 465)
     otherwise                           →  STARTTLS (port 587)

Required env vars:
  SMTP_FROM / RESEND_FROM   — verified sender address (e.g. noreply@yourdomain.com)
  RESEND_API_KEY            — Resend API key (re:xxx…)  OR  SMTP_PASSWORD for SMTP
  SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASSWORD  — only for generic SMTP
  APP_URL                   — base URL of the app (for reset links)
"""
import os
import json
import http.client
import ssl
import smtplib
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)


def _build_email_content(to_email: str, display_name: str, reset_url: str, from_addr: str):
    subject = "Here I Stand – Password Reset"
    text = (
        f"Hi {display_name},\n\n"
        f"Reset your password here:\n{reset_url}\n\n"
        "This link expires in 1 hour."
    )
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
</body></html>"""
    return subject, text, html


def _send_via_resend(api_key: str, from_addr: str, to_email: str,
                     subject: str, text: str, html: str) -> bool:
    payload = json.dumps({
        "from": from_addr,
        "to": [to_email],
        "subject": subject,
        "text": text,
        "html": html,
    }).encode()
    try:
        ctx = ssl.create_default_context()
        conn = http.client.HTTPSConnection("api.resend.com", timeout=15, context=ctx)
        conn.request("POST", "/emails", body=payload, headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "resend-python/2.0.0",
            "Accept": "application/json",
        })
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        if resp.status in (200, 201):
            data = json.loads(body)
            logger.info("Resend API: email sent to %s, id=%s", to_email, data.get("id"))
            return True
        else:
            logger.error("Resend API HTTP %s sending to %s: %s",
                         resp.status, to_email, body.decode(errors="replace"))
            return False
    except Exception as e:
        logger.error("Resend API error sending to %s — %s: %s", to_email, type(e).__name__, e)
        return False


def _send_via_smtp(host: str, port: int, user: str, password: str,
                   from_addr: str, to_email: str,
                   subject: str, text: str, html: str) -> bool:
    use_ssl = port == 465 or os.getenv("SMTP_USE_SSL", "").lower() == "true"
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_email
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
        logger.info("SMTP email sent to %s (ssl=%s, host=%s:%s)", to_email, use_ssl, host, port)
        return True
    except Exception as e:
        logger.error(
            "SMTP error sending to %s — ssl=%s host=%s port=%s — %s: %s",
            to_email, use_ssl, host, port, type(e).__name__, e,
        )
        return False


def send_password_reset_email(to_email: str, token: str, display_name: str) -> bool:
    app_url   = os.getenv("APP_URL", "http://localhost:8000").rstrip("/")
    reset_url = f"{app_url}/?reset_token={token}"

    # Determine sender address
    from_addr = (
        os.getenv("RESEND_FROM")
        or os.getenv("SMTP_FROM")
        or os.getenv("SMTP_USER")
        or ""
    )

    subject, text, html = _build_email_content(to_email, display_name, reset_url, from_addr)

    # --- Mode 1: Resend HTTP API ---
    resend_key = os.getenv("RESEND_API_KEY") or (
        os.getenv("SMTP_PASSWORD")
        if os.getenv("SMTP_HOST", "").lower() == "smtp.resend.com"
        else ""
    )
    if resend_key:
        if not from_addr:
            logger.error("RESEND_FROM (or SMTP_FROM) env var not set — cannot send email")
            return False
        return _send_via_resend(resend_key, from_addr, to_email, subject, text, html)

    # --- Mode 2: Generic SMTP ---
    host     = os.getenv("SMTP_HOST", "")
    port     = int(os.getenv("SMTP_PORT") or "587")
    user     = os.getenv("SMTP_USER", "")
    password = os.getenv("SMTP_PASSWORD", "")

    if not host or not user:
        # Never log the reset URL/token — it is an account-takeover credential.
        logger.warning(
            "SMTP not configured — password reset email for %s was NOT sent.", to_email
        )
        return True  # Don't expose misconfiguration to end users

    return _send_via_smtp(host, port, user, password, from_addr or user,
                          to_email, subject, text, html)


def send_welcome_email(to_email: str, display_name: str, set_password_url: str) -> bool:
    """Send a welcome email to a newly approved member with a link to set their password."""
    from_addr = (
        os.getenv("RESEND_FROM")
        or os.getenv("SMTP_FROM")
        or os.getenv("SMTP_USER")
        or ""
    )

    subject = "Welcome to the IHISF Community Hub"
    text = (
        f"Hi {display_name},\n\n"
        f"Great news — your registration request has been approved!\n\n"
        f"You can now set your password and sign in to the IHISF Community Hub:\n"
        f"{set_password_url}\n\n"
        f"This link expires in 7 days. If you have any questions, contact an administrator.\n\n"
        f"Welcome to the community!"
    )
    html = f"""
<html><body style="font-family:Arial,sans-serif;color:#333;max-width:500px;margin:auto">
  <h2 style="color:#8a6820">Welcome to the IHISF Community Hub</h2>
  <p>Hi <strong>{display_name}</strong>,</p>
  <p>Great news — your registration request has been <strong>approved</strong>!</p>
  <p>Click the button below to set your password and access the community hub:</p>
  <p style="margin:2rem 0">
    <a href="{set_password_url}"
       style="background:#8a6820;color:#fff;padding:12px 24px;border-radius:4px;text-decoration:none;font-weight:bold">
      Set my password
    </a>
  </p>
  <p style="color:#999;font-size:0.85rem">
    This link expires in 7 days. If you have any questions, please contact an administrator.
  </p>
  <p>Welcome to the community!</p>
</body></html>"""

    # --- Mode 1: Resend HTTP API ---
    resend_key = os.getenv("RESEND_API_KEY") or (
        os.getenv("SMTP_PASSWORD")
        if os.getenv("SMTP_HOST", "").lower() == "smtp.resend.com"
        else ""
    )
    if resend_key:
        if not from_addr:
            logger.error("RESEND_FROM (or SMTP_FROM) env var not set — cannot send welcome email")
            return False
        return _send_via_resend(resend_key, from_addr, to_email, subject, text, html)

    # --- Mode 2: Generic SMTP ---
    host     = os.getenv("SMTP_HOST", "")
    port     = int(os.getenv("SMTP_PORT") or "587")
    user     = os.getenv("SMTP_USER", "")
    password = os.getenv("SMTP_PASSWORD", "")

    if not host or not user:
        # Never log the set-password URL/token — it is a credential.
        logger.warning(
            "SMTP not configured — welcome email for %s was NOT sent.", to_email
        )
        return True  # Don't expose misconfiguration to end users

    return _send_via_smtp(host, port, user, password, from_addr or user,
                          to_email, subject, text, html)


def send_test_email_via_smtp(
    host: str,
    port: int,
    user: str,
    password: str,
    from_addr: str,
    to_email: str,
    use_ssl: bool,
    subject: str = "Here I Stand – SMTP test",
    text: str | None = None,
    html: str | None = None,
) -> dict:
    """Send a one-off SMTP test email. Returns a diagnostic dict (no exceptions raised).

    Used by the admin SMTP-test endpoint. Independent of env vars so the form values
    can be tested in isolation without affecting the live Resend configuration.
    """
    text = text or (
        "This is a test email sent from the Here I Stand admin panel.\n\n"
        f"If you can read this, SMTP is working from {host}:{port} (ssl={use_ssl})."
    )
    html = html or f"""
<html><body style="font-family:Arial,sans-serif;color:#333;max-width:500px;margin:auto">
  <h2 style="color:#8a6820">SMTP test — Here I Stand</h2>
  <p>This is a test email sent from the admin panel.</p>
  <p>If you can read this, SMTP is working from
     <code>{host}:{port}</code> (ssl={use_ssl}).</p>
</body></html>"""

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_email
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
        logger.info("SMTP test OK → %s via %s:%s (ssl=%s)", to_email, host, port, use_ssl)
        return {"success": True, "message": f"Email sent to {to_email}"}
    except smtplib.SMTPAuthenticationError as e:
        return {"success": False, "error": "auth_failed",
                "message": f"Authentication failed: {e.smtp_code} {e.smtp_error.decode(errors='replace') if isinstance(e.smtp_error, bytes) else e.smtp_error}"}
    except smtplib.SMTPConnectError as e:
        return {"success": False, "error": "connect_failed",
                "message": f"Could not connect to {host}:{port} — {e}"}
    except smtplib.SMTPServerDisconnected as e:
        return {"success": False, "error": "disconnected",
                "message": f"Server disconnected: {e}"}
    except smtplib.SMTPException as e:
        return {"success": False, "error": "smtp_error",
                "message": f"{type(e).__name__}: {e}"}
    except (TimeoutError, OSError) as e:
        return {"success": False, "error": "network_error",
                "message": f"{type(e).__name__}: {e} (Railway likely blocks outbound SMTP ports)"}
    except Exception as e:
        return {"success": False, "error": "unexpected",
                "message": f"{type(e).__name__}: {e}"}


def _resend_key() -> str:
    """Resolve the Resend API key from env (direct key or SMTP-as-Resend)."""
    return os.getenv("RESEND_API_KEY") or (
        os.getenv("SMTP_PASSWORD")
        if os.getenv("SMTP_HOST", "").lower() == "smtp.resend.com"
        else ""
    )


def send_backup_email(to_email: str, filename: str, content: bytes) -> bool:
    """
    Email an encrypted backup file as an attachment via the Resend HTTP API.

    Railway blocks outbound SMTP ports, so this uses Resend's HTTP API only.
    Returns True on success. The attachment is already encrypted upstream.
    """
    import base64 as _b64

    api_key = _resend_key()
    from_addr = os.getenv("RESEND_FROM") or os.getenv("SMTP_FROM") or os.getenv("SMTP_USER") or ""
    if not api_key or not from_addr:
        logger.error("Cannot send backup email: RESEND_API_KEY and RESEND_FROM/SMTP_FROM must be set")
        return False

    size_mb = len(content) / (1024 * 1024)
    subject = f"HIS weekly backup — {filename}"
    text = (
        "Attached is the latest encrypted HIS database backup.\n\n"
        f"File: {filename}\nSize: {size_mb:.1f} MB\n\n"
        "It is encrypted with BACKUP_ENCRYPTION_KEY. Decrypt with "
        "scripts/decrypt_backup.py or restore it directly in the admin panel."
    )
    payload = json.dumps({
        "from": from_addr,
        "to": [to_email],
        "subject": subject,
        "text": text,
        "attachments": [{
            "filename": filename,
            "content": _b64.b64encode(content).decode("ascii"),
        }],
    }).encode()

    try:
        ctx = ssl.create_default_context()
        # a large attachment takes a while to upload
        conn = http.client.HTTPSConnection("api.resend.com", timeout=180, context=ctx)
        conn.request("POST", "/emails", body=payload, headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "resend-python/2.0.0",
            "Accept": "application/json",
        })
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        if resp.status in (200, 201):
            logger.info("Backup email sent to %s (%s, %.1f MB)", to_email, filename, size_mb)
            return True
        logger.error("Resend API HTTP %s sending backup to %s: %s",
                     resp.status, to_email, body.decode(errors="replace"))
        return False
    except Exception as e:
        logger.error("Resend API error sending backup to %s — %s: %s",
                     to_email, type(e).__name__, e)
        return False


def smtp_config_summary() -> dict:
    """Return current email config (no secrets) for diagnostic purposes."""
    resend_key  = os.getenv("RESEND_API_KEY", "")
    smtp_host   = os.getenv("SMTP_HOST", "")
    smtp_port   = int(os.getenv("SMTP_PORT", "587"))
    smtp_user   = os.getenv("SMTP_USER", "")
    is_resend   = bool(resend_key) or smtp_host.lower() == "smtp.resend.com"
    from_addr   = os.getenv("RESEND_FROM") or os.getenv("SMTP_FROM") or smtp_user

    if is_resend:
        return {
            "mode": "resend_http_api",
            "from": from_addr or "(not set)",
            "api_key_set": bool(resend_key or os.getenv("SMTP_PASSWORD")),
            "configured": bool(from_addr),
        }
    return {
        "mode": "smtp",
        "host": smtp_host or "(not set)",
        "port": smtp_port,
        "user": smtp_user or "(not set)",
        "use_ssl": smtp_port == 465 or os.getenv("SMTP_USE_SSL", "").lower() == "true",
        "configured": bool(smtp_host and smtp_user),
    }
