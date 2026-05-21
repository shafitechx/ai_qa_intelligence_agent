# ============================================================
#  AI QA Intelligence Agent — Start Infrastructure Services
#  Usage:  .\start_services.ps1
#
#  What this starts:
#    - Postgres  (port 5432)  — needed for webhook server / audit log
#    - Qdrant    (port 6333)  — vector DB (optional: app works in local file mode)
#    - Redis     (port 6379)  — needed for webhook server / task queue
#
#  NOTE: python run_qa.py works WITHOUT Docker (uses local Qdrant file mode).
#        Docker is only required when running the full FastAPI webhook server.
# ============================================================

$ErrorActionPreference = "Stop"

function Write-Step { param($msg) Write-Host "`n  >> $msg" -ForegroundColor Cyan }
function Write-Ok   { param($msg) Write-Host "     [OK]  $msg" -ForegroundColor Green }
function Write-Warn { param($msg) Write-Host "     [!!]  $msg" -ForegroundColor Yellow }
function Write-Fail { param($msg) Write-Host "     [XX]  $msg" -ForegroundColor Red }

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  AI QA Intelligence Agent -- Service Startup" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# ── 1. Check Docker is installed and running ─────────────────
Write-Step "Checking Docker..."
$dockerCmd = Get-Command docker -ErrorAction SilentlyContinue
if (-not $dockerCmd) {
    Write-Fail "Docker is not installed."
    Write-Host ""
    Write-Host "  Install Docker Desktop for Windows:" -ForegroundColor Yellow
    Write-Host "  https://docs.docker.com/desktop/install/windows-install/" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "  NOTE: python run_qa.py works right now WITHOUT Docker." -ForegroundColor Green
    Write-Host "  Docker is only needed for the full webhook server." -ForegroundColor Green
    Write-Host ""
    exit 1
}

$dockerInfo = docker info 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Fail "Docker is installed but not running. Please start Docker Desktop."
    exit 1
}
Write-Ok "Docker is running"

# ── 2. Pull latest images ─────────────────────────────────────
Write-Step "Pulling latest images (postgres, qdrant, redis)..."
docker compose pull --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Warn "Image pull had warnings — continuing anyway"
}
Write-Ok "Images ready"

# ── 3. Start all services ─────────────────────────────────────
Write-Step "Starting services..."
docker compose up -d
if ($LASTEXITCODE -ne 0) {
    Write-Fail "docker compose up failed. Check output above."
    exit 1
}

# ── 4. Wait for health checks ────────────────────────────────
Write-Step "Waiting for services to become healthy..."

$services = @{
    "qa_postgres" = "Postgres"
    "qa_qdrant"   = "Qdrant"
    "qa_redis"    = "Redis"
}
$timeout  = 90
$interval = 3

foreach ($container in $services.Keys) {
    $name    = $services[$container]
    $elapsed = 0
    Write-Host "     Waiting for $name..." -NoNewline -ForegroundColor White

    while ($elapsed -lt $timeout) {
        $status = docker inspect --format="{{.State.Health.Status}}" $container 2>$null
        if ($status -eq "healthy") {
            Write-Host " READY" -ForegroundColor Green
            break
        }
        if ($status -eq "unhealthy") {
            Write-Host " UNHEALTHY" -ForegroundColor Red
            Write-Warn "Check logs: docker logs $container"
            break
        }
        Start-Sleep -Seconds $interval
        $elapsed += $interval
        Write-Host "." -NoNewline
    }
    if ($elapsed -ge $timeout) {
        Write-Host " TIMEOUT" -ForegroundColor Yellow
        Write-Warn "$name did not become healthy in ${timeout}s. Run: docker logs $container"
    }
}

# ── 5. Show service table ─────────────────────────────────────
Write-Step "Running containers"
docker compose ps

# ── 6. QDRANT mode notice ─────────────────────────────────────
Write-Host ""
$envFile = Join-Path $PSScriptRoot ".env"
if (Test-Path $envFile) {
    $qdrantLine = Get-Content $envFile | Where-Object { $_ -match "^QDRANT_PATH=" }
    $qdrantPath = $qdrantLine -replace "^QDRANT_PATH=", ""

    if ($qdrantPath -and $qdrantPath.Trim() -ne "") {
        Write-Host "  [QDRANT MODE] Local file mode  (QDRANT_PATH=$($qdrantPath.Trim()))" -ForegroundColor Yellow
        Write-Host "  Docker Qdrant is running but the app is using local files." -ForegroundColor Yellow
        Write-Host "  To switch to Docker Qdrant server mode:" -ForegroundColor Yellow
        Write-Host "    1. Set  QDRANT_PATH=  (empty) in .env" -ForegroundColor White
        Write-Host "    2. Run: python scripts/index_github.py --clean" -ForegroundColor White
        Write-Host "    3. Run: python scripts/index_confluence.py" -ForegroundColor White
    } else {
        Write-Ok "QDRANT is in server mode  -> http://localhost:6333/dashboard"
    }
}

# ── 7. Summary ────────────────────────────────────────────────
Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  All services running:" -ForegroundColor Green
Write-Host ""
Write-Host "    Postgres  ->  localhost:5432       (db: qa_intelligence, user: postgres)" -ForegroundColor White
Write-Host "    Qdrant    ->  localhost:6333        (dashboard: http://localhost:6333/dashboard)" -ForegroundColor White
Write-Host "    Redis     ->  localhost:6379" -ForegroundColor White
Write-Host ""
Write-Host "  Run QA pipeline:     python run_qa.py BT-xxxx" -ForegroundColor Cyan
Write-Host "  Index GitHub:        python scripts/index_github.py" -ForegroundColor Cyan
Write-Host "  Index Confluence:    python scripts/index_confluence.py" -ForegroundColor Cyan
Write-Host "  Stop services:       .\stop_services.ps1" -ForegroundColor Cyan
Write-Host "  Stop + wipe data:    .\stop_services.ps1 -Clean" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Green
Write-Host ""
