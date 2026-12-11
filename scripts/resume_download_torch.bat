@echo off
cd /d "%~dp0\.."
if not exist external\wheelhouse mkdir external\wheelhouse
curl.exe -L --retry 100 --retry-delay 5 -C - ^
  -o external\wheelhouse\torch-2.0.1+cu118-cp310-cp310-win_amd64.whl ^
  https://download.pytorch.org/whl/cu118/torch-2.0.1%%2Bcu118-cp310-cp310-win_amd64.whl

external\MuseTalk\.venv\Scripts\python.exe -m pip install ^
  external\wheelhouse\torch-2.0.1+cu118-cp310-cp310-win_amd64.whl ^
  torchvision==0.15.2 torchaudio==2.0.2 ^
  --index-url https://download.pytorch.org/whl/cu118
