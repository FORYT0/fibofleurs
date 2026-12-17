#!/usr/bin/env bash
# Update the server after you push new code:  cd ~/fibofleurs && git pull && sudo bash deploy/update.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo"; exit 1; }
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; APP=/opt/fibofleurs
rsync -a --delete --exclude data --exclude .git --exclude botanical-assets/4k "$REPO_DIR"/ "$APP"/
chown -R fibo:fibo "$APP"
systemctl restart fibofleurs && sleep 1 && curl -fsS http://127.0.0.1:8000/api/health && echo && echo "Updated."
