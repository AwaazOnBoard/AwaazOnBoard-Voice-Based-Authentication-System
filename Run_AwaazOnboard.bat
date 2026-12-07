@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title AwaazOnboard launcher
chcp 65001 >nul

rem ==================================================================
rem  AwaazOnboard: one click setup and start of the full local demo
rem    PostgreSQL 15 (Docker)            localhost:5432
rem    Awaaz identity provider (FastAPI) http://localhost:8000
rem    FinSecure bank API (FastAPI)      http://localhost:8001
rem    Awaaz admin console (Next.js)     http://localhost:3000
rem    FinSecure bank UI (Next.js)       http://localhost:3001
rem
rem  Double-click to start. On the first run, and whenever
rem  requirements.txt or package-lock.json change, it installs what
rem  is missing. Press any key in this window to stop the services.
rem  Needs: Python 3.11, Node.js 20+, Docker Desktop (started automatically), ffmpeg on PATH.
rem ==================================================================

set "ROOT=%~dp0"
set "VENV=%ROOT%backend\venv"
set "PY=%VENV%\Scripts\python.exe"
set "DATABASE_URL=postgresql://admin:secret@localhost:5432/awaazonboard"
set "AWAAZ_API_INTERNAL_URL=http://127.0.0.1:8000"
set "AWAAZ_API_URL=http://127.0.0.1:8000"
rem Python logs contain emoji; without UTF-8 a Windows console crashes on them.
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONUNBUFFERED=1"

echo.
echo  AwaazOnboard demo launcher
echo  ==========================
echo.

rem ---- 1. Tools ------------------------------------------------------
where npm >nul 2>&1
if errorlevel 1 (
  echo  [X] Node.js is not installed or npm is not on PATH. Install Node.js 20 or newer.
  goto :fail
)
where ffmpeg >nul 2>&1
if errorlevel 1 echo  [!] ffmpeg is not on PATH. Audio decoding will fail until it is installed.
docker info >nul 2>&1
if not errorlevel 1 goto :docker_ok
set "DOCKER_EXE=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if not exist "%DOCKER_EXE%" (
  echo  [X] Docker Desktop is not installed or not running.
  goto :fail
)
echo  Starting Docker Desktop, this can take a minute...
start "" "%DOCKER_EXE%"
set /a n=0
:wait_docker
timeout /t 3 /nobreak >nul
docker info >nul 2>&1
if not errorlevel 1 goto :docker_ok
set /a n+=1
if !n! geq 60 (
  echo  [X] Docker Desktop did not start within 3 minutes. Start it by hand, then run this file again.
  goto :fail
)
goto :wait_docker
:docker_ok

rem ---- 2. Python environment and requirements ----------------------
echo  [1/6] Python environment
if not exist "%PY%" (
  call :find_python
  if not defined BASEPY (
    echo  [X] Python 3.11 was not found. Install Python 3.11 and run this file again.
    goto :fail
  )
  echo        creating backend\venv with !BASEPY! ...
  !BASEPY! -m venv "%VENV%"
  if not exist "%PY%" (
    echo  [X] Could not create backend\venv.
    goto :fail
  )
)
"%PY%" -c "import torch" >nul 2>&1
if errorlevel 1 (
  echo        installing PyTorch 2.1 CPU, first run only, this takes a while...
  "%PY%" -m pip install --upgrade pip >nul
  "%PY%" -m pip install torch==2.1.0+cpu torchaudio==2.1.0+cpu --extra-index-url https://download.pytorch.org/whl/cpu
  if errorlevel 1 goto :pip_fail
)
call :sync_pip "%ROOT%backend\requirements.txt" "%VENV%\.awaaz_backend_requirements.txt"
if errorlevel 1 goto :pip_fail
call :sync_pip "%ROOT%bank-backend\requirements.txt" "%VENV%\.awaaz_bank_requirements.txt"
if errorlevel 1 goto :pip_fail
echo        Python packages up to date

rem ---- 3. Frontend packages -----------------------------------------
echo  [2/6] Frontend packages
call :sync_npm frontend
if errorlevel 1 goto :fail
call :sync_npm bank-frontend
if errorlevel 1 goto :fail
echo        Node packages up to date

