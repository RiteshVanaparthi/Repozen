#!/usr/bin/env bash
set -euo pipefail

# Repozen PostgreSQL + Data restore script
BACKUP_DIR="${1:?Usage: restore.sh <backup_dir>}"

if [[ ! -f "${BACKUP_DIR}/repozen.dump" ]]; then
  echo "Missing ${BACKUP_DIR}/repozen.dump" >&2
  exit 1
fi

echo "Restoring PostgreSQL from ${BACKUP_DIR}/repozen.dump ..."
cat "${BACKUP_DIR}/repozen.dump" | docker compose exec -T postgres pg_restore -U "${POSTGRES_USER:-repozen}" -d "${POSTGRES_DB:-repozen}" --clean --if-exists

if [[ -f "${BACKUP_DIR}/data.tar.gz" ]]; then
  echo "Restoring /app/data from ${BACKUP_DIR}/data.tar.gz ..."
  cat "${BACKUP_DIR}/data.tar.gz" | docker compose exec -T api tar -xzf - -C /app
fi

echo "Restore completed. Run 'docker compose restart api worker' to verify."
