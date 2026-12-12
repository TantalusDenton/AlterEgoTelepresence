#!/usr/bin/env bash
# Install / upgrade the AlterEgo Station backend on a Linux server (Debian/Ubuntu).
#   sudo ./deploy/install.sh            # hardware configuration (edit /etc/alterego-station/*)
#   sudo ./deploy/install.sh --sim      # fully simulated motion/gripper/camera, no hardware
#   sudo ./deploy/install.sh --go2rtc /path/to/go2rtc_linux_amd64   # install a downloaded go2rtc binary
# Idempotent. Never homes or moves the robot. Existing /etc configs are kept.
set -euo pipefail

SIM=0
GO2RTC_BIN=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sim) SIM=1 ;;
    --go2rtc) GO2RTC_BIN="$2"; shift ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
  shift
done

[[ $EUID -eq 0 ]] || { echo "run with sudo" >&2; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
PREFIX=/opt/alterego-station
ETC=/etc/alterego-station

python3 - <<'PY' || { echo "Python 3.11+ required" >&2; exit 1; }
import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)
PY

id alterego >/dev/null 2>&1 || useradd --system --home /var/lib/alterego-station --shell /usr/sbin/nologin alterego
usermod -aG dialout,video alterego

install -d -o root -g root -m 755 "$PREFIX" "$PREFIX/bin"
install -d -o alterego -g alterego -m 750 /var/lib/alterego-station
install -d -o root -g alterego -m 750 "$ETC"

rm -rf "$PREFIX/alterego_station"
cp -r "$SRC/alterego_station" "$PREFIX/"
cp "$SRC/requirements.txt" "$SRC/README.md" "$PREFIX/"
find "$PREFIX/alterego_station" -name '__pycache__' -prune -exec rm -rf {} +

if [[ ! -x "$PREFIX/venv/bin/python" ]]; then
  python3 -m venv "$PREFIX/venv"
fi
"$PREFIX/venv/bin/pip" install --quiet --upgrade pip
"$PREFIX/venv/bin/pip" install --quiet -r "$PREFIX/requirements.txt"

if [[ ! -f "$ETC/station.toml" ]]; then
  if [[ $SIM -eq 1 ]]; then
    cat > "$ETC/station.toml" <<'TOML'
# Simulation profile installed by install.sh --sim. No hardware is driven.
simulation = true
calibration_path = "/var/lib/alterego-station/calibration.json"
[server]
host = "127.0.0.1"
port = 8765
[motion]
kind = "sim"
[gripper]
kind = "sim"
[camera]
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
fi
[[ -f "$ETC/go2rtc.yaml" ]] || { cp "$SRC/deploy/go2rtc.yaml.example" "$ETC/go2rtc.yaml"; chown root:alterego "$ETC/go2rtc.yaml"; chmod 640 "$ETC/go2rtc.yaml"; }

if [[ -n "$GO2RTC_BIN" ]]; then
  install -m 755 "$GO2RTC_BIN" "$PREFIX/bin/go2rtc"
fi

install -m 644 "$SRC/deploy/systemd/alterego-station.service" /etc/systemd/system/
install -m 644 "$SRC/deploy/systemd/alterego-go2rtc.service" /etc/systemd/system/
install -m 644 "$SRC/deploy/udev/99-alterego-station.rules" /etc/udev/rules.d/
udevadm control --reload-rules 2>/dev/null || true
systemctl daemon-reload
systemctl enable alterego-station.service >/dev/null
if [[ -x "$PREFIX/bin/go2rtc" ]]; then systemctl enable alterego-go2rtc.service >/dev/null; fi
systemctl restart alterego-station.service
echo "alterego-station installed. Status: systemctl status alterego-station ; logs: journalctl -u alterego-station -f"
