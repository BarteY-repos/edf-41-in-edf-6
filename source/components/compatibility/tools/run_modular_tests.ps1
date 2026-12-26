param(
    [string]$CompatRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$TempRoot = (Join-Path ([IO.Path]::GetTempPath()) 'edf41_modular_tests')
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force -Path $TempRoot | Out-Null
$env:TEMP = $TempRoot
$env:TMP = $TempRoot

$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vsPath = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vsPath) { throw "MSVC Build Tools not found." }

$tests = @(
    'mother301_state_test',
    'mother301_parts_test',
    'mother301_gate_test',
    'mother401_panel_test',
    'mother401_layout_test',
    'mother401_gen_test',
    'fortress_entity_test',
    'hector_recoil_test',
    'hector_ragdoll_test',
    'test_authoring_scope',
    'hector_walk_test',
    'compat_log_filter_test'
)

foreach ($t in $tests) {
    $src = Join-Path $CompatRoot "tests\$t.cpp"
    $exe = Join-Path $TempRoot "$t.exe"
    $cmd = "call `"$vsPath\VC\Auxiliary\Build\vcvars64.bat`" >nul && cl /nologo /std:c++17 /O2 /EHsc /W4 /WX /utf-8 /I`"$CompatRoot\src`" `"$src`" /Fe:`"$exe`" /Fo:`"$TempRoot\\`" && `"$exe`""
    cmd /c $cmd
    if ($LASTEXITCODE -ne 0) { throw "Test failed: $t (exit $LASTEXITCODE)" }
}
Write-Output "ALL $($tests.Count)/$($tests.Count) MODULAR TESTS PASS"
