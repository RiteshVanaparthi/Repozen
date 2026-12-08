# Repozen — Deployment, Backup, Retention & Operations Guide

## 1. Local Development Startup

### Backend (SQLite + Inline Jobs)
```bash
cd backend
python -m venv ../.venv
# Activate venv, then:
pip install -e ".[dev]"
alembic upgrade head
uvicorn repozen.main:app --reload --port 8000
```

Optional demo workspace seeding (dev only; forbidden in production):
```bash
REPOZEN_SEED_DEMO=true uvicorn repozen.main:app --reload --port 8000
```

### Frontend (React + Vite)
```bash
cd apps/web
npm install
npm run dev
```
Open `http://localhost:5173`. Vite proxies `/api`, `/healthz`, `/readyz`, and `/metrics` to `http://localhost:8000`.

## 2. Single-Host Docker Compose Deployment

1. Copy `.env.example` to `.env` and populate production secrets:
   - `REPOZEN_ENVIRONMENT=production`
   - `REPOZEN_SECRET_KEY` (at least 32 random chars)
   - `REPOZEN_ENCRYPTION_KEY` (valid Fernet key or high-entropy passphrase)
   - `REPOZEN_SECURE_COOKIES=true` (behind TLS reverse proxy)
   - `POSTGRES_PASSWORD` (strong database password)
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
   Optional local Ollama AI profile:
   ```bash
   docker compose --profile ai up -d --build
   ```
3. Verify health:
   - `GET /healthz` (liveness)
   - `GET /readyz` (PostgreSQL + Redis readiness)
   - `GET /metrics` (queue depth, scanner availability, job durations)

## 3. Scalable Cloud Reference Architecture

- **Web Tier:** Static bundle (`apps/web/dist`) behind CDN / Nginx TLS termination.
- **API Tier:** Horizontally scaled stateless FastAPI replicas behind HTTPS load balancer (`REPOZEN_JOB_QUEUE=rq`).
- **Worker Tier:** Autoscale RQ worker pods (`repozen-worker`) with `no-new-privileges`, read-only rootfs where practical, CPU/memory/PID quotas, and restricted outbound egress.
- **Data Tier:** Managed PostgreSQL (with automated PITR snapshots) + Redis + encrypted persistent volume / object store for repository snapshots.

## 4. Backup, Restore & Retention

- **Backup:** `./infra/scripts/backup.sh ./backups/daily` (creates `pg_dump -Fc` + `data.tar.gz`).
- **Restore:** `./infra/scripts/restore.sh ./backups/daily`. Test restoration quarterly in an isolated staging environment.
- **Retention & Deletion:** Deleting a repository (`DELETE /api/v1/repositories/{id}`) or workspace (`DELETE /api/v1/workspaces/{id}`) removes database records and deletes all extracted snapshots and uploaded archives from disk (`remove_repository_data`). Historical snapshots beyond `REPOZEN_SNAPSHOT_KEEP` (default `2`) are automatically pruned after indexing.
