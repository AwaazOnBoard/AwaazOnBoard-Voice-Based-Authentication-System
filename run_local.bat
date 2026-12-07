@echo off
REM ============================================================================
REM  Awaaz x FinSecure - run the whole stack locally in ONE terminal.
REM
REM    run_local.bat          start everything (Ctrl+C once stops everything)
REM
REM  What it does:
REM    1. Starts the Postgres Docker container (Docker Desktop must be open).
REM    2. Starts the Awaaz backend (:8000) and waits until its models are loaded.
REM    3. Then starts the bank backend (:8001) - staggered so the two model loads
REM       don't hit RAM at the same time.
REM    4. Starts the admin console (:3000) and the bank UI (:3001).
REM  Every line is prefixed with [AWAAZ] [BANK] [CONSOLE] [BANK-UI].
REM
REM  Docker-only deployment (all 5 services in containers) is start.bat instead.
REM ============================================================================
setlocal EnableExtensions
cd /d "%~dp0"
title Awaaz x FinSecure (local)
chcp 65001 >nul

REM Optional: name of your Postgres container. Leave empty to auto-detect
REM (the first container whose image name starts with "postgres").
set "PG_CONTAINER="

REM Python prints emoji in its logs; through a shared terminal Windows would
REM otherwise use cp1252 and crash on them. Unbuffered = logs appear live.
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"

set "PY=%~dp0backend\venv\Scripts\python.exe"

echo.
echo ===================================================
echo   Awaaz x FinSecure - local stack
echo ===================================================

REM ---------- 0. Prerequisites ----------
if not exist "%PY%" (
  echo [ERROR] Backend venv not found at backend\venv. Create it first ^(see README.md, Getting started^).
  goto :fail
)
where npm >nul 2>nul || ( echo [ERROR] Node.js / npm not found on PATH. & goto :fail )
where ffmpeg >nul 2>nul || echo [WARN] ffmpeg not found on PATH - audio uploads will fail.

REM ---------- 1. Postgres (Docker) ----------
netstat -an | findstr /R /C:":5432 .*LISTENING" >nul
if %errorlevel%==0 (
  echo [OK] Postgres is already listening on port 5432.
  goto :pg_ready
)
docker info >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Docker Desktop is not running and nothing listens on port 5432.
  echo         Open Docker Desktop, wait until it says "Engine running", then run this again.
  goto :fail
)
if "%PG_CONTAINER%"=="" (
  for /f "tokens=1,2" %%a in ('docker ps -a --format "{{.Names}} {{.Image}}"') do (
    if not defined PG_CONTAINER (
      echo %%b | findstr /B /I "postgres" >nul && set "PG_CONTAINER=%%a"
    )
  )
)
if "%PG_CONTAINER%"=="" (
  echo [ERROR] No Postgres container found. Set PG_CONTAINER at the top of this file.
  goto :fail
)
echo [..] Starting Postgres container "%PG_CONTAINER%" ...
docker start "%PG_CONTAINER%" >nul || ( echo [ERROR] Could not start "%PG_CONTAINER%". & goto :fail )
set /a tries=0
:pg_wait
docker exec "%PG_CONTAINER%" pg_isready >nul 2>nul && goto :pg_up
set /a tries+=1
if %tries% geq 30 ( echo [ERROR] Postgres did not become ready in 60 s. & goto :fail )
timeout /t 2 /nobreak >nul
goto :pg_wait
:pg_up
echo [OK] Postgres is ready.
:pg_ready

REM ---------- 2. Frontend dependencies (first run only) ----------
if not exist "frontend\node_modules" ( echo [..] npm install in frontend ... & pushd frontend & call npm install & popd )
if not exist "bank-frontend\node_modules" ( echo [..] npm install in bank-frontend ... & pushd bank-frontend & call npm install & popd )

REM ---------- 3. All four services in this window ----------
echo.
echo   Awaaz API        http://localhost:8000   (models load in ~1 min)
echo   Bank API         http://localhost:8001   (starts after Awaaz is ready)
echo   Admin console    http://localhost:3000
echo   Bank UI          http://localhost:3001
echo.
echo   Press Ctrl+C once to stop everything.
echo ===================================================
echo.

call npx --yes concurrently@9.2.1 ^
  --names "AWAAZ,BANK,CONSOLE,BANK-UI" ^
  --prefix-colors "cyan,magenta,green,yellow" ^
  "cd /d backend && venv\Scripts\python.exe -m uvicorn main:app --port 8000" ^
  "npx --yes wait-on@8.0.3 --timeout 900000 http-get://127.0.0.1:8000/health && cd /d bank-backend && ..\backend\venv\Scripts\python.exe -m uvicorn bank_main:app --port 8001" ^
  "cd /d frontend && npm run dev" ^
  "cd /d bank-frontend && npm run dev -- -p 3001"

echo.
echo All services stopped. (Postgres keeps running in Docker; stop it from Docker Desktop if you want.)
endlocal
exit /b 0

:fail
echo.
pause
endlocal
exit /b 1
