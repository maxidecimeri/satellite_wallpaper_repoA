@echo off
call "%~dp0env.bat"
set PYW=%REPO%\satellite_wallpaperA\Scripts\pythonw.exe
if not exist "%PYW%" set PYW=%PY%
"%PYW%" scripts\display\display_tick.py
