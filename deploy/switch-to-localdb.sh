#!/usr/bin/env bash
# Filewit AI - bascule la production sur la base PostgreSQL du serveur (service "db", profil localdb).
#   bash switch-to-localdb.sh <chemin WSL de deploy/.env.prod sous Windows>
# Idempotent : relancable sans risque. Aucun secret n'est affiche.
#   - superutilisateur "documind" (POSTGRES_PASSWORD) : seulement pour creer le role applicatif et l'extension ;
#   - l'API se connecte en "documind_app" (NOSUPERUSER NOBYPASSRLS, proprietaire de la base) : RLS appliquee ;
#   - les migrations tournent au demarrage de l'API (RUN_MIGRATIONS=true) ;
#   - ancienne adresse Supabase conservee en commentaire, sauvegarde horodatee de .env.prod.
set -euo pipefail
ENVWIN="${1:?chemin de .env.prod}"
APP=/opt/documind-prod
SECRET_FILE="$(dirname "$ENVWIN")/pilote-acces.secret.txt"
sed -i 's/\r$//' "$ENVWIN"
cp "$ENVWIN" "$ENVWIN.avant-base-locale-$(date +%Y%m%d-%H%M%S)"

getkv() { grep -m1 "^$1=" "$ENVWIN" | cut -d= -f2- || true; }
setkv() {
  if grep -q "^$1=" "$ENVWIN"; then
    python3 - "$ENVWIN" "$1" "$2" <<'PY'
import sys
path, key, value = sys.argv[1:]
lines = open(path).read().splitlines()
lines = [f"{key}={value}" if l.startswith(f"{key}=") else l for l in lines]
open(path, "w").write("\n".join(lines) + "\n")
PY
  else
    printf '%s=%s\n' "$1" "$2" >> "$ENVWIN"
  fi
}
comment_out() { sed -i "s|^$1=|# (avant base locale) $1=|" "$ENVWIN"; }

echo "      Configuration..."
PGPW="$(getkv POSTGRES_PASSWORD)"; [ -n "$PGPW" ] || PGPW="$(openssl rand -hex 24)"
APPPW="$(getkv DOCUMIND_LOCALDB_APP_PASSWORD)"; [ -n "$APPPW" ] || APPPW="$(openssl rand -hex 24)"
if ! getkv DOCUMIND_DATABASE_URL | grep -q '@db:5432'; then comment_out DOCUMIND_DATABASE_URL; fi
setkv POSTGRES_PASSWORD "$PGPW"
setkv DOCUMIND_LOCALDB_APP_PASSWORD "$APPPW"
setkv DOCUMIND_DATABASE_URL "postgresql+psycopg://documind_app:${APPPW}@db:5432/documind"
comment_out DOCUMIND_DB_SCHEMA
comment_out DOCUMIND_DB_STARTUP_OPTIONS
setkv RUN_MIGRATIONS true

# Premier compte Pilote : celui de .env.prod s'il existe, sinon un compte cree ici (identifiants dans un fichier local).
ADMIN="$(getkv DOCUMIND_BOOTSTRAP_ADMIN_EMAIL)"
if [ -z "$ADMIN" ] || [ -z "$(getkv DOCUMIND_BOOTSTRAP_ADMIN_PASSWORD)" ]; then
  ADMIN="pilote@$(getkv DOMAIN)"
  ADMINPW="Fw$(openssl rand -hex 8)Az9"
  setkv DOCUMIND_BOOTSTRAP_ADMIN_EMAIL "$ADMIN"
  setkv DOCUMIND_BOOTSTRAP_ADMIN_PASSWORD "$ADMINPW"
  printf 'Compte Pilote de la nouvelle base\r\nIdentifiant : %s\r\nMot de passe : %s\r\nChangez-le apres la premiere connexion (Parametres), puis supprimez ce fichier.\r\n' "$ADMIN" "$ADMINPW" > "$SECRET_FILE"
  echo "      Compte Pilote cree : identifiants dans deploy\\pilote-acces.secret.txt"
else
  echo "      Compte Pilote : $ADMIN (mot de passe deja defini dans .env.prod)"
fi
install -m 600 "$ENVWIN" "$APP/.env.prod"

cd "$APP"
C="docker compose -f docker-compose.prod.yml --env-file .env.prod --profile localdb"
echo "      Demarrage de PostgreSQL..."
$C up -d db
for _ in $(seq 1 60); do $C exec -T db pg_isready -U documind -d documind >/dev/null 2>&1 && break; sleep 2; done
$C exec -T db pg_isready -U documind -d documind >/dev/null

echo "      Role applicatif et extension vector..."
$C exec -T db psql -q -v ON_ERROR_STOP=1 -U documind -d documind -v pw="$APPPW" <<'SQL'
SELECT format('CREATE ROLE documind_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD %L', :'pw')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'documind_app') \gexec
ALTER ROLE documind_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :'pw';
ALTER DATABASE documind OWNER TO documind_app;
CREATE SCHEMA IF NOT EXISTS extensions AUTHORIZATION documind_app;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
SQL

echo "      Images et redemarrage (migrations au demarrage de l'API)..."
$C pull api worker beat web
$C up -d --force-recreate api worker beat web caddy
for i in $(seq 1 60); do
  if $C exec -T api curl -fsS http://localhost:8000/api/v1/health/ready >/dev/null 2>&1; then
    echo "      API prete sur la base locale."; exit 0
  fi
  sleep 5
done
echo "      L'API ne repond pas encore : voir diagnostic-api.txt" >&2
exit 1
