#!/bin/sh
# Generates the application secrets. Run on the server; nothing is sent anywhere.
#   ./deploy/generate-secrets.sh            → prints them
#   ./deploy/generate-secrets.sh .env.prod  → fills the empty DOCUMIND_SECRET_KEY / DOCUMIND_ENCRYPTION_KEY /
#                                             DOCUMIND_BOOTSTRAP_ADMIN_PASSWORD lines (existing values are kept)
# The first Pilot (super admin) password is printed once: store it in your password manager, then change it after
# the first login. It is never written to Git.
set -e
SECRET="$(openssl rand -hex 32)"
FERNET="$(openssl rand -base64 32 | tr '+/' '-_')"
# Satisfies the password policy: upper, lower, digit and symbol, 24+ characters.
PILOT="Pilot-$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-18)-9a!"
if [ -n "$1" ]; then
  [ -f "$1" ] || { echo "File not found: $1" >&2; exit 1; }
  sed -i "s|^DOCUMIND_SECRET_KEY=\$|DOCUMIND_SECRET_KEY=$SECRET|; s|^DOCUMIND_ENCRYPTION_KEY=\$|DOCUMIND_ENCRYPTION_KEY=$FERNET|" "$1"
  if grep -q '^DOCUMIND_BOOTSTRAP_ADMIN_PASSWORD=$' "$1"; then
    sed -i "s|^DOCUMIND_BOOTSTRAP_ADMIN_PASSWORD=\$|DOCUMIND_BOOTSTRAP_ADMIN_PASSWORD=$PILOT|" "$1"
    echo "First Pilot password (shown once): $PILOT"
  fi
  echo "Secrets written to $1 (existing values were kept)."
else
  echo "DOCUMIND_SECRET_KEY=$SECRET"
  echo "DOCUMIND_ENCRYPTION_KEY=$FERNET"
  echo "DOCUMIND_BOOTSTRAP_ADMIN_PASSWORD=$PILOT"
fi
