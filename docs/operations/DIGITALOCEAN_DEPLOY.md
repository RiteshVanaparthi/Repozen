# Deploying Repozen on DigitalOcean (Bangalore `blr1`)

Target architecture:
- **Hosting:** DigitalOcean Droplet — Bangalore (`blr1`), Ubuntu 24.04 LTS, **4 vCPU / 8 GB RAM** (Basic Regular/Premium Intel or AMD)
- **Runtime:** Docker Compose ([docker-compose.yml](../../docker-compose.yml) + [docker-compose.prod.yml](../../docker-compose.prod.yml))
- **Reverse Proxy & TLS:** Caddy ([infra/caddy/Caddyfile](../caddy/Caddyfile)) with automatic HTTPS (Let's Encrypt + automatic ZeroSSL fallback)
- **Core Services:** `web` (React + Nginx), `api` (FastAPI), `worker` (RQ + Gitleaks + Semgrep), `migrate` (Alembic), `postgres` (PostgreSQL 16), `redis` (Redis 7)
- **AI:** External HTTPS OpenAI-compatible provider by default (optional self-hosted `ollama` profile available via `COMPOSE_PROFILES=ai`)
- **CI/CD:** GitHub Actions → GHCR → SSH deploy ([.github/workflows/deploy.yml](../../.github/workflows/deploy.yml))
- **Backups:** Daily encrypted off-server backups via `rclone` + optional `age` ([infra/scripts/backup-offserver.sh](../scripts/backup-offserver.sh))

---

## 1. Provision the DigitalOcean Droplet

1. In DigitalOcean, create a **Droplet**:
   - **Region:** Bangalore (`blr1`)
   - **Image:** Ubuntu 24.04 (LTS) x64
   - **Size:** Basic — **4 vCPU / 8 GB RAM / 160 GB SSD** (or CPU-Optimized / Premium Intel)
   - **Authentication:** SSH Key (do not use password auth)
   - **Monitoring:** Enable DigitalOcean Monitoring (free CPU/RAM/disk alerts)
2. Attach a **DigitalOcean Cloud Firewall** to the droplet:
   - Inbound: `SSH (22/tcp)` (restrict to your IP if static), `HTTP (80/tcp)`, `HTTPS (443/tcp)`, `HTTP/3 (443/udp)`
   - Outbound: Allow all (needed for OSV advisories, package outdated checks, GitHub tarballs, SMTP, backups, ACME)
3. Note your droplet's public IPv4 address (for example, `203.0.113.10`).

---

## 2. Bootstrap the Droplet (One-Time)

SSH into the droplet and copy [bootstrap-droplet.sh](../scripts/bootstrap-droplet.sh) (or clone the repo temporarily to run it):

```bash
ssh root@YOUR_DROPLET_IP
curl -fsSLO https://raw.githubusercontent.com/RiteshVanaparthi/Repozen/main/infra/scripts/bootstrap-droplet.sh
bash bootstrap-droplet.sh
```

> If you are deploying from a branch before merging to `main`, upload `infra/scripts/bootstrap-droplet.sh` via `scp` instead.

This installs Docker Engine + Compose v2, UFW (`22`, `80`, `443/tcp`, `443/udp`), `fail2ban`, `rclone`, `age`, unattended security upgrades, a 4 GB swapfile, `/opt/repozen`, and the `repozen-backup.timer` systemd unit (daily at `02:30 IST` / `21:00 UTC`).

---

## 3. Set Up Free-Tier SMTP (Required in Production)

Repozen enforces `REPOZEN_MAIL_HOST` and `REPOZEN_MAIL_FROM` with STARTTLS/SSL when `REPOZEN_ENVIRONMENT=production`.

Recommended free options:
- **Brevo (Free):** 300 emails/day — `smtp-relay.brevo.com`, port `587`, `starttls`. Free-tier emails include Brevo branding.
- **Resend (Free):** 100 emails/day (3,000/month) — `smtp.resend.com`, port `587`, `starttls`, username `resend`, password `<your re_... API key>`. Clean branding, requires a verified custom domain.

> **Important deliverability note:** Sending from a consumer `@gmail.com` address through third-party SMTP relays fails DMARC checks and commonly lands in spam. For reliable password resets and workspace invitations, add a custom domain and configure its SPF/DKIM/DMARC records in Brevo or Resend.

---

## 4. Configure `/opt/repozen/.env`

Copy the compose/infra files to `/opt/repozen` (from your workstation):

```bash
tar -czf - docker-compose.yml docker-compose.prod.yml infra/caddy infra/scripts infra/env/production.env.example \
  | ssh root@YOUR_DROPLET_IP "tar -xzf - -C /opt/repozen && chmod +x /opt/repozen/infra/scripts/*.sh"
```

On the droplet, create `.env` from the template and lock down its permissions:

```bash
cd /opt/repozen
cp infra/env/production.env.example .env
chmod 600 .env
```

Generate three **distinct** 64-hex-character secrets:

```bash
echo "REPOZEN_SECRET_KEY=$(openssl rand -hex 32)"
echo "REPOZEN_ENCRYPTION_KEY=$(openssl rand -hex 32)"
echo "POSTGRES_PASSWORD=$(openssl rand -hex 32)"
```

Edit `/opt/repozen/.env` (`nano .env`) and fill in:
- `REPOZEN_DOMAIN`: `YOUR-DROPLET-IP.sslip.io` (e.g. `203-0-113-10.sslip.io` — dashes or dots both work)
- `REPOZEN_ACME_EMAIL`: your real email (used by Let's Encrypt / ZeroSSL for TLS certificate notices)
- `REPOZEN_PUBLIC_WEB_URL`: `https://YOUR-DROPLET-IP.sslip.io`
- `REPOZEN_ALLOWED_ORIGINS`: `https://YOUR-DROPLET-IP.sslip.io`
- `REPOZEN_SECRET_KEY`, `REPOZEN_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`: the three distinct values generated above
- `REPOZEN_MAIL_HOST`, `REPOZEN_MAIL_PORT`, `REPOZEN_MAIL_USERNAME`, `REPOZEN_MAIL_PASSWORD`, `REPOZEN_MAIL_FROM`, `REPOZEN_MAIL_SECURITY`
- Keep `REPOZEN_AI_ENABLED=true` (required for External AI as well as Ollama).

> **sslip.io TLS tip:** Let's Encrypt occasionally hits shared weekly rate limits on `sslip.io`. Caddy automatically falls back to ZeroSSL and persists certificates in the `caddy_data` volume so restarts never re-request certs. If Let's Encrypt retries slow down issuance, uncomment `acme_ca https://acme.zerossl.com/v2/DV90` in `/opt/repozen/infra/caddy/Caddyfile` and run `docker compose restart caddy`.

---

## 5. Configure GitHub Actions CI/CD (GHCR → Droplet)

1. Generate a dedicated SSH deploy key on your workstation (no passphrase):
   ```bash
   ssh-keygen -t ed25519 -C "repozen-github-actions" -f ~/.ssh/repozen_deploy -N ""
   ```
2. Append the **public** key (`~/.ssh/repozen_deploy.pub`) to `/root/.ssh/authorized_keys` (or your dedicated deploy user's `~/.ssh/authorized_keys`) on the droplet.
3. Capture the droplet's verified SSH host key:
   ```bash
   ssh-keyscan -p 22 YOUR_DROPLET_IP
   ```
4. In GitHub → **Settings → Secrets and variables → Actions**:
   - **Secrets** (ideally inside a `production` Environment):
     - `DO_HOST`: droplet public IP
     - `DO_USER`: `root` (or dedicated deploy user in the `docker` group)
     - `DO_SSH_KEY`: contents of `~/.ssh/repozen_deploy` (private key)
     - `DO_KNOWN_HOSTS`: output of `ssh-keyscan` above
     - *(Optional)* `DO_PORT`: SSH port if not `22`
     - *(Optional)* `DO_DEPLOY_PATH`: defaults to `/opt/repozen`
   - **Variables:**
     - `DO_DEPLOY_ENABLED`: set to `true` **after** the first manual deploy succeeds to enable automatic deploys on every push to `main`.
5. Run **Actions → Deploy Repozen (DigitalOcean) → Run workflow** (leave `image_tag` blank).
   - GitHub Actions builds `repozen-api`, `repozen-worker`, and `repozen-web`, pushes them to GHCR, syncs Compose/Caddy/scripts to `/opt/repozen`, pulls the images, runs `alembic upgrade head`, starts the stack, and verifies `https://<domain>/readyz` returns `200` and `/metrics` returns `404`.
6. *(Optional)* In GitHub → **Packages**, change `repozen-api`, `repozen-worker`, and `repozen-web` visibility to **Public** so manual `docker compose pull` commands on the droplet work without authenticating (the deploy workflow already logs in transiently and logs out after pulling).

### Alternative: First Deploy Directly from Source (Without Waiting for GHCR)

If you prefer not to run GitHub Actions first, clone the full repo into `/opt/repozen`, configure `.env`, and build once locally on the droplet:

```bash
cd /opt/repozen
COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml docker compose up -d --build
```

---

## 6. Configure Automated Off-Server Backups

1. Create an S3-compatible bucket:
   - **DigitalOcean Spaces** (`blr1` — if `blr1` throttles new bucket creation, use `sgp1` Singapore), or **Backblaze B2**, or **Cloudflare R2**.
   - Create a scoped access key/secret limited to that bucket.
2. *(Recommended)* Generate an `age` encryption keypair **offline on your laptop**:
   ```bash
   age-keygen -o repozen-backup-key.txt
   ```
   Store `repozen-backup-key.txt` safely in your password manager (NEVER on the droplet!). Put only the public `age1...` key in `REPOZEN_BACKUP_AGE_RECIPIENT` in `/opt/repozen/.env`.
3. Configure `rclone` on the droplet:
   ```bash
   sudo rclone config
   # Create remote named "spaces" (S3-compatible -> DigitalOcean Spaces -> endpoint blr1.digitaloceanspaces.com or sgp1.digitaloceanspaces.com)
   ```
4. Set `REPOZEN_BACKUP_REMOTE=spaces:your-bucket/repozen` in `/opt/repozen/.env`.
5. Test once manually and enable the daily timer:
   ```bash
   cd /opt/repozen
   ./infra/scripts/backup-offserver.sh
   sudo systemctl start repozen-backup.timer
   sudo systemctl list-timers repozen-backup.timer
   ```
6. Restore verification (run quarterly on a staging box):
   - Download `repozen.dump` and `data.tar.gz` (decrypt `.age` files locally with `age -d -i repozen-backup-key.txt`).
   - Run `COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml ./infra/scripts/restore.sh /path/to/backup-dir`.

---

## 7. Enabling External AI (Default) vs Optional Self-Hosted Ollama

- **External AI (recommended for 4 vCPU / 8 GB RAM):**
  Sign in to Repozen → **Settings → AI**, choose **OpenAI-compatible**, enter your HTTPS provider base URL, API key, and model, acknowledge the external data disclosure, and enable external AI for the workspace. Outbound payloads are redacted before leaving the server.
- **Self-hosted Ollama (optional):**
  On 8 GB RAM CPU-only hardware, reserve Ollama for tiny quantized models (1B–3B) or upgrade the droplet to 16 GB RAM first. To enable it:
  1. Set `COMPOSE_PROFILES=ai` in `/opt/repozen/.env`.
  2. Run `docker compose up -d ollama`.
  3. Pull a small model: `docker compose exec ollama ollama pull qwen2.5-coder:1.5b` (or `llama3.2:1b`).
  4. In Repozen **Settings → AI**, choose **Local Ollama**.

---

## 8. Smoke Checks, Rollbacks & Switching to a Custom Domain

### Smoke checks
```bash
curl -fsS https://YOUR_DOMAIN/healthz
curl -fsS https://YOUR_DOMAIN/readyz
curl -i  https://YOUR_DOMAIN/metrics   # MUST return 404
curl -fsS http://127.0.0.1:8000/metrics # internal host-only metrics
docker compose ps
```

### Rollback
Go to **Actions → Deploy Repozen (DigitalOcean) → Run workflow** and enter the previous known-good `sha-XXXXXXX` tag in `image_tag`. (Note: database schema migrations are forward-only; restore a pre-deploy backup if rolling back across an incompatible migration.)

### Switching from `sslip.io` to a custom domain later
1. Point an `A` record (`app.yourdomain.com`) to `YOUR_DROPLET_IP`.
2. Update `REPOZEN_DOMAIN`, `REPOZEN_PUBLIC_WEB_URL`, and `REPOZEN_ALLOWED_ORIGINS` in `/opt/repozen/.env`.
3. Run:
   ```bash
   cd /opt/repozen
   docker compose up -d --force-recreate caddy api worker
   ```
   Caddy automatically fetches a Let's Encrypt certificate for the custom domain.
