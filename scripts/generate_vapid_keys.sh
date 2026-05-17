#!/usr/bin/env bash
# Generate a VAPID key pair for Web Push notifications.
# Run once and store the output in Railway env vars:
#   VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, VAPID_SUBJECT (mailto:you@example.com)
#
# Note: rotating these invalidates ALL existing push subscriptions.
set -euo pipefail

TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT

openssl ecparam -name prime256v1 -genkey -noout -out "$TMP"

echo "VAPID_PRIVATE_KEY=$(openssl ec -in "$TMP" -outform DER 2>/dev/null \
  | tail -c +8 | head -c 32 | base64 | tr '/+' '_-' | tr -d '=\n')"
echo
echo "VAPID_PUBLIC_KEY=$(openssl ec -in "$TMP" -pubout -outform DER 2>/dev/null \
  | tail -c 65 | base64 | tr '/+' '_-' | tr -d '=\n')"
echo
echo "VAPID_SUBJECT=mailto:admin@yourdomain.com"
