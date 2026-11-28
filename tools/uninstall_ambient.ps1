# Removes the ambient viewing layer from this machine: stops the host (and with it any viewer), unregisters the task,
# and deletes its runtime state. Leaves the code, the wallpaper pipeline and every other task untouched.
#   -KeepState   keep config\ambient_state.json (operator overrides) and logs
param([switch]$KeepState)
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$py = Join-Path $repo 'satellite_wallpaperA\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }
Unregister-ScheduledTask -TaskName 'SatWallpaper Ambient' -Confirm:$false -ErrorAction SilentlyContinue
& $py (Join-Path $repo 'scripts\ambient\ambient_ctl.py') quit | Out-Null
Start-Sleep -Seconds 2
# Belt and braces: anything still running from scripts\ambient (host or viewer) is stopped.
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'scripts\\ambient\\(host|viewer)\.py' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if (-not $KeepState) {
    Remove-Item (Join-Path $repo 'config\ambient_state.json'), (Join-Path $repo 'logs\ambient_status.json') `
        -ErrorAction SilentlyContinue
}
"ambient layer removed (task, processes" + $(if ($KeepState) { ")" } else { ", state)" })
