#!/usr/bin/env bash
# Ежедневный дамп базы. Ставить в cron, копию уносить с сервера.
set -euo pipefail
cd "$(dirname "$0")/.."

set -a
# shellcheck disable=SC1091
source .env
set +a

STAMP="$(date -u +%Y%m%d-%H%M%S)"
mkdir -p backups

docker compose exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" --no-owner \
  | gzip > "backups/db-$STAMP.sql.gz"

# Держим две недели локально, остальное копируется в облако отдельно.
find backups -name 'db-*.sql.gz' -mtime +14 -delete

echo "готово: backups/db-$STAMP.sql.gz"
