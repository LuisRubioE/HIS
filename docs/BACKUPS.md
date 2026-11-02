# Database backups

Backups are a full dump of all user/game data (see `BACKUP_TABLES` in
`backend/app/routers/admin_import.py`), **always encrypted** with a symmetric
key so that an in-app admin can never read the contents.

## One-time setup

1. Generate the key (locally is fine, needs only `cryptography`):

   ```bash
   python scripts/generate_backup_key.py
   ```

2. In Railway → your project → Variables, set on **both** the web service and
   the backup cron service:

   - `BACKUP_ENCRYPTION_KEY` — the value printed above. Keep a safe copy
     (password manager). If it is ever lost AND removed from the environment,
     existing encrypted backups are unrecoverable.

   Keep a copy of the key somewhere safe outside Railway too.

## Manual backup / restore (admin panel)

- **Download backup** streams the encrypted `.json`. It is unreadable without
  the key.
- **Restore from backup** accepts the encrypted file and decrypts it
  server-side (no key needed in the UI). Plaintext backups are also accepted.
- To read a backup outside the app:

  ```bash
  python scripts/decrypt_backup.py his_backup_..._encrypted.json > plain.json
  # key from BACKUP_ENCRYPTION_KEY env, or pass it as a 2nd argument
  ```

## Weekly automated backup (email via Resend)

A one-shot job (`backend/app/backup_job.py`) builds the encrypted backup and
emails it as an attachment. Railway blocks outbound SMTP, so it uses the Resend
HTTP API (the same provider the app already uses for transactional email).

### Railway cron service

Add a **new service** in the same Railway project, from the same repo:

- **Start command:** `cd backend && python -m app.backup_job`
- **Cron schedule:** `0 4 * * 1`  (Mondays 04:00 UTC)
- **Restart policy:** never (it is a one-shot job; it exits 0 on success).

### Environment variables for the cron service

| Variable                | Purpose                                            |
| ----------------------- | -------------------------------------------------- |
| `DATABASE_URL`          | Same Postgres as the web service                   |
| `BACKUP_ENCRYPTION_KEY` | Same key as the web service                        |
| `BACKUP_EMAIL`          | Recipient address for the weekly backup            |
| `RESEND_API_KEY`        | Resend API key (already set for the app)           |
| `RESEND_FROM`           | Verified sender address (already set for the app)  |

The job exits non-zero on failure (missing config, build or send error), so a
failed run shows up as failed in Railway.

### Note on size

The backup is gzip-compressed before it is encrypted (the envelope says
`"compression": "gzip"`; older backups have no such field and still restore).
It includes achievement images (`achievements.image_data`) and every CASTLE
game's journal. Email attachments are capped around 40 MB; the job logs a
warning above 30 MB. If you outgrow that, switch the destination to object
storage (Cloudflare R2 / Backblaze B2 / S3) with retention rules.
