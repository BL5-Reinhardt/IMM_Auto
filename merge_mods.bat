@echo off
:: ============================================================================
:: merge_mods.bat — Quick-launch: pack mods into IMM_Merged_Mod_P.pak
:: Uses the mod list stored in LastMergedMods.txt (same list IMM last used).
:: Double-click or call from another script — no prompts, just runs.
:: ============================================================================
cd /d "%~dp0"
title IMM — Merge Mods

echo ============================================================
echo  MERGING MODS  ^>  IMM_Merged_Mod_P.pak
echo ============================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found on PATH.
    pause
    exit /b 1
)

python icarus_auto.py merge
set RC=%errorlevel%

echo.
if %RC%==0 (
    echo [OK] Merge complete.
) else (
    echo [ERROR] Merge failed ^(exit code %RC%^). Check output above.
)
echo.
pause
exit /b %RC%
