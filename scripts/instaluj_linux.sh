#!/usr/bin/env bash
# Instalacja na Linuksie / Raspberry Pi / macOS:  bash scripts/instaluj_linux.sh
set -euo pipefail
cd "$(dirname "$0")/.."
DIR="$(pwd)"

python3 -c 'import sys; assert sys.version_info >= (3, 9), "Potrzebny Python 3.9+"'
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
.venv/bin/pip install -q curl_cffi || echo "Uwaga: curl_cffi się nie zainstalował – program działa bez niego (większe ryzyko blokad Otodom)."
[ -f config.toml ] || cp config.example.toml config.toml

echo
echo "Gotowe. Następne kroki:"
echo "  1) Uzupełnij ntfy_temat w $DIR/config.toml"
echo "  2) .venv/bin/python monitor.py test-zrodel"
echo "  3) .venv/bin/python monitor.py test-powiadomien"
echo "  4) .venv/bin/python monitor.py run"
echo "  5) bash scripts/harmonogram_linux.sh      # codzienne uruchamianie (cron)"
