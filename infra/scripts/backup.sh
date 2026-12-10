#!/usr/bin/env bash
set -euo pipefail
umask 077

# Repozen PostgreSQL + Data backup script
BACKUP_DIR="${1:-./backups/$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"
DB_TEMP="$(mktemp "${BACKUP_DIR}/.repozen.dump.XXXXXX")"
DATA_TEMP="$(mktemp "${BACKUP_DIR}/.data.tar.gz.XXXXXX")"
trap 'rm -f -- "${DB_TEMP}" "${DATA_TEMP}"' EXIT

echo "Backing up PostgreSQL to ${BACKUP_DIR}/repozen.dump ..."
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > "${DB_TEMP}"
mv -f -- "${DB_TEMP}" "${BACKUP_DIR}/repozen.dump"

echo "Backing up repository data volume to ${BACKUP_DIR}/data.tar.gz ..."
docker compose exec -T api tar -czf - -C /app data > "${DATA_TEMP}"
mv -f -- "${DATA_TEMP}" "${BACKUP_DIR}/data.tar.gz"

echo "Backup completed: ${BACKUP_DIR}"
