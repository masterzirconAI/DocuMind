#!/bin/sh
# Nightly backup of the bundled database (profile localdb) and of the document storage volume.
# With Supabase, the database is backed up by Supabase (enable PITR); only the storage is saved here.
#   crontab: 30 2 * * * /opt/documind/deploy/backup.sh /var/backups/documind
set -e
cd "$(dirname "$0")/.."
DEST="${1:-./backups}"; STAMP=$(date +%Y%m%d-%H%M%S); mkdir -p "$DEST"
COMPOSE="docker compose -f docker-compose.prod.yml --env-file .env.prod"
if $COMPOSE --profile localdb ps --status running db 2>/dev/null | grep -q db; then
  $COMPOSE --profile localdb exec -T db pg_dump -U documind -Fc documind > "$DEST/db-$STAMP.dump"
fi
docker run --rm -v documind_storage:/data:ro -v "$(realpath "$DEST")":/backup alpine \
  tar czf "/backup/storage-$STAMP.tar.gz" -C /data .
find "$DEST" -type f -mtime +14 -delete
echo "Backup written to $DEST ($STAMP)"
