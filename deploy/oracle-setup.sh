#!/usr/bin/env bash
# Provision the Pong Odds API host on a fresh Ubuntu 22.04/24.04 or
# Oracle Linux 8/9 VM (Oracle Cloud Always Free works great).
#
# Usage (as sudo/root on the VM):
#   sudo bash deploy/oracle-setup.sh <api-domain> [pages-origin] [api-port] [caddy|tunnel]
#
#   api-domain    DNS A record already pointing at this VM, e.g.
#                 api.pong.example.com — Caddy issues TLS for it.
#   pages-origin  Optional SPA origin to allow via CORS, e.g.
#                 https://pong-odds.pages.dev
#
# Idempotent: re-running pulls the repo, refreshes deps, and re-syncs units.
set -euo pipefail

DOMAIN="${1:?usage: oracle-setup.sh <api-domain> [pages-origin]}"
PAGES_ORIGIN="${2:-}"
API_PORT="${3:-8000}"
PROXY_MODE="${4:-caddy}"
REPO_URL="https://github.com/gmalbert/table-tennis.git"
REPO_BRANCH="${PONG_REPO_BRANCH:-main}"
APP_DIR="/opt/table-tennis"
APP_USER="pong"

if [[ $EUID -ne 0 ]]; then
  echo "run with sudo" >&2
  exit 1
fi

# ── 1. System packages ────────────────────────────────────────────────────────
if [[ ! "$DOMAIN" =~ ^[a-zA-Z0-9.-]+$ ]]; then
  echo "use a DNS hostname for the API" >&2
  exit 1
fi

if [[ ! "$API_PORT" =~ ^[1-9][0-9]{3,4}$ ]] || (( API_PORT < 1024 || API_PORT > 65535 )); then
  echo "use an API port between 1024 and 65535" >&2
  exit 1
fi
if [[ "$PROXY_MODE" != caddy && "$PROXY_MODE" != tunnel ]]; then
  echo "use caddy or tunnel for the proxy mode" >&2
  exit 1
fi
if command -v ss >/dev/null; then
  PONG_PID="$(systemctl show --property=MainPID --value pong-api.service 2>/dev/null || true)"
  LISTENERS="$(ss -Hltnp "sport = :${API_PORT}")"
  if [[ -n "$LISTENERS" && ( "$PONG_PID" == 0 || "$LISTENERS" != *"pid=${PONG_PID},"* ) ]]; then
    echo "TCP port ${API_PORT} is already in use; choose an unused API port" >&2
    exit 1
  fi
fi

if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq git curl ca-certificates gnupg python3-venv
elif command -v dnf >/dev/null; then
  dnf install -y -q git curl ca-certificates
else
  echo "unsupported distro (need apt or dnf)" >&2
  exit 1
fi

# Python >= 3.10 (Oracle Linux 8 ships 3.6; install a newer interpreter).
PY="$(command -v python3 || true)"
if [[ -z "$PY" ]] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  if command -v dnf >/dev/null; then
    dnf install -y -q python3.11
    PY="$(command -v python3.11)"
  elif command -v apt-get >/dev/null; then
    apt-get install -y -qq python3 python3-venv python3-pip
    PY="$(command -v python3)"
    if ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
      apt-get install -y -qq python3.11-venv 2>/dev/null || true
      PY="$(command -v python3.11 || echo "$PY")"
    fi
  fi
fi
echo "using $($PY --version)"

# ── 2. App user + repository ──────────────────────────────────────────────────
id "$APP_USER" >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin "$APP_USER"

if [[ -d "$APP_DIR/.git" ]]; then
  sudo -u "$APP_USER" git -C "$APP_DIR" pull --ff-only
else
  install -d -o "$APP_USER" -g "$APP_USER" "$APP_DIR"
  sudo -u "$APP_USER" git clone --branch "$REPO_BRANCH" "$REPO_URL" "$APP_DIR"
fi

# ── 3. Virtualenv + dependencies ──────────────────────────────────────────────
if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
  sudo -u "$APP_USER" "$PY" -m venv "$APP_DIR/.venv"
