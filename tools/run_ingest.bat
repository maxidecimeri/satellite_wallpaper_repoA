@echo off
set PYTHONIOENCODING=utf-8
if not exist G:\GitHub\satellite_wallpaper_repoA\ exit /b 1
cd /d G:\GitHub\satellite_wallpaper_repoA
if not exist logs mkdir logs
G:\GitHub\satellite_wallpaper_repoA\satellite_wallpaperA\Scripts\python.exe scripts\ingest\ingest_processor.py >> logs\ingest.log 2>&1
