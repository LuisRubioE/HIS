#!/usr/bin/env python3
"""
Decrypt an encrypted HIS backup file — fully offline.

    pip install cryptography
    python scripts/decrypt_backup.py his_backup_..._encrypted.json > backup_plain.json

The key is read from the BACKUP_ENCRYPTION_KEY environment variable, or pass it
as a second argument:

    python scripts/decrypt_backup.py backup.json "<BACKUP_ENCRYPTION_KEY>" > backup_plain.json

BACKUP_ENCRYPTION_KEY may be a ready Fernet key or any passphrase — the same
value you set on the server.

The resulting plaintext JSON can be inspected, or uploaded to the admin panel's
"Restore from backup".
"""
import base64
import hashlib
import json
import os
import sys

# Must match _KDF_SALT / _KDF_ITERATIONS in backend/app/routers/admin_import.py
_KDF_SALT = b"his-backup-kdf-v1"
_KDF_ITERATIONS = 200_000


def _resolve_fernet_key(raw: str) -> bytes:
    from cryptography.fernet import Fernet
    try:
        Fernet(raw)
        return raw.encode("ascii")
    except Exception:
        dk = hashlib.pbkdf2_hmac("sha256", raw.encode("utf-8"), _KDF_SALT, _KDF_ITERATIONS)
        return base64.urlsafe_b64encode(dk)


def decrypt(envelope: dict, raw_key: str) -> bytes:
    from cryptography.fernet import Fernet
    return Fernet(_resolve_fernet_key(raw_key)).decrypt(envelope["payload"].encode("ascii"))


def main(argv: list) -> int:
    if len(argv) not in (2, 3):
        print(__doc__, file=sys.stderr)
        return 2

    key = (argv[2] if len(argv) == 3 else os.getenv("BACKUP_ENCRYPTION_KEY", "")).strip()
    if not key:
        print("No key given. Pass it as an argument or set BACKUP_ENCRYPTION_KEY.", file=sys.stderr)
        return 2

    with open(argv[1], "rb") as f:
        envelope = json.load(f)
    if envelope.get("format") != "his-backup-encrypted":
        print("This file is not an encrypted HIS backup.", file=sys.stderr)
        return 1

    try:
        plaintext = decrypt(envelope, key)
    except Exception:
        print("Decryption failed: wrong key or corrupted file.", file=sys.stderr)
        return 1

    sys.stdout.buffer.write(plaintext)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
