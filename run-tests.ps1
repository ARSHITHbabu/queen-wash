<#
  Run the automated tests.
    .\run-tests.ps1            all tests incl. real-model image/video tests (~2-3 min on CPU)
    .\run-tests.ps1 -Fast      skip the slow video tests
    .\run-tests.ps1 -Eval      also re-run the ANPR evaluation (writes docs\evaluation\)
#>
param([switch]$Fast, [switch]$Eval)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$VPy = Join-Path $Root "backend\.venv\Scripts\python.exe"
Push-Location (Join-Path $Root "backend")
try {
    if ($Fast) { & $VPy -m pytest -q -m "not slow" } else { & $VPy -m pytest -q }
    $code = $LASTEXITCODE
} finally { Pop-Location }
if ($Eval) { & $VPy (Join-Path $Root "scripts\evaluate_anpr.py") }
if (Test-Path (Join-Path $Root "frontend\node_modules")) {
    Push-Location (Join-Path $Root "frontend"); npx tsc --noEmit; if ($LASTEXITCODE -ne 0) { $code = 1 }; Pop-Location
}
exit $code
