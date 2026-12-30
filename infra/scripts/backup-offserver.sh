#!/usr/bin/env bash
set -euo pipefail
umask 077

# Automated off-server backup wrapper around infra/scripts/backup.sh.
# Creates a timestamped PostgreSQL + /app/data backup, optionally encrypts it
# with age, uploads it via rclone (DigitalOcean Spaces / S3 / B2 / R2), and
# enforces local and remote retention.
#
# Usage:
#   ./infra/scripts/backup-offserver.sh              # backup + upload + prune
#   ./infra/scripts/backup-offserver.sh --local-only # backup + prune local only

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${APP_DIR}"

LOCAL_ONLY="false"
if [[ "${1:-}" == "--local-only" ]]; then
  LOCAL_ONLY="true"
fi

# Safely read a single KEY=VALUE entry from .env without evaluating shell syntax.
read_env_value() {
  local key="$1"
  local file="${APP_DIR}/.env"
  [[ -f "${file}" ]] || return 0
  local line
  line="$(grep -E "^${key}=" "${file}" | tail -n 1 || true)"
  [[ -n "${line}" ]] || return 0
  local val="${line#*=}"
  val="${val%$'\r'}"
  if [[ "${val}" =~ ^\".*\"$ ]]; then
    val="${val:1:${#val}-2}"
  elif [[ "${val}" =~ ^\'.*\'$ ]]; then
    val="${val:1:${#val}-2}"
  fi
  printf '%s' "${val}"
}

export COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml:docker-compose.prod.yml}"

BACKUP_ROOT="${REPOZEN_BACKUP_DIR:-${APP_DIR}/backups}"
BACKUP_REMOTE="${REPOZEN_BACKUP_REMOTE:-$(read_env_value REPOZEN_BACKUP_REMOTE)}"
LOCAL_RETENTION_DAYS="${REPOZEN_BACKUP_LOCAL_RETENTION_DAYS:-$(read_env_value REPOZEN_BACKUP_LOCAL_RETENTION_DAYS)}"
REMOTE_RETENTION_DAYS="${REPOZEN_BACKUP_REMOTE_RETENTION_DAYS:-$(read_env_value REPOZEN_BACKUP_REMOTE_RETENTION_DAYS)}"
AGE_RECIPIENT="${REPOZEN_BACKUP_AGE_RECIPIENT:-$(read_env_value REPOZEN_BACKUP_AGE_RECIPIENT)}"

LOCAL_RETENTION_DAYS="${LOCAL_RETENTION_DAYS:-7}"
REMOTE_RETENTION_DAYS="${REMOTE_RETENTION_DAYS:-30}"

if [[ -z "${BACKUP_ROOT}" || "${BACKUP_ROOT}" == "/" ]]; then
  echo "Refusing to use unsafe BACKUP_ROOT: '${BACKUP_ROOT}'" >&2
  exit 1
fi
if ! [[ "${LOCAL_RETENTION_DAYS}" =~ ^[0-9]+$ ]] || ! [[ "${REMOTE_RETENTION_DAYS}" =~ ^[0-9]+$ ]]; then
  echo "Retention days must be non-negative integers." >&2
  exit 1
fi

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET_DIR="${BACKUP_ROOT}/${STAMP}"
mkdir -p "${BACKUP_ROOT}"
chmod 700 "${BACKUP_ROOT}"

echo "=== Running local Repozen backup to ${TARGET_DIR} ==="
bash "${SCRIPT_DIR}/backup.sh" "${TARGET_DIR}"

if [[ -n "${AGE_RECIPIENT}" ]]; then
  if ! command -v age > /dev/null 2>&1; then
    echo "REPOZEN_BACKUP_AGE_RECIPIENT is set, but 'age' is not installed." >&2
    exit 1
  fi
  echo "=== Encrypting backup artifacts with age ==="
  for artifact in repozen.dump data.tar.gz; do
    age -r "${AGE_RECIPIENT}" -o "${TARGET_DIR}/${artifact}.age" "${TARGET_DIR}/${artifact}"
    if command -v shred > /dev/null 2>&1; then
      shred -u "${TARGET_DIR}/${artifact}"
    else
      rm -f -- "${TARGET_DIR}/${artifact}"
    fi
  done
  echo "Encrypted repozen.dump.age and data.tar.gz.age."
fi

if [[ "${LOCAL_ONLY}" == "false" ]]; then
  if [[ -z "${BACKUP_REMOTE}" ]]; then
    echo "REPOZEN_BACKUP_REMOTE is empty. Configure it in .env or pass --local-only." >&2
    exit 1
  fi
  if ! command -v rclone > /dev/null 2>&1; then
    echo "'rclone' is not installed; cannot upload off-server backup." >&2
    exit 1
  fi
  DEST="${BACKUP_REMOTE%/}/${STAMP}"
  echo "=== Uploading backup to ${DEST} ==="
  rclone copy --retries 3 --low-level-retries 10 "${TARGET_DIR}" "${DEST}"

  if [[ "${REMOTE_RETENTION_DAYS}" -gt 0 ]]; then
    echo "=== Pruning remote backups older than ${REMOTE_RETENTION_DAYS} days ==="
    rclone delete --min-age "${REMOTE_RETENTION_DAYS}d" "${BACKUP_REMOTE%/}"
    rclone rmdirs --leave-root "${BACKUP_REMOTE%/}" || true
  fi
else
  echo "=== Skipping remote upload (--local-only) ==="
fi

if [[ "${LOCAL_RETENTION_DAYS}" -gt 0 ]]; then
  echo "=== Pruning local backups older than ${LOCAL_RETENTION_DAYS} days ==="
  find "${BACKUP_ROOT}" -mindepth 1 -maxdepth 1 -type d \
    -regextype posix-extended -regex '.*/[0-9]{8}T[0-9]{6}Z$' \
    -mtime "+${LOCAL_RETENTION_DAYS}" -exec rm -rf -- {} +
fi

echo "=== Off-server backup completed: ${STAMP} ==="
