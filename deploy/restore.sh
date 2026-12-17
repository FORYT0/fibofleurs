#!/usr/bin/env bash
# Restore a backup:  sudo bash deploy/restore.sh /var/backups/fibofleurs/fibofleurs-2026-12-17.db
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run with sudo"; exit 1; }
[ -f "${1:-}" ] || { echo "Usage: sudo bash deploy/restore.sh <backup.db>"; ls /var/backups/fibofleurs; exit 1; }
systemctl stop fibofleurs
cp "$1" /opt/fibofleurs/data/fibofleurs.db && chown fibo:fibo /opt/fibofleurs/data/fibofleurs.db
systemctl start fibofleurs && echo "Restored from $1"
