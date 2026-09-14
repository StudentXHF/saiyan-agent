@echo off
setlocal
title SaiYan Agent
cd /d "%~dp0"

set "VENV_PY=.venv\Scripts\python.exe"

if not exist "%VENV_PY%" (
  echo [1/4] Creating virtual environment...
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 -m venv .venv
  ) else (
    python -m venv .venv
  )
  if errorlevel 1 goto :python_error
) else (
  echo [1/4] Existing virtual environment found.
)

"%VENV_PY%" -c "import json,urllib.request; data=json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=2)); raise SystemExit(0 if data.get('ok') else 1)" >nul 2>nul
if not errorlevel 1 (
  echo [2/4] SaiYan Agent is already running at http://127.0.0.1:8000
  if /I not "%SAIYAN_NO_BROWSER%"=="1" start "" "http://127.0.0.1:8000"
  exit /b 0
)

echo [2/4] Checking dependencies...
"%VENV_PY%" -c "import fastapi, uvicorn, httpx, pydantic, dotenv, multipart, bs4, pypdf" >nul 2>nul
if errorlevel 1 (
  echo [3/4] Missing dependencies detected. Installing...
  "%VENV_PY%" -m pip install -r requirements.txt
  if errorlevel 1 goto :dependency_error
) else (
  echo [3/4] Dependencies are ready. Skipping installation.
)

if not exist ".env" (
  echo [NOTE] .env not found. Offline demo still works. For real mode, copy .env.example to .env and fill API values.
)

echo [4/4] Starting SaiYan Agent at http://127.0.0.1:8000
echo Keep this window open while using the application.
if /I not "%SAIYAN_NO_BROWSER%"=="1" start "" "http://127.0.0.1:8000"
"%VENV_PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 goto :server_error

echo.
echo SaiYan Agent has stopped.
pause
exit /b 0

:python_error
echo.
echo Startup failed: Python 3.11 or newer was not found, or the virtual environment could not be created.
goto :error_end

:dependency_error
echo.
echo Startup failed while installing dependencies. Check the pip error above and your network connection.
goto :error_end

:server_error
echo.
echo Server failed to start. Port 8000 may already be in use; check the error above.

:error_end
pause
exit /b 1
