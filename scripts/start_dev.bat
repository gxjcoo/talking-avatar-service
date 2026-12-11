@echo off
cd /d "%~dp0\.."
if exist "external\MuseTalk\.venv\Scripts\python.exe" (
  set "MUSETALK_PYTHON=%cd%\external\MuseTalk\.venv\Scripts\python.exe"
)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
