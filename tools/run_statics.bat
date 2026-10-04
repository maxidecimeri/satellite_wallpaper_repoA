@echo off
call "%~dp0env.bat"
"%PY%" scripts\wallpaper_manager.py >> logs\statics.log 2>&1
