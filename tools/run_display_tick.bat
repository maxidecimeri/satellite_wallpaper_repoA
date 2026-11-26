@echo off
call "%~dp0env.bat"
rem python.exe (%PY%, same venv folder), not pythonw.exe: the task runs under conhost --headless, so python.exe and its
rem console children (git, ffmpeg, subprocess calls) share that hidden console; pythonw gives each child a new window.
"%PY%" scripts\display\display_tick.py
