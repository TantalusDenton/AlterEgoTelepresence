param([ValidateSet('synthetic', 'mp4', 'android')][string]$Source = 'synthetic', [string]$MP4, [switch]$Headless, [double]$Duration = 0)
. (Join-Path $PSScriptRoot 'common.ps1')
Set-Location -LiteralPath $RepoRoot
$runArgs = @('-m', 'CaptureService', '--source', $Source)
if ($MP4) { $runArgs += @('--mp4', $MP4) }
if ($Headless) { $runArgs += '--headless' }
if ($Duration -gt 0) { $runArgs += @('--duration', [string]$Duration) }
Invoke-Checked (Get-Python) $runArgs
