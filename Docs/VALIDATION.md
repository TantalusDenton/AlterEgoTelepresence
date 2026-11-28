# Validation record — October 20, 2026

Validation used Python 3.11, Visual Studio 2022 C++ build tools, the Windows SDK,
FFmpeg, the Windows Graphics Capture Python wrapper, ADB platform tools and
scrcpy. Exact local installation paths and machine-specific reports are excluded
from version control. Unreal Engine and the Meta OpenXR runtime were unavailable
for validation in this environment.

Checks performed:

- All 21 automated tests pass. They cover config validation, actual MP4 decode/loop,
  device
  parsing/mocked disconnection/recovery, real Windows cross-process shared memory,
  telemetry labeling, latest frames, session lifecycle, stale feed and fault injection.
- Native smoke compiles VideoReceiverProbe.cpp with MSVC and receives multiple
  1280×720 frames from the Python producer. It checks ABI offsets/size, validity,
  mutex cooperation, copied alpha and local QPC age. This is transport evidence,
  not validation of Unreal APIs or rendering.
- UI smoke launches Tk, starts capture, renders preview frames and exits cleanly.
- UI visual QA was inspected from `Saved/panel-smoke.png`; the smoke also checks
  editable serial/wireless endpoint selection. A run rendered 20 preview frames.
- WGC smoke captures a real animated local window, verifies changing 1280×720
  BGRA frames and frozen-image suppression; output Saved/wgc-smoke.png. This is
  native Windows capture evidence, not Android/DJI evidence.
- Setup records detected versions and capture-only build compiles Python modules.
- Normal build stops with the explicit missing-UE error after validating capture.
  **Unreal compilation/packaging/launch and all Rift/Android hardware checks remain
  unverified.** No end-to-end hardware completion is claimed.
- ADB discovery returned no connected phones. Headless Android mode was
  exercised without a phone and correctly reported reconnect guidance and exited
  cleanly after its requested duration. The installed scrcpy build's actual help was checked:
  required view-only/window/codec/buffering options exist; --hwdec is absent and
  correctly omitted for decoder=auto.
- A native receiver run delivered dozens of distinct frames; sampled local CPU
  frame age stayed within tens of milliseconds. This is a local transport smoke
  result, not a hardware latency guarantee or camera-to-eye measurement.

Finish on a compatible machine:

```powershell
.\Scripts\setup.ps1 -EngineRoot 'C:\Program Files\Epic Games\UE_5.5' -InstallTools -InstallCaptureDeps
.\Scripts\test.ps1 -Native -UI -WGC
.\Scripts\build.ps1 -EngineRoot 'C:\Program Files\Epic Games\UE_5.5'
.\Scripts\build.ps1 -EngineRoot 'C:\Program Files\Epic Games\UE_5.5' -Package
.\Scripts\run.ps1
```

Run [HARDWARE_TEST.md](HARDWARE_TEST.md) to verify the remaining acceptance
criteria. Mock telemetry, discovery and reconnection are clearly simulation.
