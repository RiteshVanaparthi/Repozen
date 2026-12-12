#!/usr/bin/env bash
set -euo pipefail

# Repozen PostgreSQL + Data restore script
BACKUP_DIR="${1:?Usage: restore.sh <backup_dir>}"

if [[ ! -s "${BACKUP_DIR}/repozen.dump" ]]; then
  echo "Missing or empty ${BACKUP_DIR}/repozen.dump" >&2
  exit 1
fi
if [[ ! -s "${BACKUP_DIR}/data.tar.gz" ]]; then
  echo "Missing or empty ${BACKUP_DIR}/data.tar.gz" >&2
  exit 1
fi

echo "Validating backup archives before changing the running deployment ..."
docker compose exec -T postgres pg_restore --list < "${BACKUP_DIR}/repozen.dump" > /dev/null
data_entries="$(docker compose run --rm --no-deps -T --entrypoint tar api -tzf - < "${BACKUP_DIR}/data.tar.gz")"
if [[ -z "${data_entries}" ]]; then
  echo "The repository data archive is empty." >&2
  exit 1
fi
while IFS= read -r entry; do
  case "${entry}" in
    data|data/*) ;;
    *) echo "Unexpected path in repository data archive: ${entry}" >&2; exit 1 ;;
  esac
  case "/${entry}/" in
    */../*) echo "Path traversal in repository data archive: ${entry}" >&2; exit 1 ;;
  esac
done <<< "${data_entries}"

echo "Stopping API and worker before database restore ..."
docker compose stop api worker

echo "Restoring PostgreSQL from ${BACKUP_DIR}/repozen.dump ..."
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < "${BACKUP_DIR}/repozen.dump"

echo "Restoring /app/data from ${BACKUP_DIR}/data.tar.gz ..."
docker compose run --rm --no-deps -T --entrypoint tar api -xzf - -C /app < "${BACKUP_DIR}/data.tar.gz"

echo "Restarting API and worker to clear stale database connections ..."
docker compose up -d --no-deps api worker
echo "Restarting web proxy to refresh the API container address ..."
docker compose restart web
echo "Restore completed. Verify API readiness and recovered application data."
