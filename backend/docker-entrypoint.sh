#!/bin/sh
# DocuMind AI container entrypoint.
#   api    → (optional) migrations, then uvicorn
#   worker → Celery worker (documents, priority, dead letter)
#   beat   → Celery beat (connectors polling, workflow sweep, follow-up reminders, licence refresh)
# Anything else is executed as-is (e.g. "alembic upgrade head").
set -e
role="${1:-api}"
case "$role" in
  api)
    if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
      echo "Running database migrations…"
      alembic upgrade head
    else
      echo "RUN_MIGRATIONS=false — migrations are applied separately (e.g. Supabase, privileged role)."
    fi
    # one process per CPU (2 to 8) unless WEB_CONCURRENCY is set; each keeps its own database pool
    cpus=$(nproc 2>/dev/null || echo 2)
    [ "$cpus" -lt 2 ] && cpus=2
    [ "$cpus" -gt 8 ] && cpus=8
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' \
         --workers "${WEB_CONCURRENCY:-$cpus}" --timeout-keep-alive 20 --backlog 2048
    ;;
  worker)
    # each Celery child process opens its own pool: keep it small so workers never starve the API of connections
    export DOCUMIND_DB_POOL_SIZE="${WORKER_DB_POOL_SIZE:-2}" DOCUMIND_DB_MAX_OVERFLOW="${WORKER_DB_MAX_OVERFLOW:-2}"
    exec celery -A app.workers.celery_app.celery_app worker \
         -Q documents_priority,documents,dead_letter -c "${WORKER_CONCURRENCY:-4}" --loglevel=INFO
    ;;
  beat)
    export DOCUMIND_DB_POOL_SIZE=1 DOCUMIND_DB_MAX_OVERFLOW=1
    exec celery -A app.workers.celery_app.celery_app beat -s /tmp/celerybeat-schedule --loglevel=INFO
    ;;
  *)
    exec "$@"
    ;;
esac
