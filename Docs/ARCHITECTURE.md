# Local telepresence architecture

The Mini 4K camera reaches DJI Fly through the stock RC-N1 controller. scrcpy
mirrors the Android display with `--no-control`. Windows Graphics Capture (WGC,
via the pinned native `windows-capture` Python wrapper) captures its borderless
named window. Resizing preserves aspect ratio and adds letterboxing. There is no
private scrcpy protocol, V4L2 assumption, cloud, MQTT or flight SDK in this path.

| Component | Implementation |
|---|---|
| AndroidConnectionManager | ADB discovery, authorization/offline states, explicit pairing, wireless connection, Fly process presence |
| ScrcpyProcessManager | Public CLI feature detection, owned process/log, restart, no-control mode |
| VideoCaptureService | Source lifecycle, recovery, statistics, fault injection |
| VideoFrameTransport | Local Win32 mapping and mutex; one BGRA latest-frame slot |
| UnrealVideoReceiver | Nonblocking validation/copy, bounded texture upload |
| VRDisplayManager | World-space UMG plane/cylinder, fixed horizon, adjustments |
| SessionManager | Capture start/stop/restart independently from the headset |
| TelemetryProvider | Nullable values; explicitly labeled mocks only in simulation |

## Execution and buffering

WGC runs a native callback thread with a single latest resized image. MP4 decode
runs in FFmpeg with a dedicated pipe-draining thread. The service publishes from
its supervisor thread. Unreal polls on the game thread and schedules at most one
render-thread upload. Header/pixels are protected by the same mutex. Zero-timeout
acquisition skips busy frames. Slow consumers do not create a producer queue.

The pipeline includes WGC GPU readback, fitting the BGRA canvas, a shared-memory
copy, Unreal's upload-buffer copy and GPU upload. It is not zero-copy. A future
shared D3D texture transport can reduce copies. Tk downsamples its optional preview
to at most 800×400 at 10 FPS, independently of Unreal's feed.

Only requested artificial latency creates a bounded delay queue, limited by
configuration validation to 256 MiB. Drop injection
simulates decoded-frame loss, not H.264 packet corruption. scrcpy owns real
decoding; codec/bitrate/FPS and available hardware decoding are configurable.
`--hwdec` is used only if advertised by the installed binary's help. Windows
1 ms timer resolution is requested during capture and restored on stop.

## Timing, recovery and limitations

System-wide QPC timestamps represent CPU callback arrival/decode completion.
Capture-to-publish time and consumer frame age exclude Android/drone radio,
GPU presentation and headset scanout. They are never camera-to-eye measurements.
The receiver checks timestamps/connection flags every tick, even with unchanged
sequence. A stale image is hidden and its warning survives the HUD toggle.

Identical WGC images are suppressed by CRC32. A completely static healthy scene
can therefore become conservatively stale. A frozen camera beneath changing
Fly overlays cannot be detected reliably. The UI reports Android screen video,
not DJI radio health. Keep DJI Fly visible: process presence does not prove its
foreground view is the camera. Live telemetry is never inferred from pixels.

On a clean stop the connected flag clears; after a crash timestamps expire.
The same-size producer may restart while Unreal retains its mapping. Stop all
readers before changing dimensions/capacity. Capture does not depend on the HMD
and keeps operating through headset loss; OpenXR reconnect behavior needs tests.

## Unreal and future adapters

The built-in engine Entry map boots a C++ game mode/pawn. Head camera and motion
controller components use OpenXR. The world-space WidgetComponent displays one
UImage on a cylinder, with HUD, stale warning and reference crosshair/horizon.
Recenter anchors to position/yaw only; head movement does not rotate the surface.
Both eyes see the same image. Cockpit narrows the display and adds nullable
telemetry. Inputs adjust views only. Panel mode changes are atomically written
to `Saved/display.json`, polled by the pawn twice per second.

Python VehicleAdapter and C++ IVehicleAdapter isolate connectivity and telemetry.
The Mini 4K adapter has no command methods. Future PX4, ArduPilot, ROS 2, Pi,
MQTT telemetry, AI vision, missions, physical camera tracking, stereo and docking
can attach behind these interfaces. Flight control requires a separate explicit
capability; none is provided for Mini 4K. Old `apps/` experiments are isolated.

See [the wire ABI](../Shared/PROTOCOL.md) and [setup](SETUP.md).

## Two bodies: AlterEgo Drone and AlterEgo Station

The VR app starts on a **home screen** with two cards. It is a world-space UMG panel, used with the
Touch laser + trigger or with the mouse. Every body implements `IAlterEgoBody` (`AlterEgoBody.h`), which
advertises capability flags: Video, Telemetry, MotionControl, Manipulator, Health and Simulation. The UI
shows only the controls a body advertises.

- `FAlterEgoSession` keeps at most one body active. Selecting a body, or returning home, first deactivates
  the previous one.
- Deactivating the Station sends `station.stop` and `release_control` and resets client teleop.
- **Drone** (`FDroneBody`): wraps the existing `FDjiMini4KAdapter`. Video and health only, no motion control.
  The original DJI screen, HUD, modes and key bindings are kept in their own input context.
- **Station** (`FStationBody`): a converted Ender-3 with a servo gripper and a camera. Each layer has its own file:
  - `StationClient` is the WebSocket, lease and heartbeat layer.
  - `StationTeleop` is the pure input-to-intent logic (unit tested).
  - `StationScreenWidget` draws the video, HUD and workspace map.
  - `StationProtocol` parses telemetry and builds messages.

Station video uses the same latest-frame shared-memory transport with its own mapping,
`AlterEgoStation.Video.v1`. On Windows, CaptureService's `stream` source pulls the go2rtc RTSP feed
(or `synthetic` for sim). The Station screen never shows DJI telemetry, and the drone screen never shows
Station telemetry.

The Station runs on two hosts (see [the split setup](STATION_SPLIT.md) for wiring and network):

```text
Video:   USB webcam(s) / Ring live view -> go2rtc on the CAMERA HOST (Linux PC, optional VAAPI/NVENC encode)
         -RTSP over Tailscale-> CaptureService stream -> AlterEgoStation.Video.v1 -> Unreal Station screen
Control: Touch/keyboard -> StationTeleop -> WebSocket v1 (Tailscale) -> alterego-station on the CONTROL HOST
         (Raspberry Pi 2) -> Moonraker -> klippy -USB-> SKR Mini E3 V3 (Klipper MCU firmware: step timing)
                                                 |  -USB serial-> Arduino gripper (servo + HX711)
Health:  alterego-station -HTTP over the wired Ethernet link-> alterego-camera (optional; can only block motion)
```

In simulation (`start-alterego.ps1 -StationSim`) the camera host and the control host are two local
processes on the VR PC, talking over localhost exactly as they do over the Ethernet link.

Safety is layered:

- **Client**: no stream without the dead-man, camera, focus and tracking. An explicit stop is sent on release.
- **Server (Pi 2)**: lease, sequence and TTL checks, gate checks every 40 ms, and a local timeout stop.
  None of these wait on the camera host.
- **Klipper**: homing and limits, and `M112` for the E-stop.
- **Arduino**: host watchdog, force limit, stall and overcurrent handling.

See [Station protocol](../Shared/STATION_PROTOCOL.md), [split setup](STATION_SPLIT.md),
[StationService](../StationService/README.md), [StationCamera](../StationCamera/README.md),
[commissioning](STATION_COMMISSIONING.md) and [hardware tests](STATION_HARDWARE_TEST.md).
