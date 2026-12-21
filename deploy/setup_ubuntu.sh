#!/usr/bin/env bash
# Sets up the agent on a fresh Ubuntu server (22.04 or newer) in paper mode.
# Run as a normal user with sudo:  bash deploy/setup_ubuntu.sh
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install pandas numpy ccxt anthropic
[ -f "$APP_DIR/.env" ] || cp "$APP_DIR/deploy/env.example" "$APP_DIR/.env"
chmod 600 "$APP_DIR/.env"
[ -f "$APP_DIR/config.json" ] || cp "$APP_DIR/config.example.json" "$APP_DIR/config.json"
for unit in crypto-agent crypto-dashboard; do
  sed -e "s|__APP_DIR__|$APP_DIR|g" -e "s|__USER__|$USER|g" "$APP_DIR/deploy/$unit.service" \
    | sudo tee "/etc/systemd/system/$unit.service" > /dev/null
done
sudo systemctl daemon-reload
echo
echo "Installed. Next:"
echo "  1. Edit $APP_DIR/.env (set DASHBOARD_PASSWORD; Telegram is optional)"
echo "  2. $APP_DIR/.venv/bin/python $APP_DIR/run.py check"
echo "  3. sudo systemctl enable --now crypto-agent crypto-dashboard"
echo "  4. Logs: journalctl -u crypto-agent -f"
