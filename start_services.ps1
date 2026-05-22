# ============================================================
#  AI QA Intelligence Agent — One-Command Local Setup (Windows)
#  Usage:  .\start_services.ps1
#
#  Builds and starts the full Docker stack via WSL2:
#    App (port 8083) + Postgres (5433) + Qdrant (6333) + Redis (6380)
#
#  Access from browser: http://<WSL-IP>:8083
#  Run from WSL directly: bash start.sh
# ============================================================

$ErrorActionPreference = "Stop"

function Write-Step { param($msg) Write-Host "`n  >> $msg" -ForegroundColor Cyan }
function Write-Ok   { param($msg) Write-Host "     [OK]  $msg" -ForegroundColor Green }
function Write-Warn { param($msg) Write-Host "     [!!]  $msg" -ForegroundColor Yellow }
function Write-Fail { param($msg) Write-Host "     [XX]  $msg" -ForegroundColor Red; exit 1 }

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  AI QA Intelligence Agent -- Full Stack Startup" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# ── 1. Check Docker is installed and running ──────────────────────
Write-Step "Checking Docker..."
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Fail "Docker is not installed. Install Docker Desktop for Windows and enable WSL2 integration."
}
$dockerInfo = docker info 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Fail "Docker is installed but not running. Please start Docker Desktop."
}
Write-Ok "Docker is running"

# ── 2. Check WSL is available ────────────────────────────────────
Write-Step "Checking WSL..."
if (-not (Get-Command wsl -ErrorAction SilentlyContinue)) {
    Write-Fail "WSL is not installed. Install WSL2: wsl --install"
}
$wslCheck = wsl echo "ok" 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Fail "WSL is installed but not working. Run: wsl --install"
}
Write-Ok "WSL is available"

# ── 3. Get WSL project path ──────────────────────────────────────
Write-Step "Resolving WSL path..."
$winPath = $PSScriptRoot
# Convert Windows path to WSL path: C:\D\... -> /mnt/c/D/...
$wslPath = $winPath -replace '\\', '/' -replace '^([A-Z]):', { '/mnt/' + $Matches[1].ToLower() }
Write-Ok "WSL path: $wslPath"

# ── 4. Run start.sh inside WSL ──────────────────────────────────
Write-Step "Starting full stack via WSL (docker compose up --build)..."
Write-Host "     This may take a few minutes on first run (Docker image build)." -ForegroundColor White
Write-Host ""

wsl bash -c "cd '$wslPath' && bash start.sh"

if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Fail "Start script failed. Check the output above for details."
}
