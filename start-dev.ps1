<#
  Development mode: API with auto-reload on :8000 and the Vite dev server on :5173 (hot reload).
  Open http://127.0.0.1:5173
#>
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$VPy = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $VPy)) { throw "Run .\setup.ps1 first." }
$api = Start-Process -PassThru -WorkingDirectory (Join-Path $Root "backend") -FilePath $VPy `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload", "--reload-dir", "app"
try {
    Set-Location (Join-Path $Root "frontend")
    if (-not (Test-Path node_modules)) { npm install --no-audit --no-fund }
    npm run dev
} finally {
    if ($api -and -not $api.HasExited) { Stop-Process -Id $api.Id -Force }
}
