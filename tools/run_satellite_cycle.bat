@echo off
set PYTHONIOENCODING=utf-8
cd /d G:\GitHub\satellite_wallpaper_repoA
set PY=G:\GitHub\satellite_wallpaper_repoA\satellite_wallpaperA\Scripts\python.exe
echo ===== cycle start %date% %time% ===== >> logs\cycle.log
%PY% scripts\fetch\working_fetcher.py >> logs\cycle.log 2>&1
%PY% scripts\deploy\deploy-wallpaper.py >> logs\cycle.log 2>&1
%PY% scripts\render\make_mp4.py >> logs\cycle.log 2>&1
if exist config\scheduler.enabled goto after_display
set PREPARED=G:\GitHub\satellite_wallpaper_repoA\wallpapers\GOES-19_East_752W_Full_Disk_GeoColor_CIRA.mp4
if exist wallpapers\GOES-19_East_752W_Full_Disk_GeoColor_CIRA.prepared.txt set /p PREPARED=<wallpapers\GOES-19_East_752W_Full_Disk_GeoColor_CIRA.prepared.txt
echo open: %PREPARED% >> logs\cycle.log
"C:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine\wallpaper64.exe" -control openWallpaper -file "%PREPARED%" -monitor 2 >nul 2>&1
%PY% scripts\display\confirm_display.py >> logs\cycle.log 2>&1
:after_display
if exist config\program.enabled (
  echo --- program stage --- >> logs\cycle.log
  %PY% scripts\events\ingest_events.py >> logs\cycle.log 2>&1
  %PY% scripts\planner\plan_hour.py --apply >> logs\cycle.log 2>&1
  %PY% scripts\fetch\working_fetcher.py config\views_config.proposed.json >> logs\cycle.log 2>&1
  %PY% scripts\planner\prepare_program.py >> logs\cycle.log 2>&1
)
%PY% scripts\wallpaper_manager.py >> logs\cycle.log 2>&1
%PY% scripts\maintenance\storage_janitor.py --apply >> logs\cycle.log 2>&1
echo ===== cycle end %date% %time% ===== >> logs\cycle.log
