@echo off
rem Registers the four scheduled tasks against THIS checkout. Re-run after moving the repo.
call "%~dp0env.bat"
rem Each task runs its .bat through conhost --headless so no console window opens or takes focus; child processes
rem (ffmpeg, git, python) inherit the hidden console. Note: conhost does not pass the .bat's exit code to Task Scheduler.
echo Registering tasks for %REPO%
set "HL=%SystemRoot%\System32\conhost.exe --headless cmd.exe /d /c"
schtasks /Create /F /TN "SatWallpaper Cycle" /TR "%HL% \"\"%REPO%\tools\run_satellite_cycle.bat\"\"" /SC HOURLY /MO 1 /IT
schtasks /Create /F /TN "SatWallpaper Display Tick" /TR "%HL% \"\"%REPO%\tools\run_display_tick.bat\"\"" /SC MINUTE /MO 5 /IT
schtasks /Create /F /TN "SatWallpaper Statics" /TR "%HL% \"\"%REPO%\tools\run_statics.bat\"\"" /SC MINUTE /MO 20 /IT
schtasks /Create /F /TN "SatWallpaper Ingest" /TR "%HL% \"\"%REPO%\tools\run_ingest.bat\"\"" /SC MINUTE /MO 15 /IT
echo.
schtasks /Query /FO TABLE /TN "SatWallpaper Cycle" /TN "SatWallpaper Display Tick" 2>nul
