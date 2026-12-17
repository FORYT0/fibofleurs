#!/usr/bin/env bash
# FiboFLEURS - one-command server setup for a fresh Ubuntu 22.04/24.04 VM (Oracle Cloud Always Free works).
# Run as the default user (ubuntu) from inside the downloaded repo:   sudo bash deploy/oracle-setup.sh
# It asks for: your domain name, an admin password. Nothing secret is ever written into the repo.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo:  sudo bash deploy/oracle-setup.sh"; exit 1; }
export DEBIAN_FRONTEND=noninteractive
DRY="${DRY_RUN:-0}"
run(){ if [ "$DRY" = 1 ]; then echo "[dry-run] $*"; else "$@"; fi; }
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP=/opt/fibofleurs; ENVF=/etc/fibofleurs.env

read -rp "Your domain (e.g. api.fibofleurs.co.ke, or 129-151-1-1.sslip.io for a free test name): " DOMAIN
[ -n "$DOMAIN" ] || { echo "A domain is required for HTTPS"; exit 1; }
read -rp "Website that will call this server (default https://fibofleur.vercel.app, press Enter to keep): " SITE
SITE="${SITE:-https://fibofleur.vercel.app}"
read -rsp "Choose an ADMIN password (12+ characters, or press Enter to generate one): " ADMINPW; echo
if [ -z "$ADMINPW" ]; then ADMINPW="$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 22)"; GENERATED=1; else GENERATED=0; fi
[ ${#ADMINPW} -ge 12 ] || { echo "Admin password must be 12+ characters"; exit 1; }

echo "== Installing packages"
run apt-get update -y
run apt-get install -y python3 sqlite3 rsync curl debian-keyring debian-archive-keyring apt-transport-https gpg iptables-persistent
if ! command -v caddy >/dev/null 2>&1; then
  run bash -c "curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg"
  run bash -c "curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list"
  run apt-get update -y; run apt-get install -y caddy
fi

echo "== Copying the app to $APP"
id fibo >/dev/null 2>&1 || run useradd --system --home "$APP" --shell /usr/sbin/nologin fibo
run mkdir -p "$APP/data" /var/backups/fibofleurs
run rsync -a --delete --exclude data --exclude .git --exclude botanical-assets/4k "$REPO_DIR"/ "$APP"/ || run cp -a "$REPO_DIR"/. "$APP"/
run chown -R fibo:fibo "$APP" /var/backups/fibofleurs

echo "== Writing $ENVF (readable by root only)"
if [ "$DRY" = 1 ]; then echo "[dry-run] would write $ENVF"; else
  umask 077
  cat > "$ENVF" <<ENV
PORT=8000
BIND=127.0.0.1
TRUST_PROXY=1
PUBLIC_URL=https://$DOMAIN
ALLOWED_ORIGINS=$SITE
ADMIN_PASSWORD=$ADMINPW
# --- M-Pesa (fill in when you have Daraja keys, then: sudo systemctl restart fibofleurs) ---
#MPESA_ENV=sandbox
#MPESA_KEY=
#MPESA_SECRET=
#MPESA_SHORTCODE=
#MPESA_PASSKEY=
ENV
  chmod 600 "$ENVF"
fi

echo "== systemd service"
if [ "$DRY" = 1 ]; then echo "[dry-run] would write fibofleurs.service"; else
cat > /etc/systemd/system/fibofleurs.service <<UNIT
[Unit]
Description=FiboFLEURS server
After=network-online.target
Wants=network-online.target
[Service]
User=fibo
WorkingDirectory=$APP
EnvironmentFile=$ENVF
ExecStart=/usr/bin/python3 $APP/server.py
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=full
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$APP/data
[Install]
WantedBy=multi-user.target
UNIT
fi
run systemctl daemon-reload; run systemctl enable --now fibofleurs

echo "== Caddy (automatic HTTPS) for $DOMAIN"
if [ "$DRY" = 1 ]; then echo "[dry-run] would write Caddyfile"; else
cat > /etc/caddy/Caddyfile <<CADDY
$DOMAIN {
	encode gzip
	request_body {
		max_size 15MB
	}
	reverse_proxy 127.0.0.1:8000
}
CADDY
fi
run systemctl enable caddy; run systemctl restart caddy

echo "== Opening ports 80/443 in the VM firewall (Oracle images block them by default)"
run iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
run iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
run netfilter-persistent save

echo "== Nightly backup (3am, keeps 14 days)"
if [ "$DRY" = 1 ]; then echo "[dry-run] would write backup cron"; else
cat > /etc/cron.d/fibofleurs-backup <<CRON
0 3 * * * fibo sqlite3 $APP/data/fibofleurs.db ".backup '/var/backups/fibofleurs/fibofleurs-\$(date +\%F).db'" && find /var/backups/fibofleurs -name '*.db' -mtime +14 -delete
CRON
fi

echo
echo "=============================================================="
echo " Done. Open  https://$DOMAIN/api/health   -> should say {\"ok\": true ...}"
echo " Admin page:  https://$DOMAIN/admin.html"
[ "$GENERATED" = 1 ] && echo " Your generated admin password (save it now, it is not shown again): $ADMINPW"
echo " Demo shop portal keys (copy one to test the shop page):"
[ "$DRY" = 1 ] || journalctl -u fibofleurs --no-pager -n 40 | grep "portal key" || true
echo "=============================================================="
