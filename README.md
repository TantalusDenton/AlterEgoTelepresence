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
| `Shared/` | Versioned shared-memory protocol and C++ ABI |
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
