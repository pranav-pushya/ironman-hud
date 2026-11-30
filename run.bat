@echo off
REM dev/creator=tubakhxn
setlocal
cd /d "%~dp0"
title Holographic Hand Tracking HUD
set "PYEXE="
for %%V in (3.12 3.11 3.10) do (
  if not defined PYEXE (
    py -%%V -c "import sys" >nul 2>&1 && set "PYEXE=py -%%V"
  )
)
if not defined PYEXE (
  python -c "import sys; sys.exit(0 if (3,9)<=sys.version_info[:2]<=(3,12) else 1)" >nul 2>&1 && set "PYEXE=python"
)
if not defined PYEXE (
  echo [ERROR] Python 3.10-3.12 not found. Install it from https://www.python.org/downloads/
  echo         Tick "Add python.exe to PATH". MediaPipe has no wheels for 3.13+.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PYEXE% -m venv .venv
  if errorlevel 1 ( echo [ERROR] venv creation failed & pause & exit /b 1 )
)
call ".venv\Scripts\activate.bat"
fc /b requirements.txt ".venv\installed-requirements.txt" >nul 2>&1
if errorlevel 1 (
  echo Installing dependencies for the first run; this may take a few minutes...
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
  if errorlevel 1 ( echo [ERROR] Dependency install failed. Check internet connection. & pause & exit /b 1 )
  copy /y requirements.txt ".venv\installed-requirements.txt" >nul
)
python -B main.py %*
if errorlevel 1 pause
