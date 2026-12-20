@echo off
setlocal
cd /d "%~dp0"
if not "%~1"=="" powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0VERIFY_TARGET.ps1" -Edf6Root "%~1" || exit /b 1
where cmake >nul 2>nul || (echo CMake not found.& exit /b 1)
cmake -S . -B build-msvc -A x64 || exit /b 1
cmake --build build-msvc --config Release || exit /b 1
if not exist "build-msvc\Release\EDF41Compatibility.dll" (echo Build completed but DLL is missing.& exit /b 1)
for /f "tokens=*" %%H in ('powershell -NoProfile -Command "(Get-FileHash -Algorithm SHA256 -LiteralPath 'build-msvc\Release\EDF41Compatibility.dll').Hash.ToLowerInvariant()"') do set DLLSHA=%%H
echo BUILD PASS: build-msvc\Release\EDF41Compatibility.dll
echo SHA-256: %DLLSHA%
exit /b 0
