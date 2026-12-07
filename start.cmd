@echo off
setlocal
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
  echo Create the Python environment and install requirements as described in README.md.
  exit /b 1
)
echo ELENQ is starting at http://127.0.0.1:8080 unless ELENQ_LISTEN overrides it.
"venv\Scripts\python.exe" serve.py
endlocal
