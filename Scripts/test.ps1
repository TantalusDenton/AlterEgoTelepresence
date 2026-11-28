param([switch]$Native, [switch]$UI, [switch]$WGC)
. (Join-Path $PSScriptRoot 'common.ps1')
Set-Location -LiteralPath $RepoRoot
$python = Get-Python
Invoke-Checked $python @('-m', 'unittest', 'discover', '-s', 'Tests', '-v')
if ($Native) { Invoke-Checked $python @('Tests\native_smoke.py') }
if ($UI) { Invoke-Checked $python @('Tests\ui_smoke.py') }
if ($WGC) { Invoke-Checked $python @('Tests\wgc_smoke.py') }
