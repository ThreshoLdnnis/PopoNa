@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  python -m venv .venv
  if errorlevel 1 goto failed
)
set "PYTHON=.venv\Scripts\python.exe"
"%PYTHON%" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto failed
if not exist ".env" copy /-Y ".env.example" ".env" >nul
echo Open the PopoNa address below in your browser. Press Ctrl+C to stop.
"%PYTHON%" -X utf8 -m server
if errorlevel 1 goto failed
exit /b 0

:failed
echo Check Python 3.11+, dependencies, .env settings and whether the port is in use.
pause
exit /b 1
