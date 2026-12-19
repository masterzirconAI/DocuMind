#!/bin/sh
# Generates the two application secrets. Run on the server; nothing is sent anywhere.
#   ./deploy/generate-secrets.sh            → prints them
#   ./deploy/generate-secrets.sh .env.prod  → fills the empty DOCUMIND_SECRET_KEY / DOCUMIND_ENCRYPTION_KEY lines
set -e
SECRET="$(openssl rand -hex 32)"
FERNET="$(openssl rand -base64 32 | tr '+/' '-_')"
if [ -n "$1" ]; then
  [ -f "$1" ] || { echo "File not found: $1" >&2; exit 1; }
  sed -i "s|^DOCUMIND_SECRET_KEY=\$|DOCUMIND_SECRET_KEY=$SECRET|; s|^DOCUMIND_ENCRYPTION_KEY=\$|DOCUMIND_ENCRYPTION_KEY=$FERNET|" "$1"
  echo "Secrets written to $1 (existing values were kept)."
else
  echo "DOCUMIND_SECRET_KEY=$SECRET"
  echo "DOCUMIND_ENCRYPTION_KEY=$FERNET"
fi
