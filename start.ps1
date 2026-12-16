<#
  Start Queen Wash (API + built web app) on http://127.0.0.1:8000
  Usage:  powershell -ExecutionPolicy Bypass -File .\start.ps1 [-Port 8000] [-Lan]
  -Lan listens on all network interfaces so tablets on the same Wi-Fi can connect
  (use only on a trusted network; HTTPS is required for production - see docs/DEPLOYMENT.md).
#>
param([int]$Port = 8000, [switch]$Lan)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$VPy = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $VPy)) { throw "Run .\setup.ps1 first." }
if (-not (Test-Path (Join-Path $Root "frontend\dist\index.html"))) {
    Write-Warning "Web app not built (frontend\dist missing). The API will run; use start-dev.ps1 for the UI or run setup.ps1 with Node.js installed."
}
$BindHost = if ($Lan) { "0.0.0.0" } else { "127.0.0.1" }
Set-Location (Join-Path $Root "backend")
Write-Host "Queen Wash on http://127.0.0.1:$Port  (Ctrl+C to stop)" -ForegroundColor Green
& $VPy -m uvicorn app.main:app --host $BindHost --port $Port --proxy-headers --no-server-header
