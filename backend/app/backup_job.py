"""
Scheduled backup job — builds an encrypted database backup and emails it.

Run as a one-shot command (it builds the backup, sends it, and exits). On
Railway, add a Cron service pointing at this repo with:

    Start command:  cd backend && python -m app.backup_job
    Cron schedule:  0 4 * * 1        (Mondays 04:00 UTC)

Required environment variables (share them with the web service):
    DATABASE_URL            — same Postgres as the app
    BACKUP_ENCRYPTION_KEY   — backup key (scripts/generate_backup_key.py)
    BACKUP_EMAIL            — recipient address for the backup
    RESEND_API_KEY          — Resend API key (Railway blocks SMTP ports)
    RESEND_FROM / SMTP_FROM — verified sender address

Exit codes: 0 = sent, 1 = failure (so Railway marks the run as failed).
"""
import logging
import os
import sys

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("backup_job")

# Resend caps message size around 40 MB; warn before we silently hit it.
_SIZE_WARN_MB = 30


def main() -> int:
    to_email = os.getenv("BACKUP_EMAIL", "").strip()
    if not to_email:
        logger.error("BACKUP_EMAIL is not set — nowhere to send the backup")
        return 1

    from .database import SessionLocal
    from .routers.admin_import import build_encrypted_backup
    from .email_utils import send_backup_email

    db = SessionLocal()
    try:
        filename, content = build_encrypted_backup(db)
    except RuntimeError as e:
        logger.error("Backup not built: %s", e)
        return 1
    except Exception:
        logger.exception("Backup not built: unexpected error")
        return 1
    finally:
        db.close()

    size_mb = len(content) / (1024 * 1024)
    logger.info("Built %s (%.1f MB)", filename, size_mb)
    if size_mb >= _SIZE_WARN_MB:
        logger.warning(
            "Backup is %.1f MB — approaching the email attachment limit. "
            "Consider switching to object storage (R2/B2/S3).", size_mb
        )

    if not send_backup_email(to_email, filename, content):
        logger.error("Failed to email backup to %s", to_email)
        return 1

    logger.info("Weekly backup emailed to %s", to_email)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
