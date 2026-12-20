@echo off
setlocal
cd /d "%~dp0"
if "%~3"=="" (
  echo Usage: RUN_MISSION_OBJECT_BUILD.cmd "D:\Path\EDF41" "D:\Path\EDF6" "D:\EDF41_OBJECT_OUTPUT"
  exit /b 2
)
python tools\run_mission_object_build.py --edf41 "%~1" --edf6 "%~2" --out "%~3"
exit /b %errorlevel%
