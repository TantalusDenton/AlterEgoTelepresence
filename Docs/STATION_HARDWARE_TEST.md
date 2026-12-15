# AlterEgo Station hardware acceptance tests

Every item below is **UNVERIFIED**. The software was built and tested on a PC with no SKR, Arduino,
HX711, servo or Ring device attached (see the "Verified without hardware" list at the end). Mark an item
PASS only after it has run on the real equipment. Record the date, tester, versions and evidence
(log excerpt, photo or video) for each one. Do `STATION_COMMISSIONING.md` first.

| # | Test | Pass criteria | Status |
|---|---|---|---|
| H1 | Rift CV1 home screen | Both cards are visible. Laser + trigger and the mouse both select. The drone card status follows the phone feed. | UNVERIFIED |
| H2 | Drone unchanged | Enter Drone gives the same DJI view, controls and HUD as before. Hold B / Left Menu / Backspace returns home. | UNVERIFIED |
| H3 | Station from offline | With the Pi's service off, the Station card says Offline. Entering shows BACKEND OFFLINE and nothing arms. | UNVERIFIED |
| H4 | SKR enumerates through the PortaPow | `/dev/serial/by-id/usb-Klipper_stm32g0b1…` is present and Klipper is `ready`. The board is not back-powered from USB. | UNVERIFIED |
| H5 | Heaters dead | No heater/thermistor connected. PC8/PC9 are measured at 0 V. Klipper starts without heater sections. | UNVERIFIED |
| H6 | No motion on start/restart | Power-cycle the Pi 2, restart the service and restart Klipper: no motor moves, and the state is not homed. | UNVERIFIED |
| H7 | Operator homing | A 2 s hold homes with the Z hop and parking square, and the gripper clears the bed. | UNVERIFIED |
| H8 | Touch mapping | Left X moves the carriage left/right. Left Y moves the bed toward/away with the correct relative direction. Right Y moves Z. Right X does nothing. | UNVERIFIED |
| H9 | Dead-man | Releasing the grip stops motion within 0.4 s. The sticks do nothing without the grip. | UNVERIFIED |
| H10 | Network loss | Pulling the Ethernet/Wi-Fi of the VR PC while moving: the Pi stops by itself within 0.5 s. | UNVERIFIED |
| H11 | Focus/tracking loss | Removing the headset (or covering the sensors) and alt-tabbing both stop motion. | UNVERIFIED |
| H12 | E-stop | Touch A / Esc halts everything and Klipper reports shutdown. Reset needs hold X, then homing again. | UNVERIFIED |
| H13 | Soft limits | Driving into each limit stops at the calibrated tip limit. The tip never goes below `min_tip_z`. | UNVERIFIED |
| H14 | Arduino handshake | HELLO proto=1. The servo is limp at boot until the first grip command. | UNVERIFIED |
| H15 | Proportional grip | The right trigger maps to jaw closing. Jaws freeze on dead-man release and 1 s after host loss. | UNVERIFIED |
| H16 | Current test | Stall/overcurrent thresholds measured and set. A blocked jaw latches STALL and backs off. | UNVERIFIED |
| H17 | HX711 | Tare and scale with a known weight within 5 %. Saturation is flagged. Unplugging DOUT shows force unavailable. | UNVERIFIED |
| H18 | Force limit | A soft object is held at the configured limit (load-cell axis only). | UNVERIFIED |
| H19 | Ring live view | go2rtc `ring:` source streams to Unreal. Record the latency. | UNVERIFIED |
| H20 | Ring expiry | When the session ends or the token expires, CAMERA UNAVAILABLE shows and motion is blocked. It recovers without restarting Unreal. | UNVERIFIED |
| H21 | USB webcam | V4L2 through go2rtc on the camera PC; latency recorded for software and, if available, VAAPI/NVENC encode. | UNVERIFIED |
| H22 | Body switching | Station → Home → Drone: the lease is released (server log `lease released`) and no motion continues. | UNVERIFIED |
| H23 | Tailscale only | The Pi's API, the camera PC's RTSP and Moonraker are unreachable from a non-tailnet device and from the public IP. `/api/v1/status` without a token returns 401. The camera health API is reachable only on the wired link and returns 401 without its token. | UNVERIFIED |
| H24 | Logs | `journalctl -u alterego-station` (Pi) and `journalctl -u alterego-camera` (camera PC) have no token or Ring refresh token after a full session. | UNVERIFIED |
| H25 | Pi 2 install | `install-pi2.sh` on Raspberry Pi OS Bookworm 32-bit installs every Python package from wheels (no compiler runs). Klipper host + Moonraker + the service run together with `vcgencmd get_throttled` = 0x0 and free RAM above 300 MB. | UNVERIFIED |
| H26 | Pi 2 load | While jogging at full speed for 5 min, Klipper logs no `Timer too close` or `MCU 'mcu' shutdown`, and `alterego-station` CPU stays under 30 %. | UNVERIFIED |
| H27 | Camera host loss | Stopping `alterego-camera` or unplugging the Pi–camera Ethernet link while jogging blocks motion within about 3 s (`CAMERA_HOST_UNREACHABLE`); E-stop still works; motion recovers when it returns. | UNVERIFIED |
| H28 | Camera PC reboot | Rebooting the camera PC never moves the robot. The VR app shows CAMERA HOST UNREACHABLE / CAMERA UNAVAILABLE until video returns. | UNVERIFIED |

## Verified without hardware (split branch `claude/split-camera-pc-control-pi2`)

- StationService (Pi 2 control host): 60 pytest tests with mocked Moonraker, serial and camera host, on Windows
  (Python 3.11). They include a camera host that never answers: the control tick and E-stop are not delayed.
- StationCamera (camera host): 17 pytest tests (auth, stereo pair, go2rtc config for software/VAAPI/NVENC/V4L2 M2M).
- Pi 2 dependencies: `pip download --only-binary=:all: --platform linux_armv7l --python-version 3.11` with piwheels
  resolved every package as a wheel. Not installed on a real Pi.
- Split smoke test (`Tests/station_split_smoke.py`): camera host and control host as two processes. Lease, homing and
  jog work; killing the camera host blocks motion with CAMERA_HOST_UNREACHABLE; E-stop still latches.
- Arduino core: 9 host tests (g++ with ASan/UBSan in WSL). This is not an AVR build.
- Unreal: the editor target builds on UE 5.8. 11 automation tests pass, including endpoint resolution and the split camera gate.
- Windows capture: 22 tests.
- The installers were syntax-checked only (`bash -n`); neither was run under systemd for this branch.
