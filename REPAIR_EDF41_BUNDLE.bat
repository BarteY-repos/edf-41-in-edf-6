@echo off
setlocal
chcp 65001 >nul

title EDF 4.1 in EDF 6 - Repair the maps

echo ========================================================================
echo   EDF 4.1 in EDF 6  ^|  Fix for the loading crash and missing subtitles
echo ========================================================================
echo.
echo   Repairs a bundle built with v0.3.0, v0.3.1 or v0.3.2. No new build needed.
echo.

cd /d "%~dp0"

if not exist "%~dp0tools\repair_maps.py" (
    echo [ERROR] The repair files are missing next to this .bat.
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
    echo [ERROR] runtime\python.exe is missing. Extract the whole ZIP again.
    echo.
    pause
    exit /b 1
)

:run
"%PY%" "%~dp0tools\repair_maps.py" %*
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
