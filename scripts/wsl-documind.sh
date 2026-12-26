#!/usr/bin/env bash
# DocuMind - run the full stack inside WSL (Ubuntu 24.04), as root. Called by Lancer-DocuMind-WSL.bat.
# Idempotent: first run installs everything (10-20 min), later runs start in under a minute.
set -euo pipefail
SRC="$(pwd)"                       # project folder on Windows (/mnt/c/...)
APP=/opt/documind                  # working copy inside WSL (fast disk)
PILOT_EMAIL="yassine.elhif@zirconai.fr"
PILOT_PASSWORD="password"          # LOCAL only - forced change at first login
say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
export DEBIAN_FRONTEND=noninteractive

if [ ! -f /var/lib/documind-ready ]; then
  say "Installation des composants (PostgreSQL + pgvector, Redis, Python, Node.js, Tesseract)"
  apt-get update -q
  apt-get install -yq postgresql postgresql-16-pgvector redis-server python3-venv python3-dev build-essential \
    tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng curl ca-certificates rsync
  if ! command -v node >/dev/null || [ "$(node -v | cut -c2- | cut -d. -f1)" -lt 20 ]; then
    curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
    apt-get install -yq nodejs
  fi
  touch /var/lib/documind-ready
fi
# Components added after the first installation (installed once, only if missing)
command -v pdftoppm >/dev/null || apt-get install -yq poppler-utils   # PDF pages for OCR, splitting, protection

say "Demarrage de PostgreSQL et Redis"
service postgresql start >/dev/null
service redis-server start >/dev/null
for _ in $(seq 1 30); do pg_isready -q && break; sleep 1; done
su postgres -c "psql -qtAc \"SELECT 1 FROM pg_roles WHERE rolname='documind'\"" | grep -q 1 || \
  su postgres -c "psql -qc \"CREATE ROLE documind LOGIN PASSWORD 'documind'\""
su postgres -c "psql -qtAc \"SELECT 1 FROM pg_database WHERE datname='documind'\"" | grep -q 1 || \
  su postgres -c "createdb -O documind documind"
su postgres -c "psql -q -d documind -c 'CREATE SCHEMA IF NOT EXISTS extensions; CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions; GRANT USAGE ON SCHEMA extensions TO documind;'"

say "Copie du projet dans WSL"
mkdir -p "$APP"
rsync -a --delete --exclude node_modules --exclude dist --exclude .venv --exclude data --exclude .env \
  --exclude 'backend/.env' "$SRC"/ "$APP"/

cd "$APP/backend"
if [ ! -f .env ]; then
  cat > .env <<ENV
DOCUMIND_ENVIRONMENT=dev
DOCUMIND_SECRET_KEY=$(openssl rand -hex 32)
DOCUMIND_ENCRYPTION_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
DOCUMIND_DATABASE_URL=postgresql+psycopg://documind:documind@localhost:5432/documind
DOCUMIND_REDIS_URL=redis://localhost:6379/0
DOCUMIND_CORS_ORIGINS=http://localhost:8080
DOCUMIND_PUBLIC_APP_URL=http://localhost:8080
DOCUMIND_SECURE_COOKIES=false
DOCUMIND_STORAGE_PROVIDER=local
DOCUMIND_STORAGE_LOCAL_ROOT=/var/lib/documind/storage
DOCUMIND_OCR_PROVIDER=tesseract
DOCUMIND_OCR_LANGUAGES=fra+eng
ENV
fi
sed -i '/^DOCUMIND_LOGIN_ALIASES=pilote=admin@zirconai.fr$/d' .env  # "pilote" now means pilote@documind.internal
# Keep an existing .env up to date: add the variables introduced since it was created (existing values are kept)
ensure() { grep -q "^$1=" .env || echo "$1=$2" >> .env; }
ensure DOCUMIND_ENCRYPTION_KEY "$(openssl rand -base64 32 | tr '+/' '-_')"
ensure DOCUMIND_PUBLIC_APP_URL http://localhost:8080
ensure DOCUMIND_CELERY_EAGER false
ensure DOCUMIND_DEMO_SIGNUP_ENABLED true
ensure DOCUMIND_OPENROUTER_API_KEYS ""            # optional: free keys from openrouter.ai (or Pilote > OpenRouter)
ensure DOCUMIND_OPENROUTER_SITE_URL http://localhost:8080
ensure DOCUMIND_SMTP_HOST ""                      # optional: or Pilote > E-mail
ensure DOCUMIND_SMTP_PORT 587
ensure DOCUMIND_SMTP_FROM "Doctasens AI <no-reply@zirconai.fr>"
mkdir -p /var/lib/documind/storage /var/log/documind

