#!/usr/bin/env bash
# Filewit AI - construit l'image de l'API sur ce serveur a partir du code du poste (quand GitHub ne publie pas
# les images), puis redemarre api, worker et beat (les migrations de base s'appliquent au demarrage de l'API).
#   bash build-api-local.sh <chemin WSL du dossier backend>
set -euo pipefail
SRC="${1:?dossier backend}"
cd /opt/documind-prod
C=(docker compose -f docker-compose.prod.yml --env-file .env.prod)
grep -q '^DOCUMIND_DATABASE_URL=.*@db:5432' .env.prod && C+=(--profile localdb)
IMAGE="ghcr.io/$(grep -m1 '^GHCR_OWNER=' .env.prod | cut -d= -f2 | tr -d '\r' || true)"
[ "$IMAGE" = "ghcr.io/" ] && IMAGE="ghcr.io/masterzirconai"
TAG="$(grep -m1 '^DOCUMIND_TAG=' .env.prod | cut -d= -f2 | tr -d '\r' || true)"; TAG="${TAG:-main}"
echo "      Construction de $IMAGE/documind-api:$TAG (plusieurs minutes la premiere fois)..."
docker build -q -t "$IMAGE/documind-api:$TAG" "$SRC"
date -Iseconds > .api-local-build
echo "      Redemarrage de l'API..."
"${C[@]}" up -d --force-recreate api worker beat
# the web proxy (nginx) and Caddy keep the old address of the api container: restart them too
"${C[@]}" up -d --force-recreate web caddy
for _ in $(seq 1 60); do
  if "${C[@]}" exec -T api curl -fsS http://localhost:8000/api/v1/health/ready >/dev/null 2>&1; then
    echo "      API a jour et prete."; exit 0
  fi
  sleep 5
done
echo "      L'API ne repond pas encore : voir les journaux (docker compose logs api)." >&2
exit 1
