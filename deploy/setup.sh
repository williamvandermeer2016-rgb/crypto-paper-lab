#!/usr/bin/env bash
# Crypto Paper Lab - eenmalige installatie op een Ubuntu-server (Oracle Cloud Always Free).
# Draai vanuit de gekloonde repo:  bash ~/crypto-paper-lab/deploy/setup.sh
# Veilig om opnieuw te draaien; bestaande database en instellingen blijven staan.
set -euo pipefail
APP="$HOME/crypto-paper-lab"; DATA="$HOME/cpl-data"; ENVF="$HOME/.cpl.env"; ME="$(whoami)"
say(){ printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }

say "Pakketten installeren (duurt 1-3 minuten)"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv python3-pip git sqlite3 curl debian-keyring debian-archive-keyring apt-transport-https iptables-persistent >/dev/null

say "Python-omgeving"
python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q --upgrade pip
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"

mkdir -p "$DATA" "$HOME/cpl-backups"
if [ ! -f "$ENVF" ]; then
  say "Instellingen (wordt niet getoond tijdens typen)"
  read -rsp "Kies een dashboard-wachtwoord: " PW; echo
  read -rsp "Plak je Telegram bot-token (leeg = geen Telegram): " TT; echo
  read -rp  "Je Telegram chat-ID (cijfers, leeg = geen Telegram): " TC
  umask 077
  cat > "$ENVF" <<EOF
DB_PATH=$DATA/paper.sqlite
HOST=127.0.0.1
PORT=10000
DASHBOARD_PASSWORD=$PW
TELEGRAM_TOKEN=$TT
TELEGRAM_CHAT_ID=$TC
EOF
  chmod 600 "$ENVF"
else
  say "Instellingen bestaan al ($ENVF) - ongewijzigd"
fi

say "Achtergronddienst (start automatisch, ook na herstart server)"
sudo tee /etc/systemd/system/crypto-paper-lab.service >/dev/null <<EOF
[Unit]
Description=Crypto Paper Lab (alleen virtueel geld)
After=network-online.target
Wants=network-online.target
[Service]
User=$ME
WorkingDirectory=$APP
EnvironmentFile=$ENVF
ExecStart=$APP/.venv/bin/python render_app.py
Restart=always
RestartSec=20
[Install]
WantedBy=multi-user.target
EOF

say "Automatische updates vanaf GitHub (elke 5 minuten) en dagelijkse backup"
sudo tee /etc/systemd/system/cpl-update.service >/dev/null <<EOF
[Unit]
Description=Crypto Paper Lab update vanaf GitHub
[Service]
Type=oneshot
User=$ME
ExecStart=/bin/bash $APP/deploy/update.sh
EOF
sudo tee /etc/systemd/system/cpl-update.timer >/dev/null <<EOF
[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
[Install]
WantedBy=timers.target
EOF
sudo tee /etc/systemd/system/cpl-backup.service >/dev/null <<EOF
[Unit]
Description=Crypto Paper Lab backup
[Service]
Type=oneshot
User=$ME
EnvironmentFile=$ENVF
ExecStart=/bin/bash $APP/deploy/backup.sh
EOF
sudo tee /etc/systemd/system/cpl-backup.timer >/dev/null <<EOF
[Timer]
OnCalendar=*-*-* 03:15:00
Persistent=true
[Install]
WantedBy=timers.target
EOF
echo "$ME ALL=(root) NOPASSWD: /usr/bin/systemctl restart crypto-paper-lab" | sudo tee /etc/sudoers.d/cpl >/dev/null
sudo chmod 440 /etc/sudoers.d/cpl

say "Dashboard via HTTPS (Caddy + sslip.io)"
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -qq && sudo apt-get install -y -qq caddy >/dev/null
fi
IP="$(curl -s https://api.ipify.org)"; HOSTN="${IP//./-}.sslip.io"
echo "$HOSTN {
    reverse_proxy 127.0.0.1:10000
}" | sudo tee /etc/caddy/Caddyfile >/dev/null
# Oracle-images blokkeren standaard alles behalve SSH in de server-firewall
for P in 80 443; do sudo iptables -C INPUT -p tcp --dport $P -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 1 -p tcp --dport $P -j ACCEPT; done
sudo netfilter-persistent save >/dev/null 2>&1 || true

sudo systemctl daemon-reload
sudo systemctl enable --now crypto-paper-lab cpl-update.timer cpl-backup.timer >/dev/null
sudo systemctl restart crypto-paper-lab caddy
sleep 8
say "Klaar!"
systemctl --no-pager -n 0 status crypto-paper-lab | head -3
echo
echo "Dashboard:  https://$HOSTN   (gebruiker: william)"
echo "Logs:       journalctl -u crypto-paper-lab -f"
echo "LET OP: open in Oracle ook poort 80 en 443 (zie handleiding), anders werkt het dashboard niet."
