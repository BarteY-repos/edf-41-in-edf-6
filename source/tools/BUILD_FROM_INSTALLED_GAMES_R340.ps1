param(
    [Parameter(Mandatory=$true)][string]$EDF41,
    [Parameter(Mandatory=$true)][string]$EDF6,
    [string]$Output = '',
    [string]$Python = '',
    [switch]$PreflightOnly
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

function Resolve-InstalledGame([string]$Value, [string]$Name) {
    if (-not (Test-Path -LiteralPath $Value -PathType Container)) {
        throw "$Name directory does not exist: $Value"
    }
    $full = (Resolve-Path -LiteralPath $Value).Path
    if (-not (Test-Path -LiteralPath (Join-Path $full 'Root.cpk') -PathType Leaf)) {
        throw "$Name must point to an installed game directory containing Root.cpk: $full"
    }
    return $full
}

$game41 = Resolve-InstalledGame $EDF41 'EDF4.1'
$game6 = Resolve-InstalledGame $EDF6 'EDF6'
$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$converter = Join-Path $scriptRoot 'build_original_21_from_installs_r340.py'
if (-not (Test-Path -LiteralPath $converter -PathType Leaf)) {
    throw "Conversion source missing: $converter"
}

$prefix = @()
if ($Python) {
    $exe = (Get-Command -Name $Python -CommandType Application -ErrorAction Stop).Source
} else {
    $launcher = Get-Command 'py' -CommandType Application -ErrorAction SilentlyContinue
    if ($null -ne $launcher) {
        $exe = $launcher.Source
        $prefix = @('-3')
    } else {
        $exe = (Get-Command 'python' -CommandType Application -ErrorAction Stop).Source
    }
}
$args = @($prefix) + @($converter, '--edf41', $game41, '--edf6', $game6)
if (-not $PreflightOnly) {
    if (-not $Output) { $Output = Join-Path (Get-Location).Path 'EDF41_R340_SOURCE_CONTENT_PRIVATE' }
    if (Test-Path -LiteralPath $Output) { throw "Output must not exist yet: $Output" }
    $args += @('--out', $Output)
}

& $exe @args
if ($LASTEXITCODE -ne 0) { throw "Original-installation source conversion failed with code $LASTEXITCODE" }
if (-not $PreflightOnly) {
    Write-Host 'Created private 21-mission source-content stage, not an installable MissionBundle.'
    Write-Host 'Do not copy its contents to the game Mods directory.'
}
