# AlterEgo Station: split control and camera hosts

The Station runs on two Linux machines instead of one server:

| Host | Hardware | Runs | Does not run |
|---|---|---|---|
| **Control host** | Raspberry Pi 2 (ARMv7 32-bit, 1 GB RAM, Raspberry Pi OS Bookworm Lite) | `alterego-station` (lease, auth, heartbeats, stale-command stop, motion, gripper), Klipper host (`klippy`), Moonraker, Tailscale | No video, no go2rtc, no camera drivers |
| **Camera host** | Any regular Linux PC (x86_64, Debian/Ubuntu) | go2rtc (USB/V4L2 webcam, Ring, test pattern; optional VAAPI/NVENC encode), `alterego-camera` (health API), Tailscale | No Moonraker, no Klipper, no serial devices |
| **VR PC** | Windows, headset | Unreal, CaptureService (pulls RTSP), launcher | — |

Why: a Pi 2 can encode 720p H.264 but has little CPU or RAM to spare, 100 Mbit Ethernet and no Wi-Fi.
Control traffic is tiny, and Klipper's host process plans moves comfortably on a Pi 2 for three slow
axes. Video is the heavy part, so it goes to the PC, which also leaves room for stereo cameras and
hardware encoding.

## Wiring

```text
                 mains ──► 24 V PSU ──► SKR Mini E3 V3 (steppers X/Y/Z, endstops; heaters disconnected)
                                              ▲
                                              │ USB (data; through a PortaPow data-only adapter or
                                              │      a cable with 5 V cut, so the Pi does not back-power the board)
 ┌──────────────────────────┐                 │
 │ Raspberry Pi 2           │─── USB ─────────┘   /dev/serial/by-id/usb-Klipper_stm32g0b1…
 │ CONTROL HOST             │
 │ 5 V 2.5 A supply         │─── USB ─────────►   Arduino Uno (gripper servo + HX711 load cell)
 │ klippy + Moonraker       │                     /dev/serial/by-id/usb-Arduino…   (servo on its own 5–6 V supply,
 │ alterego-station :8765   │                                                         grounds common with the Arduino)
 │ eth0 ────────────────────┼──┐
 │ (Wi-Fi dongle optional,  │  │ wired Ethernet (direct cable or a switch; 100 Mbit on the Pi side)
 │  not needed)             │  │
 └──────────────────────────┘  │
                               │
 ┌──────────────────────────┐  │
 │ Linux PC                 │  │
 │ CAMERA HOST              │◄─┘ link NIC
 │ go2rtc RTSP :8554        │─── USB ─────────►   USB webcam (or two for a stereo pair)
 │ alterego-camera :8780    │                     /dev/v4l/by-id/…
 │ (iGPU/NVIDIA: optional   │
 │  hardware encode)        │─── LAN/Internet ──► Ring cloud (only if the Ring doorbell is the camera)
 └──────────────────────────┘
```

Stepper timing never runs on the Pi: Klipper's MCU firmware on the SKR generates steps from timed
commands, and the Arduino runs the servo and HX711 loop with its own host watchdog. The Pi only sends commands.

The Pi 2's own USB ports share one 480 Mbit bus with its Ethernet. Control traffic (Klipper and the gripper)
uses a few kB/s, so this is fine; it is one more reason to keep the video off the Pi.

## Network

```text
                         Tailscale tailnet (WireGuard)
   VR PC (Windows) ─────────────┬─────────────────────────────┐
     │ WebSocket v1             │                             │ RTSP (H.264)
     │ ws://PI_TAILSCALE_HOST:8765/api/v1/ws                  │ rtsp://CAMERA_TAILSCALE_HOST:8554/station_cam
     ▼                          │                             ▼
   Pi 2 control host ◄──────── wired Ethernet link ─────────► Camera PC
     alterego-station             (private subnet you choose)   alterego-camera  bound to CAMERA_LINK_IPV4:8780
       bound to PI_TAILSCALE_IPV4:8765                          go2rtc RTSP      bound to CAMERA_TAILSCALE_IPV4:8554
     Moonraker 127.0.0.1:7125 only                              go2rtc API       127.0.0.1:1984 only
     polls http://CAMERA_LINK_IPV4:8780/api/v1/camera (bearer token, 1 Hz, optional)
```