fi
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt" -r "$APP_DIR/server/requirements.txt"

# ── 4. systemd units ──────────────────────────────────────────────────────────
install -m 0644 "$APP_DIR/deploy/pong-api.service" /etc/systemd/system/pong-api.service
install -m 0644 "$APP_DIR/deploy/pong-refresh.service" /etc/systemd/system/pong-refresh.service
install -m 0644 "$APP_DIR/deploy/pong-refresh.timer" /etc/systemd/system/pong-refresh.timer
sed -i "s|^Environment=CORS_ORIGINS=.*|Environment=CORS_ORIGINS=${PAGES_ORIGIN}|" /etc/systemd/system/pong-api.service
sed -i "s|^Environment=PONG_API_PORT=.*|Environment=PONG_API_PORT=${API_PORT}|" /etc/systemd/system/pong-api.service
systemctl daemon-reload

# ── 5. Caddy (reverse proxy + automatic HTTPS) ───────────────────────────────
if [[ "$PROXY_MODE" == caddy ]] && ! command -v caddy >/dev/null; then
  if command -v apt-get >/dev/null; then
    apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https
    curl -1sLf "https://dl.cloudsmith.io/public/caddy/stable/gpg.key" \
      | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf "https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt" \
      > /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -qq
    apt-get install -y -qq caddy
  elif command -v dnf >/dev/null; then
    dnf install -y -q dnf-plugins-core >/dev/null 2>&1 || true
    dnf copr enable -y @caddy/caddy >/dev/null 2>&1 || \
      echo "warning: could not enable the caddy COPR; install caddy manually" >&2
    dnf install -y -q caddy 2>/dev/null || echo "warning: caddy install failed; set up TLS manually" >&2
  fi
fi

if [[ "$PROXY_MODE" == caddy ]] && command -v caddy >/dev/null; then
  install -m 0644 "$APP_DIR/deploy/Caddyfile" /etc/caddy/Caddyfile
  sed -i "1,10s/^api\.example\.com/${DOMAIN}/" /etc/caddy/Caddyfile
  sed -i "s|127.0.0.1:8000|127.0.0.1:${API_PORT}|" /etc/caddy/Caddyfile
  # SELinux (Oracle Linux): allow the proxy to reach the local API port.
  if command -v setsebool >/dev/null && [[ "$(getenforce 2>/dev/null || echo Disabled)" == "Enforcing" ]]; then
    setsebool -P httpd_can_network_connect 1 || true
  fi
  systemctl enable --now caddy
  systemctl reload caddy 2>/dev/null || systemctl restart caddy
fi

# ── 6. Firewall (only when firewalld is actually active) ─────────────────────
if [[ "$PROXY_MODE" == caddy ]] && systemctl is-active --quiet firewalld; then
  firewall-cmd --permanent --add-service=http >/dev/null
  firewall-cmd --permanent --add-service=https >/dev/null
  firewall-cmd --reload >/dev/null
fi

# ── 7. Initial data pull (downloads tt.db, ~1.4 GB, on first run) ────────────
echo "running initial data refresh (this downloads tt.db on first run)…"
systemctl start pong-refresh.service
systemctl enable pong-api.service
systemctl restart pong-api.service
curl --fail --silent --show-error --retry 5 --retry-connrefused "http://127.0.0.1:${API_PORT}/healthz"
systemctl enable --now pong-refresh.timer

echo
echo "done."
echo "  API:      curl http://127.0.0.1:${API_PORT}/healthz"
if [[ "$PROXY_MODE" == tunnel ]]; then
  echo "  tunnel:   map ${DOMAIN} to http://127.0.0.1:${API_PORT}"
elif command -v caddy >/dev/null; then
  echo "  public:   curl https://${DOMAIN}/healthz   (ensure DNS for ${DOMAIN} points here)"
fi
echo "  timer:    systemctl list-timers pong-refresh.timer"
echo "  logs:     journalctl -u pong-api -f"
