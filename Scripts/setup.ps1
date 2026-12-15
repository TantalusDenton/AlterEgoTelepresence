param([string]$EngineRoot, [switch]$InstallTools, [switch]$InstallCaptureDeps, [switch]$InstallStationDeps)
. (Join-Path $PSScriptRoot 'common.ps1')
Set-Location -LiteralPath $RepoRoot
$python = Get-Python
Invoke-Checked $python @('-c', 'import sys, tkinter; assert sys.version_info >= (3,11); print(sys.version); print("Tk", tkinter.TkVersion)')
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    Invoke-Checked $python @('-m', 'venv', '.venv')
}
$python = Get-Python
if ($InstallCaptureDeps) {
    Write-Host 'Installing pinned Windows Graphics Capture wrapper, NumPy and OpenCV into .venv (about 60 MB download).'
    Invoke-Checked $python @('-m', 'pip', 'install', '-r', 'CaptureService\requirements.txt')
}
if ($InstallStationDeps) {
    Write-Host 'Installing pinned AlterEgo Station control-host and camera-host dependencies into .venv (for -StationSim and tests).'
    Invoke-Checked $python @('-m', 'pip', 'install', '-r', 'StationService\requirements-dev.txt')
    Invoke-Checked $python @('-m', 'pip', 'install', '-r', 'StationCamera\requirements-dev.txt')
}
if ($InstallTools) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw 'Install Windows App Installer for winget, or add official adb/scrcpy downloads to PATH.' }
    foreach ($id in @('Google.PlatformTools', 'Genymobile.scrcpy')) {
        $toolName = if ($id -eq 'Google.PlatformTools') { 'adb' } else { 'scrcpy' }
        if (Get-Command $toolName -ErrorAction SilentlyContinue) {
            Write-Host "$toolName already available; keeping the installed version."
            continue
        }
        Invoke-Checked 'winget' @('install', '--exact', '--id', $id, '--source', 'winget', '--accept-source-agreements', '--accept-package-agreements', '--silent', '--disable-interactivity')
        Refresh-ToolPath
    }
    Write-Host 'Reopen PowerShell if PATH changed after installing tools.'
}
$engine = Find-Unreal $EngineRoot
$vswhere = 'C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
$compiler = if (Test-Path -LiteralPath $vswhere) {
    & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
}
$sdk = @(Get-ChildItem 'C:\Program Files (x86)\Windows Kits\10\Include' -Directory -ErrorAction SilentlyContinue | ForEach-Object Name)
$openxr = (Get-ItemProperty 'HKLM:\SOFTWARE\Khronos\OpenXR\1' -ErrorAction SilentlyContinue).ActiveRuntime
$report = [ordered]@{ unreal = $engine; visual_studio_cpp = $compiler; windows_sdks = $sdk; openxr_runtime = $openxr }
foreach ($tool in @('adb', 'scrcpy', 'ffmpeg')) {
    $command = Get-Command $tool -ErrorAction SilentlyContinue
    if ($command) {
        $output = & $command.Source $(if ($tool -eq 'adb') { 'version' } elseif ($tool -eq 'scrcpy') { '--version' } else { '-version' }) 2>&1
        $lineCount = if ($tool -eq 'adb') { 3 } else { 2 }
        $report[$tool] = @{ path = $command.Source; version = @($output | Select-Object -First $lineCount | ForEach-Object ToString) }
    } else { $report[$tool] = $null }
}
New-Item -ItemType Directory -Path 'Saved' -Force | Out-Null
$report | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath 'Saved\environment.json' -Encoding UTF8
$report | ConvertTo-Json -Depth 5 | Write-Host
if ($engine) { Save-Engine $engine }
if (-not $engine) { Write-Warning 'UE5 was not found. Install separately (large download), then pass -EngineRoot or set UE_ROOT. Simulation still works.' }
if (-not $compiler) { Write-Warning 'Install VS2022 Desktop development with C++ and the Unreal-supported MSVC toolset. No large dependency is installed automatically.' }
if (-not $openxr) { Write-Warning 'No active OpenXR runtime. Install/configure Meta PC runtime for Rift hardware testing. Desktop preview still works.' }
Write-Host 'Next: Scripts\test.ps1, Scripts\build.ps1, Scripts\run.ps1'
