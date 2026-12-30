# Deploying Repozen on Oracle Cloud Always Free (ARM64)

Target architecture (`$0/month` target):
- **Hosting:** Oracle Cloud Infrastructure (OCI) Always Free — **Ampere A1 (`aarch64`), 2 OCPU / 12 GB RAM, 100 GB boot volume**
- **OS:** Ubuntu 24.04 LTS ARM64
- **Containers:** Docker Engine + Docker Compose v2 ([docker-compose.yml](../../docker-compose.yml) + [docker-compose.public.yml](../../docker-compose.public.yml))
- **Hostname:** DuckDNS (`repozen-yourname.duckdns.org`)
- **Reverse Proxy & TLS:** Caddy ([infra/caddy/Caddyfile](../../infra/caddy/Caddyfile)) — automatic Let's Encrypt HTTPS, HSTS, 55 MB upload cap, `/metrics` blocked with `404`
- **Services:** `web` (React + Nginx), `api` (FastAPI), `worker` (RQ + Gitleaks + Semgrep + OSV), `migrate` (Alembic), `postgres` (PostgreSQL 16), `redis` (Redis 7)
- **Email:** Mailjet Free SMTP (`in-v3.mailjet.com:587`, STARTTLS — 6,000/month, 200/day)
- **AI:** Disabled initially (`REPOZEN_AI_ENABLED=false`) to reserve RAM/CPU for scanning

> **Important Always Free caveats:**
> - Always Free is not uptime-guaranteed. Oracle may reclaim an idle A1 instance if CPU, network, and memory utilization all stay below OCI's documented thresholds over a 7-day period.
> - Always Free A1 resources must be created in your account's **home region**. If capacity is temporarily out of stock, retry later or in a different availability domain.

---

## Phase 1 — Create the OCI A1 ARM64 VM

1. Sign up / sign in at https://cloud.oracle.com (card verification is required; Always Free resources remain `$0`).
2. **Create a Compute Instance:**
   - **Image:** Ubuntu 24.04 (Minimal or Standard) **aarch64 / ARM**
   - **Shape:** Ampere → `VM.Standard.A1.Flex` → **2 OCPUs**, **12 GB RAM**
   - **Boot volume:** **100 GB** (stays well within the 200 GB Always Free block-volume allowance)
   - **Networking:** Assign a **public IPv4 address**
   - **SSH Key:** Upload or paste your SSH public key and keep the private key on your workstation.
3. **Open OCI VCN Ingress Rules:**
   - Instance → **Subnet** → **Security List** → **Add Ingress Rules**:
     - Source `0.0.0.0/0`, TCP, destination port `80` (HTTP / ACME)
     - Source `0.0.0.0/0`, TCP, destination port `443` (HTTPS)
     - Source `0.0.0.0/0`, UDP, destination port `443` (HTTP/3)
   - Do **not** expose `5432`, `6379`, `8000`, or `8080`.
4. Note your VM's **public IPv4 address** and verify SSH works:
   ```bash
   ssh ubuntu@YOUR_OCI_IP
   uname -m   # must print: aarch64
   ```

---

## Phase 2 — Bootstrap the Server

On the VM, copy and run [bootstrap-oci.sh](../../infra/scripts/bootstrap-oci.sh) (after cloning or uploading):

```bash
git clone https://github.com/RiteshVanaparthi/Repozen.git
cd Repozen
sudo bash infra/scripts/bootstrap-oci.sh
```

Reconnect SSH once so your `ubuntu` user picks up the `docker` group.

This script installs Docker Engine + Compose v2, `git`, `curl`, `jq`, `fail2ban`, `rclone`, `age`, unattended security upgrades, a 4 GB swapfile, and opens `80/tcp`, `443/tcp`, and `443/udp` in OCI's `netfilter-persistent` `iptables` rules (without disturbing SSH or VCN rules).

---

## Phase 3 — Configure DuckDNS Hostname

1. Sign in at https://www.duckdns.org and create a subdomain (e.g. `repozen-yourname.duckdns.org`).
2. Point it to your OCI VM's public IPv4 address.
3. Verify DNS resolves to your VM before starting Caddy:
   ```bash
   getent hosts repozen-yourname.duckdns.org
   ```
   *(Optional)* If your IP ever changes, refresh it with DuckDNS's HTTPS update endpoint (keep your DuckDNS token private):
   ```bash
   curl -fsS "https://www.duckdns.org/update?domains=repozen-yourname&token=YOUR_TOKEN&ip="
   ```

---

## Phase 4 — Configure Production Secrets, Disabled AI & Mailjet SMTP

