#!/usr/bin/env bash
# Filewit AI - charge un jeu de donnees de demonstration dans la base de production (via le conteneur api).
#   bash load-demo-data.sh <seed_demo_tenants.py> <jeu-de-donnees.secret.json>
set -uo pipefail
cd /opt/documind-prod
C=(docker compose -f docker-compose.prod.yml --env-file .env.prod)
grep -q '^DOCUMIND_DATABASE_URL=.*@db:5432' .env.prod && C+=(--profile localdb)
"${C[@]}" cp "$1" api:/tmp/seed_demo_tenants.py && "${C[@]}" cp "$2" api:/tmp/seed.json \
  && "${C[@]}" exec -T -e PYTHONPATH=/app api python /tmp/seed_demo_tenants.py /tmp/seed.json
rc=$?
"${C[@]}" exec -T -u root api rm -f /tmp/seed.json /tmp/seed_demo_tenants.py
exit $rc
