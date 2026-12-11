@echo off
setlocal enabledelayedexpansion
setlocal
cd /d "%~dp0\..\external\MuseTalk"

if not exist ".venv" (
  py -3.10 -m venv .venv
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install torch==2.0.1 torchvision==0.15.2 torchaudio==2.0.2 --index-url https://download.pytorch.org/whl/cu118
if errorlevel 1 exit /b 1
pip install -r requirements.txt
if errorlevel 1 exit /b 1
pip install --no-cache-dir -U openmim
if errorlevel 1 exit /b 1
mim install mmengine
if errorlevel 1 exit /b 1
mim install "mmcv==2.0.1"
if errorlevel 1 exit /b 1
mim install "mmdet==3.1.0"
if errorlevel 1 exit /b 1
mim install "mmpose==1.1.0"
if errorlevel 1 exit /b 1

echo.
echo MuseTalk Python:
echo %cd%\.venv\Scripts\python.exe
echo.
echo Next: run download_weights.bat in external\MuseTalk if models are not present.
