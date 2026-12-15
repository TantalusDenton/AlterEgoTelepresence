# One-shot launcher for the AlterEgo VR app (home screen: AlterEgo Drone / AlterEgo Station).
# Drone: wireless ADB -> capture service (android) -> Unreal. Video only; fly with the physical RC-N1.
# Station: control host (Raspberry Pi 2: lease, motion, gripper) and camera host (Linux PC: go2rtc RTSP),
# or a local simulation of both. Hosts are Tailscale names/IPs; never commit real ones.
# Usage:
#   .\Scripts\start-alterego.ps1                         # auto-detect wireless phone (as before)
#   .\Scripts\start-alterego.ps1 -Serial PHONE_IP:DEBUG_PORT
#   .\Scripts\start-alterego.ps1 -Desktop                # no headset (-nohmd)
#   .\Scripts\start-alterego.ps1 -StationSim             # + simulated control host, camera host and feed (one PC)
#   .\Scripts\start-alterego.ps1 -StationControlHost PI_TAILSCALE_HOST -StationCameraHost CAMERA_TAILSCALE_HOST
#   .\Scripts\start-alterego.ps1 -StationHost STATION_TAILSCALE_HOST   # old single-host setup (both on one box)
#   .\Scripts\start-alterego.ps1 -StationCamera rtsp://CAMERA_TAILSCALE_HOST:8554/station_cam   # explicit feed URL
#   .\Scripts\start-alterego.ps1 -SkipDrone -StationSim  # no phone needed
#   .\Scripts\start-alterego.ps1 -Body station           # skip the home screen
param([string]$Serial, [switch]$Desktop, [switch]$Panel, [switch]$SkipDrone, [switch]$StationSim,
      [string]$StationCamera, [string]$StationControlHost, [string]$StationCameraHost, [string]$StationHost,
      [ValidateSet('', 'drone', 'station')][string]$Body = '')
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $Root
$cfgPath = Join-Path $Root 'Saved\last-config.json'
if (-not (Test-Path $cfgPath)) { Copy-Item (Join-Path $Root 'Config\default.json') $cfgPath }
$cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
$adb = $cfg.adb
$py = Join-Path $Root '.venv\Scripts\python.exe'
$procs = @()
$stationOpts = @()