1. Copy the OCI environment template and lock down permissions:
   ```bash
   cd ~/Repozen
   cp infra/env/oci.env.example .env
   chmod 600 .env
   ```
2. Generate **three separate** 64-hex-character secrets:
   ```bash
   openssl rand -hex 32   # -> REPOZEN_SECRET_KEY
   openssl rand -hex 32   # -> REPOZEN_ENCRYPTION_KEY
   openssl rand -hex 32   # -> POSTGRES_PASSWORD
   ```
3. Set up **Mailjet Free** (https://www.mailjet.com — 6,000 emails/month, 200/day):
   - Account Settings → **REST API → API Key Management**: copy your **API Key** (SMTP username) and **Secret Key** (SMTP password).
   - **Senders & Domains**: verify your sender address before testing emails.
4. Edit `.env` (`nano .env`) and fill in:
   - `REPOZEN_DOMAIN`, `REPOZEN_ACME_EMAIL`, `REPOZEN_PUBLIC_WEB_URL`, `REPOZEN_ALLOWED_ORIGINS`
   - `REPOZEN_SECRET_KEY`, `REPOZEN_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`
   - `REPOZEN_MAIL_USERNAME` (Mailjet API key), `REPOZEN_MAIL_PASSWORD` (Mailjet Secret key), `REPOZEN_MAIL_FROM`
   - Keep `REPOZEN_AI_ENABLED=false`, `REPOZEN_SCAN_CONCURRENCY=1`, and `REPOZEN_SEED_DEMO=false`.

> **Do not commit `.env`, SSH keys, DuckDNS tokens, or Mailjet credentials to GitHub.**

---

## Phase 5 — Build Natively on ARM64 & Launch

Always build on the actual `aarch64` VM so Gitleaks (`arm64`), Semgrep, Python wheels, and pinned base images are verified on ARM64:

```bash
cd ~/Repozen
uname -m   # confirm: aarch64
docker compose -f docker-compose.yml -f docker-compose.public.yml up -d --build
```

Check container status and logs:

```bash
docker compose -f docker-compose.yml -f docker-compose.public.yml ps
docker compose -f docker-compose.yml -f docker-compose.public.yml logs --tail=100 api worker web caddy
```

Verify ARM64 scanner binaries inside the non-root worker:

```bash
docker compose exec worker id                # must be uid=10001(repozen)
docker compose exec worker gitleaks version
docker compose exec worker semgrep --version
```

Verify internal and public readiness + `/metrics` block:

```bash
curl -fsS http://127.0.0.1:8080/readyz
curl -fsS https://repozen-yourname.duckdns.org/readyz
curl -i   https://repozen-yourname.duckdns.org/metrics   # MUST return 404
```

---

## Phase 6 — Public Launch Checklist

Test the entire journey before sharing the URL:
- Open `https://repozen-yourname.duckdns.org` (valid Let's Encrypt cert, no warnings).
- Register an account and sign in.
- Trigger a password-reset email and confirm Mailjet delivers it.
- Upload a small test repository `.zip` (verify ingestion & indexing complete).
- Run a full scan (confirm Gitleaks, Semgrep, and OSV results populate, with no `failed` scanner runs).
- Export a report (SARIF / HTML / JSON / PDF).
- Check memory & disk usage:
  ```bash
  docker stats --no-stream
  df -h
  ```

---

## Backups & Off-VM Storage

Reuse Repozen's existing backup script:

```bash
cd ~/Repozen
bash infra/scripts/backup.sh ./backups/manual
```

Download backups off the VM periodically so a reclaimed/deleted VM does not lose data:

```bash
scp -r ubuntu@YOUR_OCI_IP:~/Repozen/backups/manual ./repozen-backup-$(date +%F)
```

*(Optional)* Configure `rclone` with a free-tier bucket (OCI Object Storage Always Free 20 GB or Cloudflare R2 Free 10 GB) for automated off-VM uploads.

---

## Updates & Enabling External AI Later

### Updating to a new commit
```bash
cd ~/Repozen
git pull --ff-only
docker compose -f docker-compose.yml -f docker-compose.public.yml up -d --build
```

### Enabling an external HTTPS AI provider later
`REPOZEN_AI_ENABLED` gates **both** local Ollama and external OpenAI-compatible providers. To turn on external AI later:
1. Set `REPOZEN_AI_ENABLED=true` in `.env` (keep `REPOZEN_OLLAMA_ALLOWED_HOSTS=ollama`).
2. Recreate `api` and `worker`:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.public.yml up -d --force-recreate api worker
   ```
3. Configure your external HTTPS provider per workspace under **Settings → AI** inside Repozen.
