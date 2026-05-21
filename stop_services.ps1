# ============================================================
#  AI QA Intelligence Agent — Stop Infrastructure Services
#  Usage:  .\stop_services.ps1
#  Usage:  .\stop_services.ps1 -Clean   (also removes volumes/data)
# ============================================================

param(
    [switch]$Clean   # pass -Clean to also wipe all stored data
)

function Write-Step { param($msg) Write-Host "`n  >> $msg" -ForegroundColor Cyan }
function Write-Ok   { param($msg) Write-Host "     OK  $msg" -ForegroundColor Green }

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  AI QA Intelligence Agent — Stopping Services" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

Write-Step "Stopping containers..."

if ($Clean) {
    Write-Host "     [Clean mode — volumes will be removed]" -ForegroundColor Yellow
    docker compose down -v
} else {
    docker compose down
}

if ($LASTEXITCODE -eq 0) {
    Write-Ok "All services stopped"
    if ($Clean) {
        Write-Ok "Volumes removed (Postgres, Qdrant, Redis data wiped)"
        Write-Host ""
        Write-Host "  Note: Qdrant local storage (./qdrant_storage) is unaffected." -ForegroundColor Yellow
        Write-Host "  To wipe it:  Remove-Item -Recurse -Force .\qdrant_storage" -ForegroundColor Yellow
    }
} else {
    Write-Host "     docker compose down failed — check output above." -ForegroundColor Red
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""
