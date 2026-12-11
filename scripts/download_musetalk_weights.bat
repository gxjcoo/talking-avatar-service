@echo off
cd /d "%~dp0\..\external\MuseTalk"
call .venv\Scripts\activate.bat
download_weights.bat
