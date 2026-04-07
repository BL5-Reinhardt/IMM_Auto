@echo off
:: ============================================================================
:: download_nexus.bat — Quick-launch: download latest FGAG Mod from NexusMods
::
:: Usage:
::     download_nexus.bat                      <- downloads FGAG Mod (mod 49)
::     download_nexus.bat 49 "FGAG"            <- explicit mod ID + pattern
::     download_nexus.bat 49 "FGAG" list       <- list files only, no download
::
:: Requires NexusMods API key in icarus_auto.ini [nexus] section.
:: ============================================================================
cd /d "%~dp0"
title IMM — NexusMods Downloader

echo ============================================================
echo  NEXUSMODS DOWNLOADER
echo ============================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found on PATH.
    pause
    exit /b 1
)

:: Defaults: FGAG Mod
set MOD_ID=49
set PATTERN=FGAG
set LIST_ONLY=

:: Override from CLI args if provided
if not "%~1"=="" set MOD_ID=%~1
if not "%~2"=="" set PATTERN=%~2
if /i "%~3"=="list" set LIST_ONLY=--list-only

if not "%LIST_ONLY%"=="" (
    echo  Mode   : LIST ONLY
) else (
    echo  Mode   : DOWNLOAD
)
echo  Mod ID : %MOD_ID%
echo  Pattern: %PATTERN%
echo.

python icarus_auto.py nexus --mod-id %MOD_ID% --pattern "%PATTERN%" %LIST_ONLY%
set RC=%errorlevel%

echo.
if %RC%==0 (
    echo [OK] Done.
) else if %RC%==2 (
    echo [INFO] File metadata saved. Download requires NexusMods Premium,
    echo        or use the browser/NXM handler to obtain the direct link.
) else (
    echo [ERROR] Failed ^(exit code %RC%^). Check output above.
)
echo.
pause
exit /b %RC%
