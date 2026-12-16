<#
  Queen Wash - one-time setup on Windows (no admin rights, nothing installed system-wide).

  Creates backend\.venv, installs pinned Python packages, generates .env with random secrets,
  downloads the AI models, fetches the openly licensed sample media and builds the web app.

  Usage (PowerShell, from the project folder):
      powershell -ExecutionPolicy Bypass -File .\setup.ps1
      powershell -ExecutionPolicy Bypass -File .\setup.ps1 -SkipSamples -SkipFrontend
#>
param(
    [switch]$SkipModels,
    [switch]$SkipSamples,
    [switch]$SkipFrontend
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# --- Python 3.12 ---------------------------------------------------------------------------
Step "Checking Python"
$py = $null
foreach ($cand in @(@("py", "-3.12"), @("python"), @("python3"))) {
    try {
        $v = & $cand[0] $cand[1..($cand.Length)] -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($v -and [version]$v -ge [version]"3.11") { $py = $cand; break }
    } catch { }
}
if (-not $py) { throw "Python 3.11+ (3.12 recommended) was not found. Install it from https://www.python.org/downloads/ (per-user install is fine)." }
Write-Host "Using: $($py -join ' ') (Python $v)"

$Venv = Join-Path $Root "backend\.venv"
$VPy = Join-Path $Venv "Scripts\python.exe"
if (-not (Test-Path $VPy)) {
    Step "Creating virtual environment backend\.venv"
    & $py[0] $py[1..($py.Length)] -m venv $Venv
}

Step "Installing Python packages (this can take a few minutes)"
& $VPy -m pip install --upgrade pip --disable-pip-version-check | Out-Null
# SQLAlchemy without its optional compiled extensions: Windows Smart App Control blocks the
# unsigned .pyd files on some machines. Pure-Python mode is functionally identical.
$env:DISABLE_SQLALCHEMY_CEXT = "1"
& $VPy -m pip install --no-binary sqlalchemy "SQLAlchemy==2.1.10" --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw "Installing SQLAlchemy failed" }
& $VPy -m pip install -r backend\requirements-dev.txt --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

# --- .env with generated secrets ------------------------------------------------------------
if (-not (Test-Path (Join-Path $Root ".env"))) {
    Step "Creating .env with freshly generated secrets"
    $secret = & $VPy -c "import secrets; print(secrets.token_urlsafe(48))"
    $fernet = & $VPy -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    $lines = (Get-Content .env.example) `
        -replace '^QW_SECRET_KEY=.*', "QW_SECRET_KEY=$secret" `
        -replace '^QW_ENCRYPTION_KEY=.*', "QW_ENCRYPTION_KEY=$fernet"
    # UTF-8 without BOM (Windows PowerShell 5.1's "-Encoding utf8" writes a BOM).
    [System.IO.File]::WriteAllLines((Join-Path $Root ".env"), [string[]]$lines, (New-Object System.Text.UTF8Encoding($false)))
} else {
    Write-Host ".env already exists - left unchanged"
}

# --- Models & sample media -----------------------------------------------------------------
if (-not $SkipModels) {
    Step "Downloading AI models (about 75 MB)"
    & $VPy scripts\download_models.py
    if ($LASTEXITCODE -ne 0) { Write-Warning "Model download failed - AI recognition will report the problem on System health. Re-run: backend\.venv\Scripts\python scripts\download_models.py" }
}
if (-not $SkipSamples) {
    Step "Fetching openly licensed sample images/videos (Wikimedia Commons)"
    & $VPy scripts\fetch_sample_media.py
    if ($LASTEXITCODE -ne 0) { Write-Warning "Some sample media could not be downloaded (network or rate limit). Re-run the script later; existing files are kept." }
    Step "Generating labelled SYNTHETIC demo clips"
    & $VPy scripts\make_demo_videos.py
}

# --- Web app -------------------------------------------------------------------------------
if (-not $SkipFrontend) {
    $npm = Get-Command npm -ErrorAction SilentlyContinue
    if (-not $npm) {
        Write-Warning "Node.js/npm not found - skipping the web app build. Install Node.js 20+ (https://nodejs.org) and re-run, or use start-dev.ps1."
    } else {
        Step "Building the web app"
        Push-Location frontend
        if (Test-Path package-lock.json) { npm ci --no-audit --no-fund } else { npm install --no-audit --no-fund }
        if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm install failed" }
        npm run build
        if ($LASTEXITCODE -ne 0) { Pop-Location; throw "web app build failed" }
        Pop-Location
    }
}

Step "Setup complete"
Write-Host "Start the application with:  .\start.ps1   then open http://127.0.0.1:8000"
Write-Host "Development sign-in accounts are listed in README.md (change them before real use)."
