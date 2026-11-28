#!/usr/bin/env bash
# Dodaje wpis do crona. Domyślnie codziennie o 8:15.
# Inna pora:   bash scripts/harmonogram_linux.sh "15 */3 * * *"   (co 3 godziny)
set -euo pipefail
cd "$(dirname "$0")/.."
DIR="$(pwd)"
WHEN="${1:-15 8 * * *}"
LINE="$WHEN cd \"$DIR\" && .venv/bin/python monitor.py run >> dane/cron.log 2>&1 # szczawno-monitor"
mkdir -p dane
( crontab -l 2>/dev/null | grep -v '# szczawno-monitor' ; echo "$LINE" ) | crontab -
echo "Dodano do crona:"
echo "  $LINE"
echo "Usunięcie:  crontab -l | grep -v '# szczawno-monitor' | crontab -"
