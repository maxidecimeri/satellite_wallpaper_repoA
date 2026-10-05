@echo off
rem Registers the four scheduled tasks against THIS checkout. Re-run after moving the repo.
call "%~dp0env.bat"
echo Registering tasks for %REPO%
schtasks /Create /F /TN "SatWallpaper Cycle" /TR "\"%REPO%\tools\run_satellite_cycle.bat\"" /SC HOURLY /MO 1 /IT
schtasks /Create /F /TN "SatWallpaper Display Tick" /TR "\"%REPO%\tools\run_display_tick.bat\"" /SC MINUTE /MO 5 /IT
schtasks /Create /F /TN "SatWallpaper Statics" /TR "\"%REPO%\tools\run_statics.bat\"" /SC MINUTE /MO 20 /IT
schtasks /Create /F /TN "SatWallpaper Ingest" /TR "\"%REPO%\tools\run_ingest.bat\"" /SC MINUTE /MO 15 /IT
echo.
schtasks /Query /FO TABLE /TN "SatWallpaper Cycle" /TN "SatWallpaper Display Tick" 2>nul
