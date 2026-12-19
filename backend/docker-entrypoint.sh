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
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' \
         --workers "${WEB_CONCURRENCY:-2}"
    ;;
  worker)
    exec celery -A app.workers.celery_app.celery_app worker \
         -Q documents_priority,documents,dead_letter -c "${WORKER_CONCURRENCY:-4}" --loglevel=INFO
    ;;
  beat)
    exec celery -A app.workers.celery_app.celery_app beat -s /tmp/celerybeat-schedule --loglevel=INFO
    ;;
  *)
    exec "$@"
    ;;
esac
