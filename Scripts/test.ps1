param([switch]$Native, [switch]$UI, [switch]$WGC)
. (Join-Path $PSScriptRoot 'common.ps1')
Set-Location -LiteralPath $RepoRoot
$python = Get-Python
Invoke-Checked $python @('-m', 'unittest', 'discover', '-s', 'Tests', '-v')
if ($Native) { Invoke-Checked $python @('Tests\native_smoke.py') }
if ($UI) { Invoke-Checked $python @('Tests\ui_smoke.py') }
if ($WGC) { Invoke-Checked $python @('Tests\wgc_smoke.py') }
# AlterEgo Station backend (simulated hardware; never touches real devices).
Push-Location (Join-Path $RepoRoot 'StationService')
try { Invoke-Checked $python @('-m', 'pytest', '-q', 'tests') } finally { Pop-Location }
# Station camera host (simulated sources; never opens a camera).
Push-Location (Join-Path $RepoRoot 'StationCamera')
try { Invoke-Checked $python @('-m', 'pytest', '-q', 'tests') } finally { Pop-Location }
