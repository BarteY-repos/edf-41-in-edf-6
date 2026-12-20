param([Parameter(Mandatory=$true)][string]$Edf6Root)
$ErrorActionPreference='Stop'
$dll=Join-Path $Edf6Root 'EDF.dll'
if(-not (Test-Path -LiteralPath $dll)){ throw "EDF.dll not found: $dll" }
$want='0d5092393a1b9d8f1b75b0c93d8a8f65615a36a92c46e40349c2b66c733d0916'
$got=(Get-FileHash -Algorithm SHA256 -LiteralPath $dll).Hash.ToLowerInvariant()
if($got -ne $want){ throw "Unsupported EDF.dll SHA-256: $got (expected $want)" }
Write-Host "EDF.dll identity PASS: $got"
