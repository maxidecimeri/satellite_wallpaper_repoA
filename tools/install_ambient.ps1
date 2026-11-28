# Registers the "SatWallpaper Ambient" scheduled task for the current user against THIS checkout, with ordinary
# (non-elevated) privileges, and starts it. Re-run after moving the repo. Idempotent.
#   Triggers: at logon, plus a 15-minute repeat that restarts the host if it died (a running host makes the repeat
#             a no-op: MultipleInstances=IgnoreNew, and the host's session mutex).
#   Limits:   no execution time limit (the 72-hour default would stop it), runs on battery.
# schtasks.exe cannot set those settings, hence PowerShell here while the other tasks use install_tasks.bat.
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$bat  = Join-Path $repo 'tools\run_ambient.bat'
$user = "$env:USERDOMAIN\$env:USERNAME"
$action  = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\conhost.exe" `
           -Argument "--headless cmd.exe /d /c `"`"$bat`"`"" -WorkingDirectory $repo
$logon   = New-ScheduledTaskTrigger -AtLogOn -User $user
$repeat  = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 15)
$set     = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew `
           -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$princ   = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'SatWallpaper Ambient' -Action $action -Trigger @($logon, $repeat) -Settings $set `
    -Principal $princ -Description "Satellite wallpaper ambient viewing layer ($repo)" -Force | Out-Null
Start-ScheduledTask -TaskName 'SatWallpaper Ambient'
Get-ScheduledTask -TaskName 'SatWallpaper Ambient' | Select-Object TaskName, State | Format-Table -AutoSize
