#!/usr/bin/env bash
# Install / upgrade the AlterEgo Station CONTROL HOST on a Raspberry Pi 2
# (ARMv7 32-bit, Raspberry Pi OS Bookworm Lite, Python 3.11).
# Runs the control API only: lease/auth/heartbeats, motion via Moonraker -> Klipper -> SKR (USB),
# and the gripper Arduino (USB serial). No video: the camera runs on a separate Linux PC.
# Klipper (klippy host) and Moonraker must also run on this Pi; install them first (KIAUH or
# the Klipper docs), then copy klipper/printer.cfg and klipper/moonraker.conf.
#   sudo ./deploy/install-pi2.sh            # hardware configuration (edit /etc/alterego-station/*)
#   sudo ./deploy/install-pi2.sh --sim      # simulated motion/gripper, no hardware
# Idempotent. Never homes or moves the robot. Existing /etc configs are kept.
set -euo pipefail

SIM=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sim) SIM=1 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
  shift
done

[[ $EUID -eq 0 ]] || { echo "run with sudo" >&2; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX=/opt/alterego-station
ETC=/etc/alterego-station

python3 - <<'PY' || { echo "Python 3.11+ required (Raspberry Pi OS Bookworm ships 3.11)" >&2; exit 1; }
import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)
PY
arch="$(uname -m)"
case "$arch" in
  armv7l|armv6l|aarch64) ;;
  *) echo "note: $arch is not a Raspberry Pi; continuing (useful for a single-host or test install)" ;;
esac
dpkg -s python3-venv >/dev/null 2>&1 || apt-get install -y --no-install-recommends python3-venv

id alterego >/dev/null 2>&1 || useradd --system --home /var/lib/alterego-station --shell /usr/sbin/nologin alterego
usermod -aG dialout alterego

install -d -o root -g root -m 755 "$PREFIX"
install -d -o alterego -g alterego -m 750 /var/lib/alterego-station
install -d -o root -g alterego -m 750 "$ETC"

rm -rf "$PREFIX/alterego_station"
cp -r "$SRC/alterego_station" "$PREFIX/"
cp "$SRC/requirements.txt" "$SRC/README.md" "$PREFIX/"
find "$PREFIX/alterego_station" -name '__pycache__' -prune -exec rm -rf {} +

[[ -x "$PREFIX/venv/bin/python" ]] || python3 -m venv "$PREFIX/venv"
# piwheels serves prebuilt armv7 wheels (Raspberry Pi OS enables it in /etc/pip.conf already);
# --only-binary keeps a missing wheel from turning into a slow source build on the Pi 2.
"$PREFIX/venv/bin/pip" install --quiet --upgrade pip
"$PREFIX/venv/bin/pip" install --quiet --extra-index-url https://www.piwheels.org/simple \
  --only-binary=:all: -r "$PREFIX/requirements.txt"

if [[ ! -f "$ETC/station.toml" ]]; then
  if [[ $SIM -eq 1 ]]; then
    cat > "$ETC/station.toml" <<'TOML'
# Simulation profile installed by install-pi2.sh --sim. No hardware is driven.
simulation = true
calibration_path = "/var/lib/alterego-station/calibration.json"
[server]
host = "127.0.0.1"
port = 8765
[motion]
kind = "sim"
[gripper]
kind = "sim"
TOML
  else
    cp "$SRC/deploy/station.toml.example" "$ETC/station.toml"
  fi
  chmod 640 "$ETC/station.toml"; chown root:alterego "$ETC/station.toml"
fi
if [[ ! -f "$ETC/station.env" ]]; then
  cp "$SRC/deploy/station.env.example" "$ETC/station.env"
  token="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  sed -i "s|^ALTEREGO_STATION_TOKEN=.*|ALTEREGO_STATION_TOKEN=${token}|" "$ETC/station.env"
  chmod 640 "$ETC/station.env"; chown root:alterego "$ETC/station.env"
  echo "Generated a client token in $ETC/station.env (copy it to the Windows PC's Saved/station.json)."
  echo "Paste the camera PC's ALTEREGO_CAMERA_TOKEN into $ETC/station.env if you set [camera_host] url."
fi

install -m 644 "$SRC/deploy/systemd/alterego-station.service" /etc/systemd/system/
install -m 644 "$SRC/deploy/udev/99-alterego-station.rules" /etc/udev/rules.d/
udevadm control --reload-rules 2>/dev/null || true
systemctl daemon-reload
systemctl enable alterego-station.service >/dev/null
systemctl restart alterego-station.service
echo "alterego-station installed. Status: systemctl status alterego-station ; logs: journalctl -u alterego-station -f"
