# AlterEgoDrone

Local Windows VR telepresence for a DJI Mini 4K, RC-N1, Android DJI Fly and Oculus
Rift CV1/Rift S using Unreal Engine 5 + OpenXR. Fly with the physical controller.
The PC application only views the phone screen; it never sends flight commands.

```text
Mini 4K -> RC-N1 -> Android / DJI Fly -> scrcpy -> Windows Graphics Capture
        -> local BGRA shared memory -> Unreal virtual screen -> OpenXR / Rift
```

The camera image is monoscopic and shown to both eyes on a virtual surface. This
does not create stereo vision or 360-degree video. Mirroring includes DJI Fly's
UI. Live battery, GPS and recording state are **Unavailable**; reliable DJI
telemetry extraction is not implemented.

## AlterEgo Station (second body)

The same VR app now opens on a **home screen**:

- **AlterEgo Drone**: the DJI experience above, unchanged.
- **AlterEgo Station**: a converted Ender-3 (Klipper on an SKR Mini E3 V3) with an Arduino servo gripper,
  an HX711 load cell and a USB or Ring camera. Two hosts run it, reached over Tailscale: a **Raspberry Pi 2**
  (control: lease, motion via Klipper, gripper) and a **Linux PC** (camera: go2rtc video). They are wired
  together by Ethernet. See [the split setup](Docs/STATION_SPLIT.md).

Return home from either body by holding **B** or **Left Menu**, or pressing **Backspace**.
Switching bodies always stops Station motion and releases its control lease.

```powershell
.\Scripts\setup.ps1 -InstallStationDeps
.\Scripts\start-alterego.ps1 -SkipDrone -StationSim -Desktop   # whole Station in simulation, no hardware
.\Scripts\start-alterego.ps1 -SkipDrone -StationControlHost PI_TAILSCALE_HOST -StationCameraHost CAMERA_TAILSCALE_HOST
```

Station controls:

- **Touch**:
  - Hold a grip as the dead-man. Left stick moves X and the Y bed, right stick Y moves Z, right trigger closes the jaws.
  - Left trigger is precision mode. **A** is E-stop. Hold X to reset, hold the left-stick click to home, Y hides the HUD.
- **Keyboard**: Space is the dead-man, WASD moves X/Y, Q/E moves Z, `[` `]` drive the jaws, Ctrl is precision.
  Esc or P is E-stop. Hold T to reset, hold G to home, H toggles the HUD.

Read: [split setup](Docs/STATION_SPLIT.md), [StationService](StationService/README.md) (Pi 2),
[StationCamera](StationCamera/README.md) (camera PC), [protocol](Shared/STATION_PROTOCOL.md),
[firmware](Firmware/README.md), [commissioning](Docs/STATION_COMMISSIONING.md), and the
[hardware tests](Docs/STATION_HARDWARE_TEST.md), all still unverified on real hardware.

## Run without hardware

From PowerShell in this folder:

```powershell
.\Scripts\setup.ps1
.\Scripts\run.ps1
```

Select **synthetic**, then **Start capture** for the moving desktop test pattern.
Select **mp4** and browse to a local video for FFmpeg playback. Synthetic viewing
only requires Python 3.11+ with Tcl/Tk; no third-party packages or network access.

```powershell
.\Scripts\run.ps1 -Headless -Duration 10
.\Scripts\run.ps1 -Source mp4 -MP4 C:\Videos\test.mp4
.\Scripts\test.ps1 -Native -UI -WGC
```

The WGC test needs capture dependencies, MP4 tests need FFmpeg, and the native
receiver test needs MSVC. See [setup](Docs/SETUP.md).

## Build and use Unreal

Install UE5 separately (source target: UE 5.5+, **not compiled here**) and its
supported VS2022 C++ toolset, then configure Meta's PC OpenXR runtime.

```powershell
.\Scripts\setup.ps1 -EngineRoot 'C:\Program Files\Epic Games\UE_5.5' -InstallTools -InstallCaptureDeps
.\Scripts\build.ps1 -EngineRoot 'C:\Program Files\Epic Games\UE_5.5'
.\Scripts\run.ps1
```

Start capture, then **Start VR** or **Start desktop Unreal**. Unreal and capture
can restart independently. Stop both before changing resolution because readers
retain the mapping's original capacity. `build.ps1 -Package` stages the game in
`Artifacts/Windows`. The project creates its pawn, curved screen, HUD and inputs
in C++; no hand-built Blueprints or downloaded assets are required.

## Validation status

- Passed automated tests for configuration, discovery/loss/reconnection through
  mocks, actual Windows shared memory across processes, latest-frame delivery,
  telemetry labels, stale feeds, session restart, delay/drop and FFmpeg MP4 looping.
- Compiled a C++ Win32 receiver with MSVC and received actual 1280×720 frames
  from the Python service using the shared wire header.
- Launched the desktop panel and rendered synthetic preview video.
- Captured an animated Windows window with real WGC and verified frozen-image
  suppression. This does **not** verify Android/DJI screen capture.
- **Unverified:** Unreal compilation/packaging/launch, OpenXR/Rift rendering and
  inputs, Android/DJI Fly/scrcpy hardware capture, wireless pairing, headset loss
  recovery and camera-to-eye latency. Unreal and the Oculus runtime are absent.

The hardware acceptance criteria remain open. See [validation](Docs/VALIDATION.md)
and the exact [hardware test procedure](Docs/HARDWARE_TEST.md).

## Repository

| Folder | Purpose |
|---|---|
| `CaptureService/` | Windows capture, supervision, simulation, desktop panel |
| `Unreal/AlterEgoDrone/` | C++ UE project, OpenXR, Enhanced Input, curved UMG video |
| `Shared/` | Versioned shared-memory protocol and C++ ABI; Station WebSocket protocol |
| `StationService/` | Station control host for the Raspberry Pi 2 (Starlette, Klipper/Moonraker, gripper, systemd) |
| `StationCamera/` | Station camera host for a Linux PC (go2rtc streams, health API, systemd) |
| `Firmware/` | Arduino gripper firmware (servo + HX711) and host tests |
| `Tests/` | Automated tests and native/UI/WGC smoke checks |
| `Scripts/` | Setup, build, launch and tests |
| `Config/` | Defaults: 1280×720 at 30 FPS |
| `Docs/` | [Setup](Docs/SETUP.md), [architecture](Docs/ARCHITECTURE.md), [troubleshooting](Docs/TROUBLESHOOTING.md) |
| `apps/` | Earlier, isolated autonomy/MQTT experiments; not launched by this MVP |

The old experiments do not establish Mini 4K SDK compatibility and are not a
supported drone-control implementation. Future adapters must advertise flight
controls separately; the Mini 4K adapter exposes screen video only.

Use a co-located visual observer with unaided sight and direct communication
when flying with an opaque headset, and comply with the rules for your operation.
Video loss does not mean the aircraft stopped. Read [safety](Docs/safety.md).
