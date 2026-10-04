@echo off
call "%~dp0env.bat"
"%PY%" scripts\ingest\ingest_processor.py >> logs\ingest.log 2>&1
