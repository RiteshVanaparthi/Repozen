#!/usr/bin/env bash
set -euo pipefail

# Repozen PostgreSQL + Data backup script
BACKUP_DIR="${1:-./backups/$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "${BACKUP_DIR}"

echo "Backing up PostgreSQL to ${BACKUP_DIR}/repozen.dump ..."
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-repozen}" -Fc "${POSTGRES_DB:-repozen}" > "${BACKUP_DIR}/repozen.dump"

echo "Backing up repository data volume to ${BACKUP_DIR}/data.tar.gz ..."
docker compose exec -T api tar -czf - -C /app data > "${BACKUP_DIR}/data.tar.gz"

echo "Backup completed: ${BACKUP_DIR}"
