$ErrorActionPreference = 'Stop'
$script:RepoRoot = Split-Path $PSScriptRoot -Parent

function Get-Python {
    $venvPython = Join-Path $script:RepoRoot '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venvPython) { return $venvPython }
    $command = Get-Command python -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    throw 'Python 3.11+ is required. Install Python from python.org, including Tcl/Tk.'
}

function Find-Unreal([string]$EngineRoot) {
    $candidates = @($EngineRoot, $env:UE_ROOT)
    foreach ($base in @('C:\Program Files\Epic Games', 'D:\Epic Games', 'D:\Program Files\Epic Games')) {
        if (Test-Path -LiteralPath $base) {
            $candidates += @(Get-ChildItem -LiteralPath $base -Directory -Filter 'UE_5.*' | Sort-Object Name -Descending | ForEach-Object FullName)
        }
    }
    foreach ($reg in @('HKLM:\SOFTWARE\EpicGames\Unreal Engine\*')) {
        $candidates += @(Get-ItemProperty -Path $reg -ErrorAction SilentlyContinue | ForEach-Object InstalledDirectory)
    }
    $custom = Get-ItemProperty 'HKCU:\Software\Epic Games\Unreal Engine\Builds' -ErrorAction SilentlyContinue
    if ($custom) { $candidates += @($custom.PSObject.Properties | Where-Object Name -NotLike 'PS*' | ForEach-Object Value) }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath (Join-Path $candidate 'Engine\Binaries\Win64\UnrealEditor.exe'))) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    return $null
}

function Save-Engine([string]$EngineRoot) {
    New-Item -ItemType Directory -Path (Join-Path $script:RepoRoot 'Saved') -Force | Out-Null
    @{ root = $EngineRoot } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $script:RepoRoot 'Saved\engine.json') -Encoding UTF8
}

function Invoke-Checked([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable failed with exit code $LASTEXITCODE" }
}

# WinGet may update user PATH after this desktop app started. Add newly installed
# entries without discarding transient toolchain paths already in this process.
function Refresh-ToolPath {
    $entries = @($env:PATH -split ';')
    foreach ($scope in @('Machine', 'User')) {
        foreach ($entry in ([Environment]::GetEnvironmentVariable('Path', $scope) -split ';')) {
            if ($entry -and $entries -notcontains $entry) { $entries += $entry }
        }
    }
    $env:PATH = $entries -join ';'
}
Refresh-ToolPath
