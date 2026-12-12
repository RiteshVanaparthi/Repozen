#!/usr/bin/env bash
set -Eeuo pipefail

# Destructive recovery drill for the disposable Compose stack in GitHub Actions.
# Do not run this against a deployment containing user data.
if [[ "${CI:-}" != true || "${GITHUB_ACTIONS:-}" != true ]]; then
  echo "This destructive recovery drill is restricted to GitHub Actions CI." >&2
  exit 1
fi

on_error() {
  local status=$?
  echo "::error title=Backup restore drill::Command failed at line ${BASH_LINENO[0]:-unknown} (exit ${status}): ${BASH_COMMAND}"
  docker compose ps --all || true
}
trap on_error ERR
: "${RUNNER_TEMP:?RUNNER_TEMP must point to an isolated temporary directory}"
backup_dir="$(mktemp -d "${RUNNER_TEMP%/}/repozen-restore-drill.XXXXXX")"
case "${backup_dir}" in
  "${RUNNER_TEMP%/}"/repozen-restore-drill.*) ;;
  *) echo "Refusing unsafe temporary backup path: ${backup_dir}" >&2; exit 1 ;;
esac
chmod 700 "${backup_dir}"
trap 'rm -rf -- "${backup_dir}"' EXIT

repository_count() {
  docker compose exec -T postgres sh -ec \
    'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "SELECT COUNT(*) FROM repositories"'
}

assert_equal() {
  local label="$1"
  local expected="$2"
  local actual="$3"
  if [[ "${expected}" != "${actual}" ]]; then
    echo "::error title=Backup restore drill::${label} mismatch: expected '${expected}', got '${actual}'."
    exit 1
  fi
}

assert_mode() {
  local path="$1"
  local expected="$2"
  local actual
  actual="$(stat -c '%a' "${path}")"
  assert_equal "Permissions for ${path}" "${expected}" "${actual}"
}

data_digest() {
  docker compose exec -T api python -c \
    'from pathlib import Path; import hashlib; root=Path("/app/data"); files=sorted(p for p in root.rglob("*") if p.is_file()); payload=b"".join(p.relative_to(root).as_posix().encode()+b"\0"+p.read_bytes()+b"\0" for p in files); print(hashlib.sha256(payload).hexdigest())'
}

expected_repositories="$(repository_count | tr -d '\r')"
if [[ ! "${expected_repositories}" =~ ^[1-9][0-9]*$ ]]; then
  echo "::error title=Backup restore drill::Expected indexed repositories before the drill; found '${expected_repositories:-empty}'."
  exit 1
fi
expected_data="$(data_digest | tr -d '\r')"
if [[ ! "${expected_data}" =~ ^[a-f0-9]{64}$ ]]; then
  echo "::error title=Backup restore drill::Expected repository data files before the drill; no valid data digest was returned."
  exit 1
fi

started_at="$(date +%s)"
echo "Creating recovery backup for ${expected_repositories} repositories ..."
./infra/scripts/backup.sh "${backup_dir}"
assert_mode "${backup_dir}" 700
assert_mode "${backup_dir}/repozen.dump" 600
assert_mode "${backup_dir}/data.tar.gz" 600
if [[ ! -s "${backup_dir}/repozen.dump" || ! -s "${backup_dir}/data.tar.gz" ]]; then
  echo "::error title=Backup restore drill::Backup script produced an empty database or repository-data archive."
  exit 1
fi

# Deliberately remove the recovered records and files only from this ephemeral
# Compose stack so the drill proves it can put both durable stores back.
docker compose exec -T postgres sh -ec \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -c "DELETE FROM repositories"'
docker compose exec -T api python -c \
  'from pathlib import Path; root=Path("/app/data"); [p.unlink() for p in root.rglob("*") if p.is_file()]'

remaining_repositories="$(repository_count | tr -d '\r')"
assert_equal "Repository count after destructive drill step" 0 "${remaining_repositories}"
empty_data_digest="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
remaining_data="$(data_digest | tr -d '\r')"
assert_equal "Data digest after destructive drill step" "${empty_data_digest}" "${remaining_data}"

./infra/scripts/restore.sh "${backup_dir}"
deadline="$(( $(date +%s) + 90 ))"
until curl --fail --silent http://127.0.0.1:8000/readyz > /dev/null; do
  if (( $(date +%s) >= deadline )); then
    docker compose logs --no-color
    echo "::error title=Backup restore drill::Direct API readiness failed after restore; HTTP status $(curl --silent --output /dev/null --write-out '%{http_code}' http://127.0.0.1:8000/readyz || true)."
    exit 1
  fi
  sleep 2
done
if ! curl --fail --silent http://127.0.0.1:8080/readyz > /dev/null; then
  docker compose logs --no-color
  echo "::error title=Backup restore drill::Direct API is ready, but readiness through the web proxy failed; HTTP status $(curl --silent --output /dev/null --write-out '%{http_code}' http://127.0.0.1:8080/readyz || true)."
  exit 1
fi
restored_repositories="$(repository_count | tr -d '\r')"
restored_data="$(data_digest | tr -d '\r')"
assert_equal "Restored repository count" "${expected_repositories}" "${restored_repositories}"
assert_equal "Restored repository-data digest" "${expected_data}" "${restored_data}"

elapsed_seconds="$(( $(date +%s) - started_at ))"
echo "Compose backup/restore drill passed: ${restored_repositories} repositories and repository-data digest restored in ${elapsed_seconds}s (CI-only measurement)."
