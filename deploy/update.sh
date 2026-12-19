#!/bin/sh
# Pull the latest published images and restart the stack (run on the server, in the repository folder).
#   ./deploy/update.sh            → tag from .env.prod (DOCUMIND_TAG)
#   DOCUMIND_TAG=<sha> ./deploy/update.sh   → pin a specific build (rollback)
set -e
cd "$(dirname "$0")/.."
PROFILES=""
grep -q '^DOCUMIND_DATABASE_URL=.*@db:5432' .env.prod && PROFILES="$PROFILES --profile localdb"
grep -q '^DOCUMIND_CLAMAV_HOST=clamav' .env.prod && PROFILES="$PROFILES --profile antivirus"
COMPOSE="docker compose -f docker-compose.prod.yml --env-file .env.prod $PROFILES"
$COMPOSE pull
$COMPOSE up -d --remove-orphans
docker image prune -f >/dev/null
echo "Waiting for the API…"
for i in $(seq 1 30); do
  if $COMPOSE exec -T api curl -fsS http://localhost:8000/api/v1/health/ready >/dev/null 2>&1; then
    $COMPOSE exec -T api curl -fsS http://localhost:8000/api/v1/health/ready; echo; exit 0
  fi
  sleep 5
done
echo "API not ready — check: $COMPOSE logs api" >&2
exit 1
