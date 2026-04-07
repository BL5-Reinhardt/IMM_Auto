@echo off
:: ============================================================================
:: check_update.bat — Quick-launch: check for Icarus game data updates
:: Pass /force as a CLI argument to force re-extraction:
::     check_update.bat /force
:: ============================================================================
cd /d "%~dp0"
title IMM — Check Data Update

echo ============================================================
echo  CHECKING ICARUS DATA UPDATE
echo ============================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found on PATH.
    pause
    exit /b 1
)

set FORCE_FLAG=
if /i "%~1"=="/force" set FORCE_FLAG=--force
if /i "%~1"=="--force" set FORCE_FLAG=--force

python icarus_auto.py check-update %FORCE_FLAG%
set RC=%errorlevel%

echo.
if %RC%==0 (
    echo [OK] Update check complete.
) else (
    echo [ERROR] Update check failed ^(exit code %RC%^). Check output above.
)
echo.
pause
exit /b %RC%
