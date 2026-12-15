#!/usr/bin/env bash
# Install / upgrade the AlterEgo Station CAMERA HOST on a regular Linux PC (Debian/Ubuntu, x86_64).
# No Moonraker, Klipper or serial devices here: those live on the Pi 2 control host.
#   sudo ./deploy/install.sh                                   # hardware config (edit /etc/alterego-camera/*)
#   sudo ./deploy/install.sh --sim                             # simulated camera, no hardware
#   sudo ./deploy/install.sh --go2rtc /path/to/go2rtc_linux_amd64   # install a downloaded go2rtc binary
# Idempotent. Existing /etc configs are kept.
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
PREFIX=/opt/alterego-camera
ETC=/etc/alterego-camera

python3 - <<'PY' || { echo "Python 3.11+ required" >&2; exit 1; }
import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)
PY

id alterego >/dev/null 2>&1 || useradd --system --home /var/lib/alterego-camera --shell /usr/sbin/nologin alterego
usermod -aG video alterego
getent group render >/dev/null && usermod -aG render alterego

install -d -o root -g root -m 755 "$PREFIX" "$PREFIX/bin"
install -d -o alterego -g alterego -m 750 /var/lib/alterego-camera
install -d -o root -g alterego -m 750 "$ETC"

rm -rf "$PREFIX/alterego_camera"
cp -r "$SRC/alterego_camera" "$PREFIX/"
cp "$SRC/requirements.txt" "$SRC/README.md" "$PREFIX/"
find "$PREFIX/alterego_camera" -name '__pycache__' -prune -exec rm -rf {} +

[[ -x "$PREFIX/venv/bin/python" ]] || python3 -m venv "$PREFIX/venv"
"$PREFIX/venv/bin/pip" install --quiet --upgrade pip
"$PREFIX/venv/bin/pip" install --quiet -r "$PREFIX/requirements.txt"

if [[ ! -f "$ETC/camera.toml" ]]; then
  if [[ $SIM -eq 1 ]]; then
    cat > "$ETC/camera.toml" <<'TOML'
# Simulation profile installed by install.sh --sim. No camera is used.
simulation = true
[server]
host = "127.0.0.1"
port = 8780
[camera]
kind = "sim"
TOML
  else
    cp "$SRC/deploy/camera.toml.example" "$ETC/camera.toml"
  fi
  chmod 640 "$ETC/camera.toml"; chown root:alterego "$ETC/camera.toml"
fi
if [[ ! -f "$ETC/camera.env" ]]; then
  cp "$SRC/deploy/camera.env.example" "$ETC/camera.env"
  token="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  sed -i "s|^ALTEREGO_CAMERA_TOKEN=.*|ALTEREGO_CAMERA_TOKEN=${token}|" "$ETC/camera.env"
  chmod 640 "$ETC/camera.env"; chown root:alterego "$ETC/camera.env"
  echo "Generated a camera token in $ETC/camera.env (put the same value in the Pi 2's /etc/alterego-station/station.env)."
fi
[[ -f "$ETC/go2rtc.yaml" ]] || { cp "$SRC/deploy/go2rtc.yaml.example" "$ETC/go2rtc.yaml"; chown root:alterego "$ETC/go2rtc.yaml"; chmod 640 "$ETC/go2rtc.yaml"; }

if [[ -n "$GO2RTC_BIN" ]]; then
  install -m 755 "$GO2RTC_BIN" "$PREFIX/bin/go2rtc"
fi

install -m 644 "$SRC/deploy/systemd/alterego-camera.service" /etc/systemd/system/
install -m 644 "$SRC/deploy/systemd/alterego-go2rtc.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable alterego-camera.service >/dev/null
if [[ -x "$PREFIX/bin/go2rtc" ]]; then systemctl enable --now alterego-go2rtc.service >/dev/null; fi
systemctl restart alterego-camera.service
echo "alterego-camera installed. Status: systemctl status alterego-camera alterego-go2rtc ; logs: journalctl -u alterego-camera -f"
