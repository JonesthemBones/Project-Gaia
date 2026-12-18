@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "PORT=%~1"
if "%PORT%"=="" set "PORT=8000"
set "URL=http://127.0.0.1:%PORT%/"

set "PY_CMD="
where py >nul 2>nul
if not errorlevel 1 (
  py -3 --version >nul 2>nul
  if not errorlevel 1 set "PY_CMD=py -3"
)
if not defined PY_CMD (
  where python >nul 2>nul
  if not errorlevel 1 set "PY_CMD=python"
)
if not defined PY_CMD (
  echo Python 3 was not found. Install Python 3 and try again.
  pause
  exit /b 1
)

if not exist "App\Backend\Gaia.py" (
  echo Could not find App\Backend\Gaia.py next to this booter.
  pause
  exit /b 1
)

echo Starting Gaia AI Harness...
echo Local address: %URL%
echo.
echo A browser window will open automatically.
echo Keep the "Gaia Server" window open while using Gaia.
echo Close that window or press Ctrl+C in it to stop Gaia.
echo.

start "Gaia Server" cmd /k "%PY_CMD% App\Backend\Gaia.py --port %PORT%"

powershell -NoProfile -Command "$url = '%URL%'; for ($i = 0; $i -lt 60; $i++) { try { Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 1 | Out-Null; break } catch { Start-Sleep -Milliseconds 250 } }; Start-Process $url"

endlocal
