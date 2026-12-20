@echo off
setlocal
cd /d "%~dp0"
if "%~3"=="" (
  echo Usage: RUN_FULL_AUDIO_BUILD.cmd "D:\Path\EDF6" "D:\Path\EDF41" "D:\EDF41_AUDIO_OUTPUT"
  exit /b 2
)
py -3 tools\run_full_audio_build.py --edf6 "%~1" --edf41 "%~2" --out "%~3"
exit /b %ERRORLEVEL%
