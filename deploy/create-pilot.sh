#!/usr/bin/env bash
# Filewit AI - cree (ou remet en mot de passe temporaire) un compte Pilote dans la base de production.
#   bash create-pilot.sh <create_pilot.py> <compte-pilote.secret.txt>   (fichier : EMAIL=..., PASSWORD=..., NAME=...)
# Le mot de passe est temporaire : il doit etre change a la premiere connexion. Il n'est jamais affiche.
set -uo pipefail
EMAIL=$(grep -m1 '^EMAIL=' "$2" | cut -d= -f2- | tr -d '\r')
PASS=$(grep -m1 '^PASSWORD=' "$2" | cut -d= -f2- | tr -d '\r')
NAME=$(grep -m1 '^NAME=' "$2" | cut -d= -f2- | tr -d '\r')
cd /opt/documind-prod
C=(docker compose -f docker-compose.prod.yml --env-file .env.prod)
grep -q '^DOCUMIND_DATABASE_URL=.*@db:5432' .env.prod && C+=(--profile localdb)
"${C[@]}" cp "$1" api:/tmp/create_pilot.py \
  && "${C[@]}" exec -T -e PYTHONPATH=/app -e PILOT_EMAIL="$EMAIL" -e PILOT_PASSWORD="$PASS" -e PILOT_NAME="${NAME:-Pilote}" \
       -e PILOT_FORCE_CHANGE=1 api python /tmp/create_pilot.py
rc=$?
"${C[@]}" exec -T -u root api rm -f /tmp/create_pilot.py
exit $rc
