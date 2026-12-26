#!/usr/bin/env bash
# Doctasens AI — installation or update on a Linux server: OVHcloud VPS, Oracle Cloud Always Free (Arm), … (Ubuntu 22.04/24.04 or Debian 12).
# Run on the server:  curl -fsSL https://raw.githubusercontent.com/masterzirconAI/DocuMind/main/deploy/install-ovh.sh | sudo bash -s -- [path/to/.env.prod]
# The Windows helper Installer-Serveur-OVH.bat does all of this from your PC (copies .env.prod, then runs this script).
# Idempotent: run it again to update. Secrets never leave the server; nothing is printed.
set -euo pipefail
APP=${DOCUMIND_APP_DIR:-/opt/documind}
REPO=https://github.com/masterzirconAI/DocuMind.git
ENV_SRC="${1:-}"
say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
[ "$(id -u)" -eq 0 ] || { echo "Lancez ce script avec sudo." >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
IN_WSL=0; grep -qi microsoft /proc/version 2>/dev/null && IN_WSL=1   # Windows server: firewall and swap are handled by Windows
# In WSL, /opt/documind is the development copy used by Lancer-DocuMind-WSL.bat: production lives next to it
[ "$IN_WSL" = 1 ] && [ -z "${DOCUMIND_APP_DIR:-}" ] && APP=/opt/documind-prod

say "Paquets système et pare-feu"
apt-get update -q
apt-get install -yq ca-certificates curl git ufw >/dev/null
if [ "$IN_WSL" = 1 ]; then
  echo "WSL : pare-feu et ports gérés côté Windows (Installer-API-Ce-Serveur.bat)."
elif [ -f /etc/iptables/rules.v4 ] && grep -q REJECT /etc/iptables/rules.v4; then
  # Oracle Cloud images ship iptables rules that reject everything but SSH: open HTTP / HTTPS before the REJECT rule
  for port in 80 443; do
    iptables -C INPUT -p tcp --dport $port -m state --state NEW -j ACCEPT 2>/dev/null || \
      iptables -I INPUT "$(iptables -L INPUT --line-numbers | awk '/REJECT/{print $1; exit}')" -p tcp --dport $port -m state --state NEW -j ACCEPT
  done
  iptables -C INPUT -p udp --dport 443 -j ACCEPT 2>/dev/null || \
    iptables -I INPUT "$(iptables -L INPUT --line-numbers | awk '/REJECT/{print $1; exit}')" -p udp --dport 443 -j ACCEPT
  command -v netfilter-persistent >/dev/null && netfilter-persistent save >/dev/null
  echo "Oracle Cloud : ouvrez aussi les ports 80 et 443 dans la « Security List » du réseau (VCN) de l'instance."
else
  ufw allow OpenSSH >/dev/null; ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null; ufw allow 443/udp >/dev/null
  ufw --force enable >/dev/null
fi
# swap: OCR and AI processing are memory hungry; avoid out-of-memory kills on small VPS
if [ "$IN_WSL" = 0 ] && ! swapon --show | grep -q .; then fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab; fi

if ! command -v docker >/dev/null; then
  say "Installation de Docker"
  curl -fsSL https://get.docker.com | sh >/dev/null
fi
if [ -d /run/systemd/system ]; then
  systemctl enable --now docker >/dev/null
elif ! docker info >/dev/null 2>&1; then
  service docker start >/dev/null 2>&1 || (nohup dockerd >/var/log/dockerd.log 2>&1 &)
  for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 1; done
fi

say "Code de l'application dans $APP"
if [ -d "$APP/.git" ]; then git -C "$APP" fetch --quiet origin && git -C "$APP" reset --quiet --hard origin/main
elif [ -d "$APP" ] && [ -n "$(ls -A "$APP" 2>/dev/null)" ]; then echo "$APP existe déjà et n'est pas une copie Git : choisissez un autre dossier (DOCUMIND_APP_DIR)." >&2; exit 1
else git clone --quiet --depth 1 "$REPO" "$APP"; fi

if [ -n "$ENV_SRC" ] && [ -f "$ENV_SRC" ]; then install -m 600 "$ENV_SRC" "$APP/.env.prod"; rm -f "$ENV_SRC"; fi
[ -f "$APP/.env.prod" ] || { echo "Fichier $APP/.env.prod manquant : copiez deploy/.env.prod de votre poste." >&2; exit 1; }
chmod 600 "$APP/.env.prod"
DOMAIN=$(grep -E '^DOMAIN=' "$APP/.env.prod" | cut -d= -f2-)
API_DOMAIN=$(grep -E '^API_DOMAIN=' "$APP/.env.prod" | cut -d= -f2- || true)
SERVED=${API_DOMAIN:-$DOMAIN}
OWNER=$(grep -E '^GHCR_OWNER=' "$APP/.env.prod" | cut -d= -f2- || true); OWNER=${OWNER:-masterzirconai}
TAG=$(grep -E '^DOCUMIND_TAG=' "$APP/.env.prod" | cut -d= -f2- || true); TAG=${TAG:-main}

say "Images de l'application"
cd "$APP"
if ! docker pull -q "ghcr.io/$OWNER/documind-api:$TAG" >/dev/null 2>&1 || ! docker pull -q "ghcr.io/$OWNER/documind-web:$TAG" >/dev/null 2>&1; then
  echo "Images publiées indisponibles : construction sur le serveur (quelques minutes)…"
  docker build -q -t "ghcr.io/$OWNER/documind-api:$TAG" backend >/dev/null
  docker build -q -t "ghcr.io/$OWNER/documind-web:$TAG" frontend >/dev/null
  sed -i 's/^\$COMPOSE pull$/$COMPOSE pull --ignore-pull-failures --quiet || true/' deploy/update.sh
fi

say "Démarrage (HTTPS automatique pour $SERVED)"
chmod +x deploy/*.sh
./deploy/update.sh

# daily database / files backup at 03:15 when the bundled database is used
if grep -q '^DOCUMIND_DATABASE_URL=.*@db:5432' .env.prod; then
  echo "15 3 * * * root cd $APP && ./deploy/backup.sh >> /var/log/documind-backup.log 2>&1" > /etc/cron.d/documind-backup
fi
IP=$(curl -fsS4 --max-time 5 https://api.ipify.org || hostname -I | awk '{print $1}')
printf '\n\033[1;32mDoctasens AI tourne sur ce serveur.\033[0m\n'
printf 'DNS chez OVH : enregistrement A  %s  →  %s\n' "${SERVED%%.zirconai.fr}" "$IP"
printf 'Site : https://%s\n\n' "$DOMAIN"
