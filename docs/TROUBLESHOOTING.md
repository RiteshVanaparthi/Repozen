# Repozen — Troubleshooting Guide

## Startup & Configuration Errors
- **`Invalid production configuration` on startup:** When `REPOZEN_ENVIRONMENT=production`, Repozen enforces strong `REPOZEN_SECRET_KEY` (>= 32 chars), `REPOZEN_ENCRYPTION_KEY`, `REPOZEN_SECURE_COOKIES=true`, PostgreSQL `DATABASE_URL`, `REPOZEN_JOB_QUEUE=rq`, and `REPOZEN_SEED_DEMO=false`. Check `.env`.
- **`/readyz` returns 503:** Verify PostgreSQL and Redis are reachable and `alembic upgrade head` has been run.

## Scanners & Indexing Issues
- **`degraded` scanner status ("Gitleaks/Semgrep not installed"):** Install `gitleaks` / `semgrep` binaries or use `infra/docker/worker.Dockerfile` (which bundles both). When absent, Repozen transparently runs built-in rulesets and records a coverage warning.
- **`unsupported lockfile` warnings (`yarn.lock`, `pnpm-lock.yaml`):** Repozen parses Poetry lockfiles alongside `package-lock.json` (v1/v2/v3), `package.json`, `requirements.txt`, `pyproject.toml`, `Pipfile`, `Pipfile.lock`, `setup.cfg`, `pom.xml`, `build.gradle(.kts)`, `go.mod`, and `Cargo.toml`. Poetry constraints that cannot select one locked version are reported as warnings rather than guessed.
- **Archive rejected during upload:** Check `REPOZEN_UPLOAD_MAX_MB` (default 50 MB), compression ratio (`200`), entry count (`20000`), and ensure the ZIP contains no symlinks or `..` traversal paths.

## Frontend / CSRF Errors
- **`403 csrf_failed` or `origin_not_allowed`:** Ensure `REPOZEN_ALLOWED_ORIGINS` and `REPOZEN_PUBLIC_WEB_URL` match your browser URL (e.g. `http://localhost:5173` in dev or `http://localhost:8080` in Docker).
