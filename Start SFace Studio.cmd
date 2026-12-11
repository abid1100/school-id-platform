@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Project Python environment missing. & pause & exit /b 1)
".venv\Scripts\python.exe" -B -m studio_import.station
if errorlevel 1 pause