- The names above are **placeholders**. Use your own Tailscale names or `tailscale ip -4`, and pick any
  private subnet for the link (static addresses on both ends, no gateway on the link). Never commit them.
- The VR PC talks to the Pi only for control and to the camera PC only for video, both over Tailscale.
- The Pi reaches the camera PC's health API over the wired link, so the link works even if Tailscale is down.
  If you prefer, point `[camera_host] url` at the camera PC's Tailscale address instead and bind
  `alterego-camera` there.
- Moonraker, go2rtc's API and the Arduino are never exposed on any network.
- Tailscale on the Pi 2: the official ARMv7 package works. `tailscaled` uses tens of MB of RAM.

## Safety and the camera host

- Every stop (dead-man release, stale command after ≤ 200 ms, heartbeat loss after 600 ms, lease loss,
  E-stop) is decided on the Pi and never waits on the camera host. The camera link polls on its own task
  with a 1 s timeout and the control loop reads only its cached answer.
- The camera host can only **block** motion: `CAMERA_UNAVAILABLE` when it reports the view not live,
  `CAMERA_HOST_UNREACHABLE` when it has not answered for 3 s. It can never enable motion.
- Leaving `[camera_host] url` empty turns the link off. Motion is then gated on the VR client's own
  video-freshness report only (`CLIENT_VIDEO_STALE`), which always applies anyway.

## Installing

Control host (Pi 2), from a checkout of this repository on the Pi:

```bash
# 1. Klipper host + Moonraker on the Pi (KIAUH or the Klipper docs); flash Klipper to the SKR as before.
# 2. Copy StationService/klipper/printer.cfg (set [mcu] serial to the by-id path) and moonraker.conf.
cd StationService && sudo ./deploy/install-pi2.sh
sudoedit /etc/alterego-station/station.toml   # PI_TAILSCALE_IPV4, gripper port, [camera_host] url
sudoedit /etc/alterego-station/station.env    # paste the camera PC's ALTEREGO_CAMERA_TOKEN
```

Camera host (Linux PC):

```bash
cd StationCamera && sudo ./deploy/install.sh --go2rtc /path/to/go2rtc_linux_amd64
sudoedit /etc/alterego-camera/camera.toml     # CAMERA_LINK_IPV4, kind, encoder, layout
sudoedit /etc/alterego-camera/camera.env      # webcam by-id path (Ring tokens only for Ring)
/opt/alterego-camera/venv/bin/python -m alterego_camera go2rtc-config --config /etc/alterego-camera/camera.toml
sudoedit /etc/alterego-camera/go2rtc.yaml     # paste the streams section; set CAMERA_TAILSCALE_IPV4
sudo systemctl restart alterego-go2rtc alterego-camera
```

VR PC: `Saved/station.json` (git-ignored):

```json
{"control_host": "PI_TAILSCALE_HOST", "camera_host": "CAMERA_TAILSCALE_HOST", "token": "<station token>", "operator": "<name>"}
```

or pass them on the launcher: `.\Scripts\start-alterego.ps1 -StationControlHost … -StationCameraHost …`.
The old single-host keys still work: `"url": "ws://HOST:8765/api/v1/ws"` (camera assumed on the same host),
or `-StationHost HOST`.

## Single machine

Both services can still run on one Linux box (install both; set `[camera_host] url = "http://127.0.0.1:8780"`
and bind `alterego-camera` to 127.0.0.1). `start-alterego.ps1 -StationSim` runs both simulated on the VR PC.
`Tests/station_split_smoke.py` checks the split with two local processes.
