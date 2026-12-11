@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Install the project environment first. See LOCAL_DEMO.md.
  exit /b 1
)
.venv\Scripts\python.exe manage.py migrate || exit /b 1
.venv\Scripts\python.exe manage.py seed_demo || exit /b 1
echo Open http://127.0.0.1:8000/ . Press Ctrl+C to stop.
.venv\Scripts\python.exe manage.py runserver --insecure --noreload 127.0.0.1:8000
