#!/usr/bin/env bash
set -euo pipefail

# One-time bootstrap script for an Oracle Cloud Always Free Ubuntu 24.04 ARM64 VM
# (Ampere A1: 2 OCPU / 12 GB RAM / 100 GB boot volume).
#
# Usage (as root / sudo on the VM):
#   sudo bash bootstrap-oci.sh

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run this script as root (e.g. sudo bash bootstrap-oci.sh)." >&2
  exit 1
fi

ARCH="$(uname -m)"
echo "=== Detected architecture: ${ARCH} ==="
if [[ "${ARCH}" != "aarch64" ]]; then
  echo "WARNING: Expected aarch64 (OCI Ampere A1), got ${ARCH}. Continuing anyway." >&2
fi

echo "=== [1/5] Installing base packages ==="
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  age \
  ca-certificates \
  curl \
  fail2ban \
  git \
  gnupg \
  jq \
  rclone \
  unattended-upgrades

echo "=== [2/5] Installing Docker Engine and Compose v2 ==="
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

if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
  usermod -aG docker "${SUDO_USER}" || true
  echo "Added ${SUDO_USER} to docker group (reconnect SSH for group to take effect)."
fi

echo "=== [3/5] Configuring 4G swapfile safety net ==="
if ! swapon --show | grep -q '^'; then
  fallocate -l 4G /swapfile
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

echo "=== [4/5] Opening HTTP (80/tcp), HTTPS (443/tcp), and HTTP/3 (443/udp) ==="
# OCI Ubuntu images typically ship with netfilter-persistent + a trailing REJECT
# rule on INPUT. Insert ACCEPT rules before REJECT without disturbing SSH or VCN rules.
if command -v netfilter-persistent > /dev/null 2>&1; then
  reject_line="$(iptables -L INPUT --line-numbers -n | awk '$2 == "REJECT" { print $1; exit }')"
  for spec in "tcp:80" "tcp:443" "udp:443"; do
    proto="${spec%%:*}"
    port="${spec##*:}"
    if ! iptables -C INPUT -p "${proto}" --dport "${port}" -m state --state NEW -j ACCEPT 2>/dev/null; then
      if [[ -n "${reject_line}" ]]; then
        iptables -I INPUT "${reject_line}" -p "${proto}" --dport "${port}" -m state --state NEW -j ACCEPT
        reject_line=$((reject_line + 1))
      else
        iptables -A INPUT -p "${proto}" --dport "${port}" -m state --state NEW -j ACCEPT
      fi
      echo "Added iptables ACCEPT for ${port}/${proto}"
    fi
  done
  netfilter-persistent save
elif command -v ufw > /dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow 80/tcp comment "HTTP (ACME / redirect)"
  ufw allow 443/tcp comment "HTTPS"
  ufw allow 443/udp comment "HTTP/3 (QUIC)"
  ufw status
else
  echo "No active netfilter-persistent or UFW detected. Verify host firewall allows 80/tcp, 443/tcp, 443/udp."
fi

echo "=== [5/5] Enabling fail2ban and unattended security upgrades ==="
systemctl enable --now fail2ban
dpkg-reconfigure -f noninteractive unattended-upgrades || true

echo "=== OCI ARM64 bootstrap complete ==="
echo "Reminder: Also allow ingress 80/tcp, 443/tcp, and 443/udp in your OCI VCN Security List."
echo "Next: clone Repozen, configure .env from infra/env/oci.env.example, and run:"
echo "  docker compose -f docker-compose.yml -f docker-compose.public.yml up -d --build"
