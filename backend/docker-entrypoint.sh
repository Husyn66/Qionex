#!/bin/sh
set -e

case "$1" in
  migrate)
    echo "-> applying database migrations"
    alembic upgrade head
    if [ "${SEED_DEMO:-false}" = "true" ]; then
      python -m app.seed
    else
      python -m app.seed --no-demo
    fi
    ;;
  api)
    exec uvicorn app.api.main:app --host 0.0.0.0 --port 8000 \
      --workers "${API_WORKERS:-2}" --proxy-headers --forwarded-allow-ips="*"
    ;;
  bot)
    exec python -m app.bot.main
    ;;
  *)
    exec "$@"
    ;;
esac
