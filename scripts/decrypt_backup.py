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

# Must match _KDF_ITERATIONS in backend/app/routers/admin_import.py. The salt is
# no longer fixed — it is generated per backup and stored in the envelope.
_KDF_ITERATIONS = 200_000


def decrypt(envelope: dict, raw_key: str) -> bytes:
    from cryptography.fernet import Fernet
    salt_b64 = envelope.get("salt")
    if salt_b64:
        # Passphrase-derived key: re-derive with the salt stored in the envelope.
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        iterations = int(envelope.get("kdf_iterations", _KDF_ITERATIONS))
        dk = hashlib.pbkdf2_hmac("sha256", raw_key.encode("utf-8"), salt, iterations)
        key = base64.urlsafe_b64encode(dk)
    else:
        # No salt → raw_key is a ready Fernet key.
        key = raw_key.encode("ascii")
    data = Fernet(key).decrypt(envelope["payload"].encode("ascii"))
    if envelope.get("compression") == "gzip":   # backups from late 2026 on are compressed
        import gzip
        data = gzip.decompress(data)
    return data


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
