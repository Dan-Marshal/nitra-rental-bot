#!/bin/bash
# setup_systemd.sh — Script to set up the bot as a systemd service on Ubuntu Hetzner server.
# Run this script with sudo: sudo ./setup_systemd.sh

if [ "$EUID" -ne 0 ]; then
  echo "Please run as root (sudo ./setup_systemd.sh)"
  exit 1
fi

PROJECT_DIR=$(pwd)
SERVICE_NAME="nitra-bot"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

echo "Creating systemd service at ${SERVICE_FILE}..."
echo "Project directory detected as: ${PROJECT_DIR}"

# Write systemd service file
cat <<EOT > ${SERVICE_FILE}
[Unit]
Description=Nitra Rental Telegram Bot Aggregator
After=network.target

[Service]
Type=simple
User=$(logname || echo "root")
WorkingDirectory=${PROJECT_DIR}
ExecStart=${PROJECT_DIR}/.venv/bin/python -m bot.main
Restart=always
RestartSec=10
StandardOutput=syslog
StandardError=syslog
SyslogIdentifier=nitra-bot

[Install]
WantedBy=multi-user.target
EOT

echo "Reloading systemd daemon..."
systemctl daemon-reload

echo "Enabling service to start on boot..."
systemctl enable ${SERVICE_NAME}

echo "--------------------------------------------------------"
echo "✅ Systemd service created successfully!"
echo "To start the bot, run:     sudo systemctl start ${SERVICE_NAME}"
echo "To stop the bot, run:      sudo systemctl stop ${SERVICE_NAME}"
echo "To restart the bot, run:   sudo systemctl restart ${SERVICE_NAME}"
echo "To view live logs, run:    journalctl -u ${SERVICE_NAME} -f"
echo "--------------------------------------------------------"
