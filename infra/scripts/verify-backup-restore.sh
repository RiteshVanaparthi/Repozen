#!/usr/bin/env bash
set -euo pipefail

# Destructive recovery drill for the disposable Compose stack in GitHub Actions.
# Do not run this against a deployment containing user data.
if [[ "${CI:-}" != true || "${GITHUB_ACTIONS:-}" != true ]]; then
  echo "This destructive recovery drill is restricted to GitHub Actions CI." >&2
  exit 1
fi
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

data_digest() {
  docker compose exec -T api python -c \
    'from pathlib import Path; import hashlib; root=Path("/app/data"); files=sorted(p for p in root.rglob("*") if p.is_file()); payload=b"".join(p.relative_to(root).as_posix().encode()+b"\0"+p.read_bytes()+b"\0" for p in files); print(hashlib.sha256(payload).hexdigest())'
}

expected_repositories="$(repository_count | tr -d '\r')"
if [[ ! "${expected_repositories}" =~ ^[1-9][0-9]*$ ]]; then
  echo "Expected indexed repositories before recovery drill; found ${expected_repositories:-empty}." >&2
  exit 1
fi
expected_data="$(data_digest | tr -d '\r')"
if [[ ! "${expected_data}" =~ ^[a-f0-9]{64}$ ]]; then
  echo "Expected repository data files before recovery drill; found none." >&2
  exit 1
fi

started_at="$(date +%s)"
./infra/scripts/backup.sh "${backup_dir}"
[[ "$(stat -c '%a' "${backup_dir}")" == 700 ]]
[[ "$(stat -c '%a' "${backup_dir}/repozen.dump")" == 600 ]]
[[ "$(stat -c '%a' "${backup_dir}/data.tar.gz")" == 600 ]]
[[ -s "${backup_dir}/repozen.dump" && -s "${backup_dir}/data.tar.gz" ]]

# Deliberately remove the recovered records and files only from this ephemeral
# Compose stack so the drill proves it can put both durable stores back.
docker compose exec -T postgres sh -ec \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -c "DELETE FROM repositories"'
docker compose exec -T api python -c \
  'from pathlib import Path; root=Path("/app/data"); [p.unlink() for p in root.rglob("*") if p.is_file()]'

[[ "$(repository_count | tr -d '\r')" == 0 ]]
empty_data_digest="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
if [[ "$(data_digest | tr -d '\r')" != "${empty_data_digest}" ]]; then
  echo "Expected data removal to leave the storage volume empty." >&2
  exit 1
fi

./infra/scripts/restore.sh "${backup_dir}"
deadline="$(( $(date +%s) + 240 ))"
until curl --fail --silent http://127.0.0.1:8080/readyz > /dev/null; do
  if (( $(date +%s) >= deadline )); then
    docker compose logs --no-color
    echo "API did not become ready after database and filesystem restore." >&2
    exit 1
  fi
  sleep 2
done
restored_repositories="$(repository_count | tr -d '\r')"
restored_data="$(data_digest | tr -d '\r')"
[[ "${restored_repositories}" == "${expected_repositories}" ]]
[[ "${restored_data}" == "${expected_data}" ]]

elapsed_seconds="$(( $(date +%s) - started_at ))"
echo "Compose backup/restore drill passed: ${restored_repositories} repositories and repository-data digest restored in ${elapsed_seconds}s (CI-only measurement)."
