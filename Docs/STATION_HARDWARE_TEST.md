# AlterEgo Station hardware acceptance tests

Every item below is **UNVERIFIED**. The software was built and tested on a PC with no SKR, Arduino,
HX711, servo or Ring device attached (see the "Verified without hardware" list at the end). Mark an item
PASS only after it has run on the real equipment. Record the date, tester, versions and evidence
(log excerpt, photo or video) for each one. Do `STATION_COMMISSIONING.md` first.

| # | Test | Pass criteria | Status |
|---|---|---|---|
| H1 | Rift CV1 home screen | Both cards are visible. Laser + trigger and the mouse both select. The drone card status follows the phone feed. | UNVERIFIED |
| H2 | Drone unchanged | Enter Drone gives the same DJI view, controls and HUD as before. Hold B / Left Menu / Backspace returns home. | UNVERIFIED |
| H3 | Station from offline | With the server off, the Station card says Offline. Entering shows BACKEND OFFLINE and nothing arms. | UNVERIFIED |
| H4 | SKR enumerates through the PortaPow | `/dev/serial/by-id/usb-Klipper_stm32g0b1…` is present and Klipper is `ready`. The board is not back-powered from USB. | UNVERIFIED |
| H5 | Heaters dead | No heater/thermistor connected. PC8/PC9 are measured at 0 V. Klipper starts without heater sections. | UNVERIFIED |
| H6 | No motion on start/restart | Power-cycle the server, restart the service and restart Klipper: no motor moves, and the state is not homed. | UNVERIFIED |
| H7 | Operator homing | A 2 s hold homes with the Z hop and parking square, and the gripper clears the bed. | UNVERIFIED |
| H8 | Touch mapping | Left X moves the carriage left/right. Left Y moves the bed toward/away with the correct relative direction. Right Y moves Z. Right X does nothing. | UNVERIFIED |
| H9 | Dead-man | Releasing the grip stops motion within 0.4 s. The sticks do nothing without the grip. | UNVERIFIED |
| H10 | Network loss | Pulling the Ethernet/Wi-Fi of the VR PC while moving: the server stops by itself within 0.5 s. | UNVERIFIED |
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
| H21 | USB webcam fallback | V4L2 through go2rtc; latency recorded; `alternate_validated` set only after this passes. | UNVERIFIED |
| H22 | Body switching | Station → Home → Drone: the lease is released (server log `lease released`) and no motion continues. | UNVERIFIED |
| H23 | Tailscale only | The API, RTSP and Moonraker are unreachable from a non-tailnet device and from the public IP. `/api/v1/status` without a token returns 401. | UNVERIFIED |
| H24 | Logs | `journalctl -u alterego-station` has no token or Ring refresh token after a full session. | UNVERIFIED |

## Verified without hardware (this branch)

- StationService: 52 pytest tests with mocked Moonraker, serial and go2rtc, on Windows (Python 3.11) and WSL Ubuntu
  24.04 (Python 3.12).
- `install.sh --sim` under systemd in WSL:
  - `/healthz` answers, and unauthenticated status returns 401.
  - A restart and a `kill -9` (automatic restart) leave the machine unhomed and unmoved.
  - The token appears zero times in the journal.
- Arduino core: 9 host tests (g++ with ASan/UBSan). This is not an AVR build.
- Unreal: the editor and game targets build on UE 5.8. 9 automation tests pass. Desktop (`-nohmd`) smoke runs are
  described in the report.
- Windows capture: 22 tests, including the new network stream source.
