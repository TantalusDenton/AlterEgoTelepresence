# One-shot launcher: wireless ADB -> capture service (android) -> Unreal in VR.
# Video only; fly with the physical RC-N1. Usage:
#   .\Scripts\start-alterego.ps1                         # auto-detect wireless phone
#   .\Scripts\start-alterego.ps1 -Serial PHONE_IP:DEBUG_PORT
#   .\Scripts\start-alterego.ps1 -Desktop                # no headset (-nohmd)
param([string]$Serial, [switch]$Desktop, [switch]$Panel)
$ErrorActionPreference = 'Stop'
$Root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $Root
$cfgPath = Join-Path $Root 'Saved\last-config.json'
$cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
$adb = $cfg.adb
$py = Join-Path $Root '.venv\Scripts\python.exe'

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
"@ -ForegroundColor Yellow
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

Write-Host '== Launching Unreal ==' -ForegroundColor Cyan
$ueRoot = if ($env:UE_ROOT) { $env:UE_ROOT } else { (Get-Content (Join-Path $Root 'Saved\engine.json') -Raw | ConvertFrom-Json).root }
$project = Join-Path $Root 'Unreal\AlterEgoDrone\AlterEgoDrone.uproject'
$packaged = Join-Path $Root 'Artifacts\Windows\AlterEgoDrone\Binaries\Win64\AlterEgoDrone.exe'
$opts = @($(if ($Desktop) {'-nohmd'} else {'-vr'}), "-AEDMapping=$($cfg.mapping)", "-AEDStaleMs=$($cfg.stale_ms)",
          "-AEDSettings=`"$(Join-Path $Root 'Saved\display.json')`"", '-windowed', '-ResX=1280', '-ResY=720')
if (Test-Path $packaged) { $ue = Start-Process $packaged -ArgumentList $opts -PassThru }
else { $ue = Start-Process (Join-Path $ueRoot 'Engine\Binaries\Win64\UnrealEditor.exe') -ArgumentList (@("`"$project`"", '-game') + $opts) -PassThru }

Write-Host @"
AlterEgo running. Unreal PID $($ue.Id), capture PID $($capture.Id).
Open DJI Fly's live camera view on the phone. Exit VR: Esc/Q or right-stick click.
Press Enter here to stop everything.
"@ -ForegroundColor Green
Read-Host | Out-Null
foreach ($p in @($ue, $capture)) { if (-not $p.HasExited) { Stop-Process -Id $p.Id -ErrorAction SilentlyContinue } }
