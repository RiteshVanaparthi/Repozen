#!/usr/bin/env bash
set -euo pipefail

# One-time bootstrap script for a fresh Ubuntu 24.04 DigitalOcean droplet (4 vCPU / 8 GB RAM).
# Installs Docker Engine + Compose v2, UFW firewall, fail2ban, rclone, age,
# unattended security upgrades, a 4 GB swapfile, /opt/repozen, and a daily
# systemd timer for automated off-server backups.
#
# Usage (as root on the droplet):
#   sudo bash bootstrap-droplet.sh
# Optional env overrides:
#   DEPLOY_DIR=/opt/repozen SSH_PORT=22 SWAP_SIZE_GB=4 sudo -E bash bootstrap-droplet.sh

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run this script as root (e.g. sudo bash bootstrap-droplet.sh)." >&2
  exit 1
fi

DEPLOY_DIR="${DEPLOY_DIR:-/opt/repozen}"
SSH_PORT="${SSH_PORT:-22}"
SWAP_SIZE_GB="${SWAP_SIZE_GB:-4}"

echo "=== [1/7] Installing base packages and security tools ==="
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  age \
  ca-certificates \
  curl \
  fail2ban \
  gnupg \
  jq \
  rclone \
  ufw \
  unattended-upgrades

echo "=== [2/7] Installing Docker Engine and Compose v2 ==="
if ! command -v docker > /dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y --no-install-recommends \
    docker-ce \
    docker-ce-cli \
    containerd.io \
    docker-buildx-plugin \
    docker-compose-plugin
  systemctl enable --now docker
else
  echo "Docker already installed: $(docker --version)"
fi

echo "=== [3/7] Configuring ${SWAP_SIZE_GB}G swapfile ==="
if ! swapon --show | grep -q '^'; then
  fallocate -l "${SWAP_SIZE_GB}G" /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  if ! grep -q '^/swapfile ' /etc/fstab; then
    echo '/swapfile none swap sw 0 0' >> /etc/fstab
  fi
  sysctl -w vm.swappiness=10
  echo 'vm.swappiness=10' > /etc/sysctl.d/99-repozen-swap.conf
else
  echo "Swap already active."
fi

echo "=== [4/7] Configuring UFW firewall ==="
ufw default deny incoming
ufw default allow outgoing
ufw allow "${SSH_PORT}/tcp" comment "SSH"
ufw allow 80/tcp comment "HTTP (ACME / redirect to HTTPS)"
ufw allow 443/tcp comment "HTTPS"
ufw allow 443/udp comment "HTTP/3 (QUIC)"
ufw --force enable
ufw status verbose

echo "=== [5/7] Enabling fail2ban and unattended security upgrades ==="
systemctl enable --now fail2ban
dpkg-reconfigure -f noninteractive unattended-upgrades || true

echo "=== [6/7] Preparing deployment directories at ${DEPLOY_DIR} ==="
mkdir -p "${DEPLOY_DIR}/infra/caddy" "${DEPLOY_DIR}/infra/scripts" "${DEPLOY_DIR}/backups"
chmod 700 "${DEPLOY_DIR}/backups"

echo "=== [7/7] Installing daily off-server backup systemd timer ==="
cat > /etc/systemd/system/repozen-backup.service <<EOF
[Unit]
Description=Repozen PostgreSQL and data off-server backup
After=docker.service
Requires=docker.service

[Service]
Type=oneshot
WorkingDirectory=${DEPLOY_DIR}
ExecStart=${DEPLOY_DIR}/infra/scripts/backup-offserver.sh
Nice=10
IOSchedulingClass=idle
EOF

cat > /etc/systemd/system/repozen-backup.timer <<'EOF'
[Unit]
Description=Run Repozen backup daily at 02:30 IST (21:00 UTC)

[Timer]
OnCalendar=*-*-* 21:00:00 UTC
RandomizedDelaySec=15m
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable repozen-backup.timer
echo "Timer installed (not started until you configure REPOZEN_BACKUP_REMOTE in ${DEPLOY_DIR}/.env)."
echo "Enable immediately after configuring rclone: sudo systemctl start repozen-backup.timer"

echo "=== Bootstrap complete ==="
echo "Next steps:"
echo "  1. Create a dedicated deploy user (optional) or use your SSH sudo user."
echo "  2. Copy docker-compose.yml, docker-compose.prod.yml, and infra/ into ${DEPLOY_DIR}."
echo "  3. Create ${DEPLOY_DIR}/.env (chmod 600) from infra/env/production.env.example."
echo "  4. Configure rclone ('sudo rclone config') for DigitalOcean Spaces / S3 / B2 / R2."
echo "  5. Start the stack and enable repozen-backup.timer."
