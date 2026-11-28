# Windows first run

## Dependencies

- Windows 10 1903+ / 11, interactive desktop and WGC-capable GPU driver. Local
  testing was on Windows 11; locked/minimized desktops may stop producing frames.
- Python 3.11+ x64 with Tcl/Tk. The setup creates `.venv`; synthetic preview has
  no third-party dependencies.
- ADB from Google's official platform-tools and scrcpy from
  [Genymobile](https://github.com/Genymobile/scrcpy) for Android.
- `windows-capture==2.0.1`, NumPy and OpenCV for native WGC; approximately 60 MB
  download into the venv through `-InstallCaptureDeps`.
- FFmpeg on PATH for MP4 simulation; supply your own build. It is not auto-installed.
- UE5.5+ and its supported VS2022 C++ toolset/Windows SDK. Source defaults to UE
  5.5; later versions must be tested. OpenXR and Enhanced Input are bundled plugins.
- Meta Quest Link / Oculus PC runtime for CV1/Rift S hardware tests. Set Meta as
  active OpenXR runtime in the PC app. Verify support on your actual headset.

UE, Visual Studio workloads, FFmpeg and the Meta runtime are separate installations;
the scripts do not silently install them. UE is a large download.
`-InstallTools` opts into WinGet's Google.PlatformTools and Genymobile.scrcpy
publisher packages. Alternatives: official
[Google archive](https://developer.android.com/tools/releases/platform-tools) and
[scrcpy Windows archive](https://github.com/Genymobile/scrcpy/blob/master/doc/windows.md).
Put the folders on PATH or configure full executable paths.

```powershell
.\Scripts\setup.ps1 -InstallTools -InstallCaptureDeps
.\Scripts\test.ps1 -Native -UI -WGC
.\Scripts\run.ps1
```

Reopen PowerShell after installing tools if PATH changed. Dependency paths/versions
are saved in `Saved/environment.json`. Pass `-EngineRoot` or set `UE_ROOT` for
nonstandard engine installs. Select synthetic, Start capture to validate preview.

## USB and wireless ADB

Enable Android Developer options / USB debugging, connect to the PC, unlock and
authorize this PC's debugging key. `adb devices -l` must show `device`. Select
the serial explicitly when multiple phones/endpoints exist. Open DJI Fly's live
camera view manually; process detection does not identify its foreground contents.

The RC-N1 commonly occupies the phone USB port. Initial USB authorization alone
does not provide simultaneous PC/controller connectivity. Use wireless debugging
while the phone is attached to RC-N1, unless your phone supports another setup.

For Android 11+, join a trusted local Wi-Fi network allowing peer connections.
Phone: Developer options > Wireless debugging > Pair with pairing code.
Pairing and later debugging connection ports are different:

```powershell
adb pair PHONE_IP:PAIRING_PORT
# Enter the current six digit pairing code when prompted.
adb connect PHONE_IP:DEBUGGING_PORT
adb devices -l
```

The panel supplies Pair wireless ADB and Connect ADB. Use the **debugging**
host:port as capture serial. The initial trust/code cannot be bypassed. Codes are
not saved in app config/logs. Ports can change after reboot/network changes;
select the new endpoint. Recovery retries the configured endpoint but never
silently re-pairs. For older Android, authorize over USB first, then explicitly:

```powershell
adb -s YOUR_USB_SERIAL tcpip 5555
adb connect PHONE_IP:5555
```

Disconnect PC USB, attach RC-N1 and reopen DJI Fly. Some phones reset TCP mode
when USB changes; validate on the ground. Keep debugging on a trusted network and
disable it afterward. See [scrcpy's connection guide](https://github.com/Genymobile/scrcpy/blob/master/doc/connection.md).

## Build and launch Unreal

```powershell
.\Scripts\build.ps1 -EngineRoot 'C:\Program Files\Epic Games\UE_5.5'
.\Scripts\build.ps1 -EngineRoot 'C:\Program Files\Epic Games\UE_5.5' -Package
.\Scripts\run.ps1
```

Build generates project files, builds editor/game targets and optionally cooks
the Entry map/widget materials to `Artifacts/Windows`. Errors propagate nonzero.
Without UE, `build.ps1 -CaptureOnly` validates Python; normal build intentionally
fails with missing-engine instructions.

Start a source, then Start desktop Unreal or Start VR. Manual launch with capture
already running:

```powershell
& "$env:UE_ROOT\Engine\Binaries\Win64\UnrealEditor.exe" `
  "$PWD\Unreal\AlterEgoDrone\AlterEgoDrone.uproject" -game -vr `
  '-AEDMapping=AlterEgoDrone.Video.v1' '-AEDStaleMs=1000'
```

Use `-nohmd` for desktop. Stop Unreal and capture before changing resolution.
Same-size capture can restart independently. Capture config is `Config/default.json`.
The panel saves `Saved/last-config.json`; load it explicitly with
`.venv\Scripts\python.exe -m CaptureService --config Saved\last-config.json`.
`run.ps1` deliberately starts with synthetic unless `-Source` is supplied.

## View controls

| Action | Keyboard | Oculus Touch |
|---|---|---|
| FPV / cockpit | M | Right A |
| Recenter | R | Right B |
| HUD | H | Left Y |
| Select display setting | Tab | Left X |
| Adjust selected setting | + / - | Right stick up / down |
| Fullscreen mirror window | F11 | Left stick click |
| Crosshair / reference horizon | C / V | Keyboard fallback |
| Exit stereo to desktop cockpit | Esc or Q | Left Menu or right stick click |
| Desktop horizontal look | Mouse | Head tracking in VR |

Display settings cycle through scale, distance in cm, nominal FOV, curvature in
degrees (0 = plane) and brightness. Curvature/scale affect actual visual angle;
FOV is a sizing control. Horizon is a reference, not measured aircraft attitude.
The runtime may reserve Menu; right stick and keyboard are alternative exits.