rem ---- 4. Files that are not in git ---------------------------------
echo  [3/6] Model files and settings
if not exist "%ROOT%backend\models\best_urdu_triplet_ecapa.pth" echo  [!] backend\models\best_urdu_triplet_ecapa.pth is missing: the API falls back to the English base model.
if not exist "%ROOT%backend\models\deepfake_xlsr_sls_ft2.pt" echo  [i] backend\models\deepfake_xlsr_sls_ft2.pt is not present: the deepfake detector switches itself off.
if not exist "%ROOT%backend\data\audio_digits\0.wav" echo  [!] backend\data\audio_digits is missing: the spoken digit prompts will not play.
set "HFOK=0"
if exist "%ROOT%backend\.env" (
  findstr /R /C:"^HF_TOKEN=hf_" "%ROOT%backend\.env" >nul 2>&1 && set "HFOK=1"
)
if "!HFOK!"=="0" echo  [!] backend\.env has no HF_TOKEN line: the speaker check models may not load on a fresh machine.

rem ---- 5. PostgreSQL --------------------------------------------------
echo  [4/6] PostgreSQL
set "PG_NAME="
for %%n in (awaaz-pg awaaz-postgres) do (
  if not defined PG_NAME (
    docker inspect %%n >nul 2>&1 && set "PG_NAME=%%n"
  )
)
if not defined PG_NAME (
  for /f "tokens=1,2" %%a in ('docker ps -a --format "{{.Names}} {{.Image}}"') do (
    if not defined PG_NAME (
      echo %%b | findstr /B /I "postgres" >nul && set "PG_NAME=%%a"
    )
  )
)
netstat -ano | findstr /R /C:":5432 .*LISTENING" >nul
if not errorlevel 1 (
  echo        something already listens on port 5432, using it
) else (
  if defined PG_NAME (
    docker start !PG_NAME! >nul
  ) else (
    set "PG_NAME=awaaz-postgres"
    echo        creating container awaaz-postgres, first run only...
    docker run -d --name awaaz-postgres -e POSTGRES_USER=admin -e POSTGRES_PASSWORD=secret -e POSTGRES_DB=awaazonboard -p 5432:5432 -v awaaz_pgdata:/var/lib/postgresql/data postgres:15 >nul
  )
  if errorlevel 1 (
    echo  [X] Could not start PostgreSQL.
    goto :fail
  )
)
set /a n=0
:wait_pg
"%PY%" -c "import sqlalchemy as s; s.create_engine(r'%DATABASE_URL%').connect().close()" >nul 2>&1
if not errorlevel 1 goto :pg_ready
set /a n+=1
if !n! geq 45 (
  echo  [X] PostgreSQL is not accepting connections on localhost:5432.
  goto :fail
)
timeout /t 2 /nobreak >nul
goto :wait_pg
:pg_ready
echo        ready on localhost:5432

rem ---- 6. Services -----------------------------------------------------
echo  [5/6] Starting services
set "CMD_AWAAZ="%PY%" -m uvicorn main:app --host 127.0.0.1 --port 8000"
set "CMD_BANK="%PY%" -m uvicorn bank_main:app --host 127.0.0.1 --port 8001"
set "CMD_CONSOLE=npm run dev -- -p 3000"
set "CMD_BANKUI=npm run dev -- -p 3001"
call :launch 8000 "Awaaz backend - port 8000" "%ROOT%backend"       CMD_AWAAZ   "Awaaz identity provider"
call :launch 3000 "Admin console - port 3000" "%ROOT%frontend"      CMD_CONSOLE "Awaaz admin console"
call :launch 3001 "Bank UI - port 3001"       "%ROOT%bank-frontend" CMD_BANKUI  "FinSecure bank UI"

echo.
echo  Waiting for the identity provider to load its models.
echo  One to three minutes; the very first run downloads Whisper and takes longer.
set /a n=0
:wait_api
curl -s -o nul -w "%%{http_code}" http://127.0.0.1:8000/health 2>nul | findstr "200" >nul
if not errorlevel 1 goto :api_ready
set /a n+=1
if !n! geq 180 (
  echo  [!] The identity provider has not answered after 15 minutes.
  echo      Check the "Awaaz backend - port 8000" window for errors.
  goto :running
)
timeout /t 5 /nobreak >nul
goto :wait_api
:api_ready
echo        identity provider is up
rem The bank API loads Whisper too, so it starts after the identity provider to spread the memory load.
call :launch 8001 "Bank backend - port 8001"  "%ROOT%bank-backend"  CMD_BANK    "FinSecure bank API"

