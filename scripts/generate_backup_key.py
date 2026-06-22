#!/usr/bin/env python3
"""
Generate a strong random key for encrypting database backups.

You do NOT have to use this: BACKUP_ENCRYPTION_KEY also accepts any passphrase
you choose (the server derives a Fernet key from it). This script is just for
when you want a strong random key instead of a memorable one.

Run this ONCE (locally is fine — it needs nothing but `cryptography`):

    pip install cryptography
    python scripts/generate_backup_key.py

It prints a line you set as an environment variable in your deployment
(Railway -> Variables):

    BACKUP_ENCRYPTION_KEY=...

Every backup download is encrypted with this key, and restore decrypts with
it server-side. In-app admins never see it. Keep a copy somewhere safe (a
password manager): if you lose it AND it is removed from the environment,
existing encrypted backups become unrecoverable.

Inspect a backup offline with: python scripts/decrypt_backup.py
"""
import sys


def main() -> int:
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        print("Missing dependency. Run:  pip install cryptography", file=sys.stderr)
        return 1

    key = Fernet.generate_key().decode("ascii")
    print("Set this in your deployment environment (and keep a safe copy):")
    print()
    print(f"BACKUP_ENCRYPTION_KEY={key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
