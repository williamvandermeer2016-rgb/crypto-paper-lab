#!/usr/bin/env bash
# Dagelijkse backup: consistente kopie op de server (14 dagen) + kopie naar Telegram (buiten de server).
set -euo pipefail
B="$HOME/cpl-backups"; F="$B/paper_$(date -u +%Y%m%d).sqlite"
mkdir -p "$B"
sqlite3 "$DB_PATH" ".backup '$F'"
[ "$(sqlite3 "$F" 'PRAGMA integrity_check')" = "ok" ] || { echo "Backup corrupt"; exit 1; }
gzip -f "$F"
find "$B" -name 'paper_*.sqlite.gz' -mtime +14 -delete
if [ -n "${TELEGRAM_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
  curl -s -o /dev/null --form-string chat_id="$TELEGRAM_CHAT_ID" --form-string caption="Crypto Paper Lab backup $(date -u +%d-%m-%Y)" \
       -F document=@"$F.gz" "https://api.telegram.org/bot${TELEGRAM_TOKEN}/sendDocument"
fi
