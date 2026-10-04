@echo off
rem Machine-independent bootstrap: every tools\*.bat calls this first.
set PYTHONIOENCODING=utf-8
for %%I in ("%~dp0..") do set REPO=%%~fI
cd /d "%REPO%"
if not exist logs mkdir logs
set PY=%REPO%\satellite_wallpaperA\Scripts\python.exe
if not exist "%PY%" set PY=python
"%PY%" -c "from config.config_loader import WALLPAPER_ENGINE_EXE as e; print(e)" > "%TEMP%\satwp_we.txt" 2>nul
set /p WE=<"%TEMP%\satwp_we.txt"
del "%TEMP%\satwp_we.txt" 2>nul
