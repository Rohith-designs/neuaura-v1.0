$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  throw "Python 3.11 or newer is required. Install Python and make sure 'python' is on PATH."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
  throw "Node.js 20 or newer (including npm) is required. Install Node.js and make sure 'npm' is on PATH."
}

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
  Copy-Item ".env.example" ".env"
  Write-Host "[NEUAURA] Created .env from .env.example"
}
if (-not (Test-Path ".env")) {
  throw "Missing .env.example. Restore it from the repository before starting."
}

$VenvPython = Join-Path $Root "backend\.venv\Scripts\python.exe"
$NeedsBackendInstall = -not (Test-Path $VenvPython)
if (-not (Test-Path $VenvPython)) {
  Write-Host "[NEUAURA] Creating Python virtual environment..."
  python -m venv (Join-Path $Root "backend\.venv")
  if ($LASTEXITCODE -ne 0) {
    throw "Python virtual environment creation failed."
  }
}

$SitePackages = Join-Path $Root "backend\.venv\Lib\site-packages"
$RequiredPackages = @("fastapi", "uvicorn", "sqlalchemy", "aiosqlite")
$MissingPackages = @($RequiredPackages | Where-Object { -not (Test-Path (Join-Path $SitePackages $_)) })
if ($NeedsBackendInstall -or $MissingPackages.Count -gt 0) {
  Write-Host "[NEUAURA] Installing backend dependencies..."
  & $VenvPython -m pip install -r (Join-Path $Root "backend\requirements.txt")
  if ($LASTEXITCODE -ne 0) {
    throw "Backend dependency installation failed."
  }
}

if (-not (Test-Path (Join-Path $Root "frontend\node_modules"))) {
  Write-Host "[NEUAURA] Installing frontend dependencies..."
  npm --prefix (Join-Path $Root "frontend") ci
  if ($LASTEXITCODE -ne 0) {
    throw "Frontend dependency installation failed."
  }
}

Write-Host "[NEUAURA] Initializing database and seed data..."
Push-Location (Join-Path $Root "backend")
& $VenvPython -m app.database.cli init
Pop-Location

Write-Host "[NEUAURA] Starting backend (http://localhost:8000) and frontend (http://localhost:5173)..."
npm run dev