say "Dependances Python"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

say "Base de donnees (migrations)"
set -a; . ./.env; set +a
.venv/bin/alembic upgrade head

say "Compte Pilote $PILOT_EMAIL"
PILOT_EMAIL="$PILOT_EMAIL" PILOT_PASSWORD="$PILOT_PASSWORD" PILOT_NAME="Yassine Elhif" \
  .venv/bin/python - < "$APP/scripts/create_pilot.py"
# Local Pilot profiles (LOCAL ONLY, never created in production), password "pilote":
#   pilote@documind.internal (identifier "pilote") and admin@zirconai.fr
for PEMAIL in pilote@documind.internal admin@zirconai.fr; do
  PILOT_EMAIL="$PEMAIL" PILOT_PASSWORD="pilote" PILOT_NAME="Pilote" PILOT_FORCE_CHANGE=0 PILOT_RESET_PASSWORD=1 \
    .venv/bin/python - < "$APP/scripts/create_pilot.py"
done

say "Interface web (construction)"
cd "$APP/frontend"
if [ ! -d node_modules ] || [ package-lock.json -nt node_modules ]; then npm ci --no-audit --no-fund --loglevel=error; fi
npm run build --silent

say "Demarrage des services"
pkill -f "uvicorn app.main:app" 2>/dev/null || true
pkill -f "celery -A app.workers" 2>/dev/null || true
pkill -f "vite preview" 2>/dev/null || true
cd "$APP/backend"
nohup .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 > /var/log/documind/api.log 2>&1 &
nohup .venv/bin/celery -A app.workers.celery_app.celery_app worker -Q documents_priority,documents,dead_letter -c 2 \
  --loglevel=INFO > /var/log/documind/worker.log 2>&1 &
nohup .venv/bin/celery -A app.workers.celery_app.celery_app beat -s /tmp/celerybeat-schedule --loglevel=INFO \
  > /var/log/documind/beat.log 2>&1 &
cd "$APP/frontend"
nohup npx vite preview --host 0.0.0.0 --port 8080 --strictPort > /var/log/documind/web.log 2>&1 &

for _ in $(seq 1 60); do curl -sf http://localhost:8000/api/v1/health/live >/dev/null && break; sleep 1; done
curl -sf http://localhost:8000/api/v1/health/live >/dev/null || { tail -40 /var/log/documind/api.log; exit 1; }
for _ in $(seq 1 30); do curl -sf http://localhost:8080 >/dev/null && break; sleep 1; done

printf '\n\033[1;32mDoctasens AI est lance : http://localhost:8080\033[0m\n'
printf 'Connexion : pilote@documind.internal (ou pilote, ou admin@zirconai.fr) / pilote   (ou %s / %s, nouveau mot de passe demande a la 1re connexion)\n' "$PILOT_EMAIL" "$PILOT_PASSWORD"
printf 'LAISSEZ CETTE FENETRE OUVERTE. La fermer arrete Doctasens AI (les donnees sont conservees).\n\n'
touch /tmp/documind-up
tail -n0 -F /var/log/documind/api.log /var/log/documind/worker.log
