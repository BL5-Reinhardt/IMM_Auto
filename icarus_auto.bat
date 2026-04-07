@echo off
setlocal EnableDelayedExpansion

:: ============================================================================
:: icarus_auto.bat — Icarus Automation Companion  |  Main Menu Launcher
:: ============================================================================
:: Wraps every icarus_auto.py command in an interactive numbered menu.
:: Run from the folder where icarus_auto.py lives, or double-click in Explorer.
:: ============================================================================

title Icarus Automation Companion

:: ---------------------------------------------------------------------------
:: 1.  Locate Python
:: ---------------------------------------------------------------------------
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python was not found on PATH.
    echo         Install Python 3.9+ from https://www.python.org/downloads/
    echo         and make sure "Add Python to PATH" is checked during setup.
    pause
    exit /b 1
)

:: ---------------------------------------------------------------------------
:: 2.  Ensure we are in the script's own directory so relative paths work
:: ---------------------------------------------------------------------------
cd /d "%~dp0"

:: ---------------------------------------------------------------------------
:: 3.  First-run: copy example config if icarus_auto.ini does not exist
:: ---------------------------------------------------------------------------
if not exist icarus_auto.ini (
    if exist icarus_auto.ini.example (
        echo [SETUP] icarus_auto.ini not found.
        echo         Copying icarus_auto.ini.example to icarus_auto.ini ...
        copy /y icarus_auto.ini.example icarus_auto.ini >nul
        echo [SETUP] Done.  Edit icarus_auto.ini before first use^^^!
        echo.
        pause
    ) else (
        echo [WARNING] icarus_auto.ini not found and no example file present.
        echo           Some commands may fail until the config is created.
        echo.
    )
)

:: ---------------------------------------------------------------------------
:: 4.  Main menu loop
:: ---------------------------------------------------------------------------
:MENU
cls
echo.
echo  ============================================================
echo   ICARUS AUTOMATION COMPANION
echo  ============================================================
echo.
echo   1.  List mods          (list-mods)
echo   2.  Download mod       (download)
echo   3.  Merge mods         (merge)
echo   4.  Parse EXMOD file   (parse)
echo   5.  Diff EXMOD files   (diff)
echo   6.  Validate EXMOD     (validate)
echo   7.  Check data update  (check-update)
echo   8.  NexusMods fetch    (nexus)
echo   9.  Force data update  (check-update --force)
echo.
echo   C.  Edit config        (icarus_auto.ini)
echo   L.  View last log      (last command output saved to run.log)
echo   Q.  Quit
echo.
set /p CHOICE="  Select option: "

if /i "%CHOICE%"=="1" goto LIST_MODS
if /i "%CHOICE%"=="2" goto DOWNLOAD
if /i "%CHOICE%"=="3" goto MERGE
if /i "%CHOICE%"=="4" goto PARSE
if /i "%CHOICE%"=="5" goto DIFF
if /i "%CHOICE%"=="6" goto VALIDATE
if /i "%CHOICE%"=="7" goto CHECK_UPDATE
if /i "%CHOICE%"=="8" goto NEXUS
if /i "%CHOICE%"=="9" goto FORCE_UPDATE
if /i "%CHOICE%"=="C" goto EDIT_CONFIG
if /i "%CHOICE%"=="L" goto VIEW_LOG
if /i "%CHOICE%"=="Q" goto END

echo  [!] Invalid choice — try again.
timeout /t 1 >nul
goto MENU

:: ---------------------------------------------------------------------------
:: 1 — List mods
:: ---------------------------------------------------------------------------
:LIST_MODS
cls
echo  ============================================================
echo   LIST MODS
echo  ============================================================
echo.
echo  Filter options (press Enter to skip each one):
set /p NM="  Name filter   : "
set /p AU="  Author filter : "
set /p KW="  Keyword       : "

set ARGS=
if not "%NM%"=="" set ARGS=%ARGS% --name "%NM%"
if not "%AU%"=="" set ARGS=%ARGS% --author "%AU%"
if not "%KW%"=="" set ARGS=%ARGS% --keyword "%KW%"

echo.
python icarus_auto.py list-mods %ARGS% 2>&1 | tee run.log
echo.
pause
goto MENU

:: ---------------------------------------------------------------------------
:: 2 — Download mod
:: ---------------------------------------------------------------------------
:DOWNLOAD
cls
echo  ============================================================
echo   DOWNLOAD MOD
echo  ============================================================
echo.
set /p NM="  Name filter (or leave blank for keyword): "
set /p KW="  Keyword                                  : "
set /p DEST="  Destination folder  [downloads]          : "
if "%DEST%"=="" set DEST=downloads

set ARGS=--dest "%DEST%"
if not "%NM%"=="" set ARGS=%ARGS% --name "%NM%"
if not "%KW%"=="" set ARGS=%ARGS% --keyword "%KW%"

set /p OW="  Overwrite existing files? (y/N): "
if /i "%OW%"=="y" set ARGS=%ARGS% --overwrite

echo.
python icarus_auto.py download %ARGS% 2>&1 | tee run.log
echo.
pause
goto MENU

:: ---------------------------------------------------------------------------
:: 3 — Merge mods
:: ---------------------------------------------------------------------------
:MERGE
cls
echo  ============================================================
echo   MERGE MODS  →  IMM_Merged_Mod_P.pak
echo  ============================================================
echo.
echo  Press Enter to use LastMergedMods.txt from imm_folder,
echo  or type explicit mod folder paths separated by spaces.
echo.
set /p MODS="  Mod paths (blank = use LastMergedMods.txt): "

set ARGS=
if not "%MODS%"=="" set ARGS=--mods %MODS%

