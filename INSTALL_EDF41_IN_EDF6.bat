@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul

title EDF 4.1 in EDF 6 - Alpha Installer (v0.3.0-alpha)

echo ========================================================================
echo   EDF 4.1 in EDF 6  ^|  v0.3.0-alpha Installer / Local Builder
echo ========================================================================
echo.
echo   WARNING: Early ALPHA release (NOT beta, NOT fully playable yet).
echo   Read KNOWN_ISSUES.md and UNTESTED.md before playing.
echo.

cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3 was not found in PATH.
    echo         Install Python 3.12 ^(x64^) and check "Add Python to PATH".
    echo         Then install dependencies: python -m pip install Pillow numpy scipy shapely texture2ddecoder ispc_texcomp
    echo.
    pause
    exit /b 1
)

python tools\installer.py %*
set "RC=%ERRORLEVEL%"

echo.
if not "%RC%"=="0" (
    echo [DONE WITH ERRORS] Exit code: %RC%
) else (
    echo [DONE] Finished successfully.
)
echo.
pause
exit /b %RC%