if ($StationSim) {
    if ($StationControlHost -or $StationCameraHost -or $StationHost) {
        Write-Host 'Note: -StationSim runs everything on this PC; the host options are ignored.' -ForegroundColor Yellow
    }
    # Same split as the real robot, as two local processes: camera host first, then the control host
    # that monitors it over HTTP (the Pi 2 <-> camera PC Ethernet link in hardware).
    Write-Host '== Starting simulated Station camera host (127.0.0.1:8780) ==' -ForegroundColor Cyan
    $procs += Start-Process -FilePath $py -ArgumentList @('-m', 'alterego_camera', 'sim', '--no-auth', '--port', '8780') `
        -WorkingDirectory (Join-Path $Root 'StationCamera') -PassThru -WindowStyle Minimized
    Write-Host '== Starting simulated Station control host (127.0.0.1:8765) ==' -ForegroundColor Cyan
    $procs += Start-Process -FilePath $py -ArgumentList @('-m', 'alterego_station', 'sim', '--no-auth', '--port', '8765',
        '--camera-host', 'http://127.0.0.1:8780') `
        -WorkingDirectory (Join-Path $Root 'StationService') -PassThru -WindowStyle Minimized
    $stationOpts += @('-AEStationUrl=ws://127.0.0.1:8765/api/v1/ws', '-AEStationCameraHost=127.0.0.1')
} else {
    # Split setup: the control host falls back to -StationHost; the camera host falls back to
    # -StationHost, then the control host (old single-host setup), then Saved/station.json.
    $ctlHost = if ($StationControlHost) { $StationControlHost } else { $StationHost }
    $camHost = if ($StationCameraHost) { $StationCameraHost } elseif ($StationHost) { $StationHost } else { $StationControlHost }
    if (-not $camHost -and -not $StationCamera) {
        $stationJson = Join-Path $Root 'Saved\station.json'
        if (Test-Path $stationJson) {
            $sj = Get-Content $stationJson -Raw | ConvertFrom-Json
            if ($sj.camera_host) { $camHost = $sj.camera_host }
        }
    }
    if ($ctlHost) { $stationOpts += "-AEStationControlHost=$ctlHost" }
    if ($camHost) {
        $stationOpts += "-AEStationCameraHost=$camHost"
        if (-not $StationCamera) { $StationCamera = "rtsp://${camHost}:8554/station_cam" }
    }
}
if ($StationCamera -or $StationSim) {
    $camArgs = @('-m', 'CaptureService', '--config', "`"$(Join-Path $Root 'Config\station-camera.json')`"", '--headless')
    if ($StationCamera) { $camArgs += @('--source', 'stream', '--url', $StationCamera) }
    Write-Host "== Starting Station camera feed ($(if ($StationCamera) {'network stream'} else {'SIMULATED'})) ==" -ForegroundColor Cyan
    $procs += Start-Process -FilePath $py -ArgumentList $camArgs -WorkingDirectory $Root -PassThru -WindowStyle Minimized
}
if ($Body) { $stationOpts += "-AEAutoSelect=$Body" }
if ($SkipDrone) {
    Write-Host 'Drone capture skipped; the home screen shows the drone camera as disconnected.' -ForegroundColor Yellow
} else {

Write-Host '== AlterEgo: checking ADB ==' -ForegroundColor Cyan
& $adb start-server | Out-Null
if ($Serial) { & $adb connect $Serial | Write-Host }
$devices = & $adb devices | Select-Object -Skip 1 | Where-Object { $_ -match '\tdevice$' } | ForEach-Object { ($_ -split '\t')[0] }
if (-not $Serial) {
    $Serial = $devices | Where-Object { $_ -match ':\d+$' } | Select-Object -First 1
    if (-not $Serial -and $cfg.serial) {
        Write-Host "Trying last endpoint $($cfg.serial)..."
        & $adb connect $cfg.serial | Write-Host
        $devices = & $adb devices | Select-Object -Skip 1 | Where-Object { $_ -match '\tdevice$' } | ForEach-Object { ($_ -split '\t')[0] }
        if ($devices -contains $cfg.serial) { $Serial = $cfg.serial }
    }
}
if (-not $Serial -or -not ((& $adb devices) -match [regex]::Escape($Serial) + '\s+device')) {
    Write-Host @"
No wireless phone found. On the phone: Developer options > Wireless debugging,
read the IP:PORT shown under 'IP address & Port' (debugging port, NOT the pairing port),
then rerun:  .\Scripts\start-alterego.ps1 -Serial IP:PORT
If never paired on this network:  & '$adb' pair IP:PAIRING_PORT
Or start without the drone:  .\Scripts\start-alterego.ps1 -SkipDrone -StationSim
"@ -ForegroundColor Yellow
    foreach ($p in $procs) { if (-not $p.HasExited) { Stop-Process -Id $p.Id -ErrorAction SilentlyContinue } }
    exit 1
}
Write-Host "Phone: $Serial" -ForegroundColor Green

# Persist serial so the panel/capture use the current endpoint.
$cfg.serial = $Serial
$cfg.source = 'android'
$cfg | ConvertTo-Json | Set-Content -Encoding UTF8 $cfgPath

if ($Panel) {
    # Interactive panel: click Start capture, then Start VR.
    & $py -m CaptureService --config $cfgPath
    exit $LASTEXITCODE
}

Write-Host '== Starting capture service (new window) ==' -ForegroundColor Cyan
$capture = Start-Process -FilePath $py -ArgumentList @('-m','CaptureService','--config',"`"$cfgPath`"",'--headless') `
    -WorkingDirectory $Root -PassThru
Start-Sleep -Seconds 4
if ($capture.HasExited) { throw "Capture service exited (code $($capture.ExitCode)). Run with -Panel to see details." }
$procs += $capture
}
if ($procs.Count -gt 0) {
    Start-Sleep -Seconds 2
    foreach ($p in $procs) { if ($p.HasExited) { throw "A helper process exited early (code $($p.ExitCode))." } }
}

Write-Host '== Launching Unreal ==' -ForegroundColor Cyan
$ueRoot = if ($env:UE_ROOT) { $env:UE_ROOT } else { (Get-Content (Join-Path $Root 'Saved\engine.json') -Raw | ConvertFrom-Json).root }
$project = Join-Path $Root 'Unreal\AlterEgoDrone\AlterEgoDrone.uproject'
$packaged = Join-Path $Root 'Artifacts\Windows\AlterEgoDrone\Binaries\Win64\AlterEgoDrone.exe'
$opts = @($(if ($Desktop) {'-nohmd'} else {'-vr'}), "-AEDMapping=$($cfg.mapping)", "-AEDStaleMs=$($cfg.stale_ms)",
          "-AEDSettings=`"$(Join-Path $Root 'Saved\display.json')`"", '-windowed', '-ResX=1280', '-ResY=720') + $stationOpts
if (Test-Path $packaged) { $ue = Start-Process $packaged -ArgumentList $opts -PassThru }
else { $ue = Start-Process (Join-Path $ueRoot 'Engine\Binaries\Win64\UnrealEditor.exe') -ArgumentList (@("`"$project`"", '-game') + $opts) -PassThru }

Write-Host @"
AlterEgo running. Unreal PID $($ue.Id).
Pick a body on the home screen (Touch laser + trigger, or mouse). Return home: hold B / Left Menu, or Backspace.
Drone: open DJI Fly's live camera view on the phone. Station: hold a grip to enable motion; A or Esc = E-stop.
Press Enter here to stop everything.
"@ -ForegroundColor Green
Read-Host | Out-Null
foreach ($p in @($ue) + $procs) { if ($p -and -not $p.HasExited) { Stop-Process -Id $p.Id -ErrorAction SilentlyContinue } }
