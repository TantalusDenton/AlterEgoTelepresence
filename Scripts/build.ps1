param([string]$EngineRoot, [switch]$CaptureOnly, [switch]$Package)
. (Join-Path $PSScriptRoot 'common.ps1')
Set-Location -LiteralPath $RepoRoot
$python = Get-Python
Invoke-Checked $python @('-m', 'compileall', '-q', 'CaptureService', 'Tests')
Write-Host 'Python capture modules validated (no native build needed; WGC uses its official prebuilt wheel).'
if ($CaptureOnly) { return }
$engine = Find-Unreal $EngineRoot
if (-not $engine) { throw 'UE5 is unavailable. Capture validation passed. Install UE5, then use -EngineRoot <UE folder>.' }
Save-Engine $engine
$project = Join-Path $RepoRoot 'Unreal\AlterEgoDrone\AlterEgoDrone.uproject'
$ubt = Join-Path $engine 'Engine\Binaries\DotNET\UnrealBuildTool\UnrealBuildTool.exe'
Invoke-Checked $ubt @('-projectfiles', "-project=$project", '-game', '-engine', '-progress')
$build = Join-Path $engine 'Engine\Build\BatchFiles\Build.bat'
Invoke-Checked $build @('AlterEgoDroneEditor', 'Win64', 'Development', "-Project=$project", '-WaitMutex')
Invoke-Checked $build @('AlterEgoDrone', 'Win64', 'Development', "-Project=$project", '-WaitMutex')
if ($Package) {
    $uat = Join-Path $engine 'Engine\Build\BatchFiles\RunUAT.bat'
    Invoke-Checked $uat @('BuildCookRun', "-project=$project", '-noP4', '-platform=Win64', '-clientconfig=Development', '-build', '-cook', '-stage', '-pak', '-archive', "-archivedirectory=$(Join-Path $RepoRoot 'Artifacts')")
}
