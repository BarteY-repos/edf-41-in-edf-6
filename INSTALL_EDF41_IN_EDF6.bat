@echo off
setlocal
chcp 65001 >nul

title EDF 4.1 in EDF 6 - Alpha Installer (v0.4.0-alpha)

echo ========================================================================
echo   EDF 4.1 in EDF 6  ^|  v0.4.0-alpha Installer / Local Builder
echo ========================================================================
echo.
echo   WARNING: Early ALPHA release (NOT beta, NOT fully playable yet).
echo   Read KNOWN_ISSUES.md and UNTESTED.md before playing.
echo.

cd /d "%~dp0"

if not exist "%~dp0tools\installer.py" (
    echo [ERROR] The installer files are missing next to this .bat.
    echo         Extract the whole ZIP to a folder first, then run the .bat from there.
    echo.
    pause
    exit /b 1
)

rem The release ZIP has its own Python in runtime\. Python settings of this PC must not affect it.
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONSTARTUP="
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONUNBUFFERED=1"
set "PY=%~dp0runtime\python.exe"
if exist "%PY%" goto run

rem Git checkout without runtime\: use the installed Python.
set "PYTHONNOUSERSITE="
set "PY=python"
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] runtime\python.exe is missing. Download the installer ZIP from Releases and extract all of it.
    echo.
    pause
    exit /b 1
)

:run
"%PY%" "%~dp0tools\installer.py" %*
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
