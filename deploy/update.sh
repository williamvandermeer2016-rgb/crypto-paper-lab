#!/usr/bin/env bash
# Haalt nieuwe code op van GitHub (main) en herstart de bot alleen als er iets veranderd is.
set -euo pipefail
cd "$HOME/crypto-paper-lab"
git fetch -q origin main
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] && exit 0
OLD_REQ="$(sha1sum requirements.txt)"
git reset -q --hard origin/main
[ "$OLD_REQ" = "$(sha1sum requirements.txt)" ] || .venv/bin/pip install -q -r requirements.txt
sudo /usr/bin/systemctl restart crypto-paper-lab
echo "Bijgewerkt naar $(git rev-parse --short HEAD)"
