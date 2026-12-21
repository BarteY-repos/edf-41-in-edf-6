@echo off
rem Builds the three C++ speed helpers into components\maps\navbake. Without them Python gives the same bytes, slowly.
rem Override: EDF6_VCVARS64 (vcvars64.bat of Visual Studio Build Tools).
setlocal
if not defined EDF6_VCVARS64 for /f "usebackq delims=" %%I in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -property installationPath`) do set "EDF6_VCVARS64=%%I\VC\Auxiliary\Build\vcvars64.bat"
set "HERE=%~dp0"
set "OUT=%~1"
if "%OUT%"=="" set "OUT=%HERE%..\navbake"
set "WORK=%TEMP%\edf41_speed_helpers_%RANDOM%"
mkdir "%WORK%" || exit /b 1
call "%EDF6_VCVARS64%" >nul
if errorlevel 1 exit /b 1
set "CL_BASE=/nologo /O2 /EHsc /std:c++17 /MT /LD"
cl %CL_BASE% /fp:precise "%HERE%edf6_nav_clearance.cpp" /Fo"%WORK%\\" /Fe"%OUT%\edf6_nav_clearance.dll" /link /IMPLIB:"%WORK%\a.lib" || goto :fail
cl %CL_BASE% /fp:strict "%HERE%nav_cluster.cpp" /Fo"%WORK%\\" /Fe"%OUT%\edf6_nav_cluster.dll" /link /IMPLIB:"%WORK%\b.lib" || goto :fail
cl %CL_BASE% "%HERE%cmpl.cpp" "%HERE%crilayla.cpp" "%HERE%lzss_greedy.cpp" "%HERE%aabb_tree.cpp" /Fo"%WORK%\\" /Fe"%OUT%\edf6cmpl.dll" /link /IMPLIB:"%WORK%\c.lib" || goto :fail
rmdir /s /q "%WORK%"
exit /b 0
:fail
rmdir /s /q "%WORK%"
exit /b 1
