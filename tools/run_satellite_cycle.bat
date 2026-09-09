@echo off
set PYTHONIOENCODING=utf-8
cd /d G:\GitHub\satellite_wallpaper_repoA
set PY=G:\GitHub\satellite_wallpaper_repoA\satellite_wallpaperA\Scripts\python.exe
echo ===== cycle start %date% %time% ===== >> logs\cycle.log
%PY% scripts\fetch\working_fetcher.py >> logs\cycle.log 2>&1
%PY% scripts\deploy\deploy-wallpaper.py >> logs\cycle.log 2>&1
%PY% scripts\render\make_mp4.py >> logs\cycle.log 2>&1
"C:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine\wallpaper64.exe" -control openWallpaper -file "G:\GitHub\satellite_wallpaper_repoA\wallpapers\GOES-19_East_752W_Full_Disk_GeoColor_CIRA.mp4" -monitor 2 >> logs\cycle.log 2>&1
%PY% scripts\wallpaper_manager.py >> logs\cycle.log 2>&1
%PY% scripts\maintenance\storage_janitor.py --apply >> logs\cycle.log 2>&1
echo ===== cycle end %date% %time% ===== >> logs\cycle.log
