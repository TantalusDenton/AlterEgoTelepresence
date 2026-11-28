# Troubleshooting

| Symptom | Recovery |
|---|---|
| Python/Tk missing | Install x64 Python 3.11+ with Tcl/Tk; rerun setup |
| No device | `adb devices -l`; unlock, authorize, verify cable/driver or wireless endpoint |
| unauthorized/offline | Accept phone prompt, reconnect; explicitly re-pair if trust was revoked |
| Multiple devices | Select the full serial; service does not pick arbitrarily |
| Wireless fails | Same trusted network, no client isolation, debugging port rather than pairing port |
| USB conflicts with RC-N1 | Set up wireless ADB before attaching controller |
| adb/scrcpy missing | setup -InstallTools; reopen shell for PATH, or configure full paths |
| scrcpy option missing | Update official scrcpy; use decoder=auto if --hwdec is unavailable |
| Fly unavailable | Open camera view; fly_package defaults to dji.go.v5 and can be changed |
| Capture reconnect loop | Read Saved/scrcpy.log; keep scrcpy visible and Windows unlocked; verify WGC dependencies |
| Static picture is stale | Conservative identical-frame suppression; do not assume the radio is healthy |
| Frozen camera beneath moving UI | Cannot be reliably detected by screen capture; exit HMD and use controller/Fly |
| MP4 blank | Check FFmpeg PATH, valid file and Saved/ffmpeg.log |
| WGC module missing | setup -InstallCaptureDeps; launch through repo venv/run script |
| Mapping already owned | Stop other capture process or use a separate mapping name |
| Mapping fails after resizing | Stop Unreal and capture before changing dimensions; reader holds capacity |
| Video stale | Deliberate image blanking; check source, logs and injected delay/drop; flight may continue |
| UE missing | Install separately; pass -EngineRoot or UE_ROOT. Python preview works independently |
| Compiler/toolset failure | Install VS C++/SDK and exact MSVC toolset supported by your UE release |
| Unreal module missing | Run build.ps1 successfully before launch |
| Headset black/no VR | Check Meta active OpenXR/runtime/headset/GPU, use -vr; verify desktop Unreal first |
| Touch input missing | Focus game; check unavailable-key warnings/OpenXR bindings; use keyboard fallbacks |
| Immediate stereo exit | Esc/Q, Left Menu or right stick click. Flight and capture remain independent |
| No live telemetry | Expected: battery/GPS/recording unavailable; no DJI telemetry extraction |
| Excessive delay | Use h264, lower resolution/bitrate, zero injected latency, reliable local Wi-Fi; compare actual FPS |

Versions are in `Saved/environment.json`. Unreal logs are in
`Unreal/AlterEgoDrone/Saved/Logs`; headless capture prints JSON statistics.
CPU frame age is not physical camera-to-eye latency.