rem ---- Database connection check -------------------------------------
echo  [6/6] Checking the database connection
set "PGCONN=0"
"%PY%" -c "import sqlalchemy as s; c=s.create_engine(r'%DATABASE_URL%').connect(); print(c.execute(s.text('select count(*)-1 from pg_stat_activity where datname=current_database()')).scalar()); c.close()" > "%TEMP%\awaaz_pgconn.txt" 2>nul
if exist "%TEMP%\awaaz_pgconn.txt" set /p PGCONN=<"%TEMP%\awaaz_pgconn.txt"
if "!PGCONN!"=="" set "PGCONN=0"
echo.
if !PGCONN! gtr 0 (
  echo  [OK] Identity provider is connected to PostgreSQL: !PGCONN! open connections.
) else (
  echo  [!] The identity provider is NOT connected to PostgreSQL.
  echo      It has fallen back to a temporary in-memory database; enrolments will be lost on exit.
)

:running
start "" http://localhost:3001
start "" http://localhost:3000
echo.
echo  ------------------------------------------------------------
echo   FinSecure bank UI    http://localhost:3001
echo   Awaaz admin console  http://localhost:3000
echo   Awaaz API docs       http://localhost:8000/docs
echo  ------------------------------------------------------------
echo.
echo  Leave this window open during the demo.
echo  Press any key here to stop all services.
pause >nul

echo  Stopping services...
for %%p in (8000 8001 3000 3001) do call :kill_port %%p
for %%t in ("Awaaz backend - port 8000" "Bank backend - port 8001" "Admin console - port 3000" "Bank UI - port 3001") do taskkill /FI "WINDOWTITLE eq %%~t*" /T /F >nul 2>&1
echo  Stopped. PostgreSQL keeps running in Docker, so enrolments are kept.
timeout /t 3 /nobreak >nul
exit /b 0

rem ==================================================================
:find_python
set "BASEPY="
py -3.11 -c "import sys" >nul 2>&1 && set "BASEPY=py -3.11"
if defined BASEPY exit /b 0
python -c "import sys; raise SystemExit(0 if sys.version_info[:2]==(3,11) else 1)" >nul 2>&1 && set "BASEPY=python"
exit /b 0

:sync_pip
rem %1 requirements file, %2 copy of the last installed version
fc /b "%~1" "%~2" >nul 2>&1
if not errorlevel 1 exit /b 0
echo        installing %~nx1 from %~dp1 ...
"%PY%" -m pip install -r "%~1"
if errorlevel 1 exit /b 1
copy /y "%~1" "%~2" >nul
exit /b 0

:sync_npm
rem %1 folder name
if exist "%ROOT%%~1\node_modules" (
  fc /b "%ROOT%%~1\package-lock.json" "%ROOT%%~1\node_modules\.awaaz_lock" >nul 2>&1
  if not errorlevel 1 exit /b 0
)
echo        installing npm packages in %~1 ...
pushd "%ROOT%%~1"
rem npm ci installs exactly what package-lock.json lists and never rewrites it.
call npm ci
if errorlevel 1 call npm install
set "NPMERR=!errorlevel!"
popd
if not "!NPMERR!"=="0" (
  echo  [X] npm install failed in %~1.
  exit /b 1
)
copy /y "%ROOT%%~1\package-lock.json" "%ROOT%%~1\node_modules\.awaaz_lock" >nul
exit /b 0

:launch
rem %1 port, %2 window title, %3 folder, %4 variable holding the command, %5 label
netstat -ano | findstr /R /C:":%~1 .*LISTENING" >nul
if not errorlevel 1 (
  echo        %~5: already running on port %~1, left as is
  exit /b 0
)
echo        %~5: starting on port %~1
start "%~2" /D "%~3" cmd /k "!%~4!"
exit /b 0

:kill_port
for /f "tokens=5" %%i in ('netstat -ano ^| findstr /R /C:":%~1 .*LISTENING"') do taskkill /PID %%i /T /F >nul 2>&1
exit /b 0

:pip_fail
echo  [X] Installing Python packages failed. Check your internet connection and the messages above.
goto :fail

:fail
echo.
echo  The demo was not started. Press any key to close.
pause >nul
exit /b 1
