#!/usr/bin/env bash
#
# One-shot installer: sets up receiver.py as a systemd service on a Raspberry Pi.
# Run it FROM the project directory (the folder containing receiver.py):
#
#     chmod +x install.sh
#     ./install.sh                 # auto-detect serial port
#     ./install.sh /dev/ttyUSB0    # or force a specific port
#
# Safe to re-run: it just refreshes the venv and reinstalls the unit.

set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
# The user the service should run as. When invoked with sudo, SUDO_USER is the
# real login user; otherwise fall back to whoever ran it.
SERVICE_USER="${SUDO_USER:-$USER}"

# --- Pick the serial port ---------------------------------------------------
if [ "${1:-}" != "" ]; then
  PORT="$1"
else
  PORT="$(ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null | head -n1 || true)"
fi
if [ -z "${PORT:-}" ]; then
  echo "!! No /dev/ttyACM* or /dev/ttyUSB* found."
  echo "   Plug in the Arduino, or pass the port explicitly: ./install.sh /dev/ttyACM0"
  exit 1
fi

echo "==> Project dir : $APP_DIR"
echo "==> Service user: $SERVICE_USER"
echo "==> Serial port : $PORT"

# --- Python venv + dependencies ---------------------------------------------
if [ ! -d "$APP_DIR/venv" ]; then
  echo "==> Creating virtualenv"
  python3 -m venv "$APP_DIR/venv"
fi
echo "==> Installing Python dependencies"
"$APP_DIR/venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/venv/bin/pip" install --quiet -r "$APP_DIR/requirements.txt"

# --- Serial access + log directory ------------------------------------------
echo "==> Adding '$SERVICE_USER' to the 'dialout' group (serial access)"
sudo usermod -aG dialout "$SERVICE_USER"
mkdir -p "$APP_DIR/logs"

# --- Render + install the systemd unit --------------------------------------
echo "==> Writing /etc/systemd/system/gps-imu.service"
sudo tee /etc/systemd/system/gps-imu.service >/dev/null <<EOF
[Unit]
Description=GPS + BNO055 serial receiver
After=multi-user.target

[Service]
Type=simple
WorkingDirectory=$APP_DIR
# CSV logging is disabled. To re-enable, append:  --csv $APP_DIR/logs/flight.csv
ExecStart=$APP_DIR/venv/bin/python3 $APP_DIR/server.py --port $PORT
User=$SERVICE_USER
Group=dialout
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

# --- Enable + start ---------------------------------------------------------
echo "==> Enabling and starting the service"
sudo systemctl daemon-reload
sudo systemctl enable --now gps-imu.service

echo
echo "Done. Useful commands:"
echo "  systemctl status gps-imu.service      # is it running?"
echo "  journalctl -u gps-imu.service -f       # live output"
echo "  sudo systemctl restart gps-imu.service # after editing code"
echo
echo "NOTE: if this was the first time '$SERVICE_USER' was added to 'dialout',"
echo "      reboot once (sudo reboot) so the group membership takes effect."
