@echo off
call "%~dp0env.bat"
rem Ambient viewing host (one per logon; a second start exits at once on the session mutex). python.exe under
rem conhost --headless like the other tasks; it starts its viewer and decoders with CREATE_NO_WINDOW.
"%PY%" scripts\ambient\host.py
