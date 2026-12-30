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
   - `REPOZEN_ENCRYPTION_KEY` (at least 32 random chars, separate from the secret key)
   - `REPOZEN_SECURE_COOKIES=true` (behind TLS reverse proxy)
   - `POSTGRES_PASSWORD` (at least 32 URL-safe random characters; `openssl rand -hex 32` is suitable)
   - `REPOZEN_PUBLIC_WEB_URL` and `REPOZEN_ALLOWED_ORIGINS` (the same public HTTPS origin). GitHub webhook URLs are generated strictly from `REPOZEN_PUBLIC_WEB_URL` so internal HTTP reverse-proxy hops cannot downgrade the scheme.
   - Optional AI service allowlist: `REPOZEN_OLLAMA_ALLOWED_HOSTS` (comma-separated hostnames). When `--profile ai` is enabled in Compose, Ollama stays strictly on the private `ollama_internal` network with no published host port.
   - `REPOZEN_MAIL_HOST`, `REPOZEN_MAIL_FROM`, and credentials when required by the SMTP relay. Production requires STARTTLS or implicit TLS; use `REPOZEN_MAIL_SECURITY=starttls` (commonly port 587) or `ssl` (commonly port 465). Delivery uses a bounded timeout. The API and worker containers need these settings; the worker sends encrypted outbox messages and retries them. Do not pass mail credentials to the migration or web containers.
   - The Compose web and API ports bind to `127.0.0.1` by default. Put a TLS reverse proxy in front of `127.0.0.1:8080`; the API listens on `127.0.0.1:8000` for local operations and internal monitoring.
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
   Compose runs the one-shot `migrate` service before the API and worker start. For other deployment platforms, run `alembic upgrade head` as a release job before rolling out application instances.
   Optional local Ollama AI profile:
   ```bash
   docker compose --profile ai up -d --build
   ```
3. Verify health:
   - `GET /healthz` (liveness)
   - `GET /readyz` (PostgreSQL + Redis readiness)
   - `GET http://127.0.0.1:8000/metrics` from the host or scrape `http://api:8000/metrics` from an internal monitoring service; the public web proxy returns 404 for metrics. Recommended alert rules for stuck jobs, queue age, repeated indexing failures, and scanner failures are in [docs/operations/alerts.yml](operations/alerts.yml).

## 3. Scalable Cloud Reference Architecture

- **Web Tier:** Static bundle (`apps/web/dist`) behind CDN / Nginx TLS termination.
- **API Tier:** Horizontally scaled stateless FastAPI replicas behind HTTPS load balancer (`REPOZEN_JOB_QUEUE=rq`).
- **Worker Tier:** Autoscale RQ worker pods (`repozen-worker`) with `no-new-privileges`, read-only rootfs where practical, CPU/memory/PID quotas, and restricted outbound egress.
- **Data Tier:** Managed PostgreSQL (with automated PITR snapshots) + Redis + encrypted persistent volume / object store for repository snapshots.

## 4. Backup, Restore & Retention

- **Backup:** `./infra/scripts/backup.sh ./backups/daily` (creates `pg_dump -Fc` + `data.tar.gz` in a mode-700 directory with mode-600 artifacts; database names are read inside the Compose container). Schedule backups during a maintenance window or pause writes so database and filesystem snapshots represent the same point in time.
- **Restore:** `./infra/scripts/restore.sh ./backups/daily`. The script validates the archives, stops API/worker writes, restores PostgreSQL and repository data, then starts API/worker again. Test restoration quarterly in an isolated staging environment; CI also runs a disposable full round-trip check.
- **Retention & Deletion:** Deleting a repository (`DELETE /api/v1/repositories/{id}`) or workspace (`DELETE /api/v1/workspaces/{id}`) removes database records and deletes all extracted snapshots and uploaded archives from disk (`remove_repository_data`). Historical snapshots beyond `REPOZEN_SNAPSHOT_KEEP` (default `2`) are automatically pruned after indexing.

## 5. Free-Tier Oracle Cloud (OCI) ARM64 Guide

For step-by-step instructions to deploy the full Compose stack with DuckDNS, Caddy automatic HTTPS, Mailjet Free SMTP, and `REPOZEN_AI_ENABLED=false` on Oracle Cloud Always Free (Ubuntu 24.04 ARM64), see [OCI_DEPLOY.md](operations/OCI_DEPLOY.md).
