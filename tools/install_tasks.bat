@echo off
rem Registers the scheduled tasks (four pipeline tasks + the ambient logon task) against THIS checkout. Re-run after moving the repo.
call "%~dp0env.bat"
rem Each task runs its .bat through conhost --headless so no console window opens or takes focus; child processes
rem (ffmpeg, git, python) inherit the hidden console. Note: conhost does not pass the .bat's exit code to Task Scheduler.
echo Registering tasks for %REPO%
set "HL=%SystemRoot%\System32\conhost.exe --headless cmd.exe /d /c"
schtasks /Create /F /TN "SatWallpaper Cycle" /TR "%HL% \"\"%REPO%\tools\run_satellite_cycle.bat\"\"" /SC HOURLY /MO 1 /IT
schtasks /Create /F /TN "SatWallpaper Display Tick" /TR "%HL% \"\"%REPO%\tools\run_display_tick.bat\"\"" /SC MINUTE /MO 5 /IT
rem Statics run inside the hourly cycle, before the frames are drawn, so the
rem satellite frame legend matches what is actually on the other monitors.
rem A separate faster task would change the photographs behind the legend.
schtasks /Delete /F /TN "SatWallpaper Statics" >nul 2>&1
schtasks /Create /F /TN "SatWallpaper Ingest" /TR "%HL% \"\"%REPO%\tools\run_ingest.bat\"\"" /SC MINUTE /MO 15 /IT
rem Ambient viewing layer: logon task with settings schtasks cannot express (no time limit, watchdog repeat).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_ambient.ps1"
echo.
schtasks /Query /FO TABLE /TN "SatWallpaper Cycle" /TN "SatWallpaper Display Tick" 2>nul