echo.
python icarus_auto.py merge %ARGS% 2>&1 | tee run.log
echo.
pause
goto MENU

:: ---------------------------------------------------------------------------
:: 4 — Parse EXMOD / EXMODZ
:: ---------------------------------------------------------------------------
:PARSE
cls
echo  ============================================================
echo   PARSE EXMOD / EXMODZ
echo  ============================================================
echo.
set /p FILE="  Path to .exmod or .exmodz file: "
if "%FILE%"=="" (
    echo  [!] No file specified.
    pause
    goto MENU
)

set /p FULL="  Output full JSON? (y/N): "
set ARGS=
if /i "%FULL%"=="y" set ARGS=--json

echo.
python icarus_auto.py parse "%FILE%" %ARGS% 2>&1 | tee run.log
echo.
pause
goto MENU

:: ---------------------------------------------------------------------------
:: 5 — Diff two EXMOD / EXMODZ files
:: ---------------------------------------------------------------------------
:DIFF
cls
echo  ============================================================
echo   DIFF EXMOD FILES
echo  ============================================================
echo.
set /p OLD="  Old (previous) file: "
set /p NEW="  New (current)  file: "
if "%OLD%"=="" (
    echo  [!] Old file path required.
    pause
    goto MENU
)
if "%NEW%"=="" (
    echo  [!] New file path required.
    pause
    goto MENU
)

set /p FULL="  Output as JSON? (y/N): "
set ARGS=
if /i "%FULL%"=="y" set ARGS=--json

echo.
python icarus_auto.py diff "%OLD%" "%NEW%" %ARGS% 2>&1 | tee run.log
echo.
pause
goto MENU

:: ---------------------------------------------------------------------------
:: 6 — Validate EXMOD against data.zip
:: ---------------------------------------------------------------------------
:VALIDATE
cls
echo  ============================================================
echo   VALIDATE EXMOD
echo  ============================================================
echo.
set /p FILE="  Path to .exmod or .exmodz file: "
set /p DZIP="  Path to data.zip   [data.zip]  : "
if "%FILE%"=="" (
    echo  [!] No file specified.
    pause
    goto MENU
)
if "%DZIP%"=="" set DZIP=data.zip

echo.
python icarus_auto.py validate "%FILE%" --data-zip "%DZIP%" 2>&1 | tee run.log
echo.
if errorlevel 2 (
    echo  [RESULT] FAIL — unknown item references found.
) else if errorlevel 1 (
    echo  [RESULT] ERROR — unexpected failure.
) else (
    echo  [RESULT] PASS — all references valid.
)
echo.
pause
goto MENU

:: ---------------------------------------------------------------------------
:: 7 — Check data update (normal)
:: ---------------------------------------------------------------------------
:CHECK_UPDATE
cls
echo  ============================================================
echo   CHECK DATA UPDATE
echo  ============================================================
echo.
python icarus_auto.py check-update 2>&1 | tee run.log
echo.
pause
goto MENU

:: ---------------------------------------------------------------------------
:: 8 — NexusMods fetch / download
:: ---------------------------------------------------------------------------
:NEXUS
cls
echo  ============================================================
echo   NEXUSMODS FILE FETCHER
echo  ============================================================
echo.
set /p MODID="  NexusMods mod ID (e.g. 49 for FGAG Mod): "
if "%MODID%"=="" (
    echo  [!] Mod ID required.
    pause
    goto MENU
)

set /p LISTONLY="  List files only, no download? (y/N): "
if /i "%LISTONLY%"=="y" (
    set /p PAT="  Pattern filter (Enter to list all): "
    set NX_ARGS=--list-only
    if not "%PAT%"=="" set NX_ARGS=!NX_ARGS! --pattern "%PAT%"
    set /p SL="  Save links to cache? (y/N): "
    if /i "!SL!"=="y" set NX_ARGS=!NX_ARGS! --save-links
) else (
    set /p PAT="  File name / glob pattern (e.g. FGAG): "
    set /p DEST="  Destination folder [downloads]       : "
    if "!DEST!"=="" set DEST=downloads
    set NX_ARGS=--dest "!DEST!"
    if not "!PAT!"=="" set NX_ARGS=!NX_ARGS! --pattern "!PAT!"
    set /p OW="  Overwrite existing files? (y/N): "
    if /i "!OW!"=="y" set NX_ARGS=!NX_ARGS! --overwrite
)

echo.
python icarus_auto.py nexus --mod-id %MODID% %NX_ARGS% 2>&1 | tee run.log
echo.
pause
goto MENU

:: ---------------------------------------------------------------------------
:: 9 — Force data update
:: ---------------------------------------------------------------------------
:FORCE_UPDATE
cls
echo  ============================================================
echo   FORCE DATA UPDATE  (re-extracts even if data is current)
echo  ============================================================
echo.
python icarus_auto.py check-update --force 2>&1 | tee run.log
echo.
pause
goto MENU

:: ---------------------------------------------------------------------------
:: C — Edit config
:: ---------------------------------------------------------------------------
:EDIT_CONFIG
if exist icarus_auto.ini (
    notepad icarus_auto.ini
) else (
    echo  [!] icarus_auto.ini not found.
    echo      Copy icarus_auto.ini.example and edit it first.
    pause
)
goto MENU

:: ---------------------------------------------------------------------------
:: L — View log
:: ---------------------------------------------------------------------------
:VIEW_LOG
if exist run.log (
    notepad run.log
) else (
    echo  [!] No run.log yet — run a command first.
    pause
)
goto MENU

:: ---------------------------------------------------------------------------
:: End
:: ---------------------------------------------------------------------------
:END
endlocal
exit /b 0
