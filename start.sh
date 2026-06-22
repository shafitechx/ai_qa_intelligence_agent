#!/usr/bin/env bash
# AI QA Intelligence Agent — one-command local setup (run from WSL / Git Bash / Linux / macOS)
# If a _backup/ folder is present (from backup.sh), it restores the database and
# vectors automatically on first run. Safe to re-run — it never clobbers existing data.
set -uo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

RED='\033[0;31m'; GREEN='\033[0;32m'; CYAN='\033[0;36m'; YELLOW='\033[1;33m'; NC='\033[0m'

info()  { echo -e "${CYAN}  >> $*${NC}"; }
ok()    { echo -e "${GREEN}     [OK]  $*${NC}"; }
warn()  { echo -e "${YELLOW}     [!!]  $*${NC}"; }
fail()  { echo -e "${RED}     [XX]  $*${NC}"; exit 1; }

echo ""
echo -e "${CYAN}============================================================${NC}"
echo -e "${CYAN}  AI QA Intelligence Agent — Full Stack Startup${NC}"
echo -e "${CYAN}============================================================${NC}"

# ── 1. Check .env ────────────────────────────────────────────────
info "Checking .env file..."
if [[ ! -f .env ]]; then
    warn ".env not found — creating from .env.example"
    if [[ -f .env.example ]]; then
        cp .env.example .env
        warn "Please edit .env with your credentials before first use."
        warn "At minimum set: ADMIN_PASSWORD, SECRET_KEY, CREDENTIAL_ENC_KEY, and at least one of GROQ_API_KEY or ANTHROPIC_API_KEY"
        warn "CREDENTIAL_ENC_KEY encrypts DB-stored credentials — set it now and never change it (see .env.example)."
    else
        fail ".env.example not found. Cannot create .env."
    fi
fi
ok ".env exists"

# ── 2. Check Docker ──────────────────────────────────────────────
info "Checking Docker..."
if ! command -v docker &>/dev/null; then
    fail "Docker is not installed. Install Docker Desktop and enable WSL2 integration."
fi
if ! docker info &>/dev/null; then
    fail "Docker daemon is not running. Start Docker Desktop."
fi
ok "Docker is running"

# ── 3. Restore from backup (only if _backup/ present and DB is fresh) ────────
if [[ -f _backup/db.sql ]]; then
    info "Backup detected (_backup/) — preparing to restore..."

    # Bring up infrastructure first so volumes + the empty DB exist
    docker compose up -d postgres qdrant redis >/dev/null 2>&1 || true

    # Wait for Postgres
    printf "     Waiting for Postgres..."
    pg_ready=""
    for _ in $(seq 1 30); do
        if docker exec qa_postgres pg_isready -U postgres &>/dev/null; then pg_ready="yes"; echo -e " ${GREEN}READY${NC}"; break; fi
        sleep 2; printf "."
    done
    [[ -z "$pg_ready" ]] && warn "Postgres slow to start — continuing."

    # Only restore if the database has NOT been initialised yet (avoids clobbering on re-run)
    HAS_DATA=$(docker exec qa_postgres psql -U postgres -d qa_intelligence -tAc "SELECT to_regclass('public.qa_reports')" 2>/dev/null | tr -d '[:space:]' || echo "")
    if [[ "$HAS_DATA" == "qa_reports" ]]; then
        warn "Database already has data — skipping restore (your existing data is kept)."
    else
        info "Restoring database..."
        if docker exec -i qa_postgres psql -U postgres -d qa_intelligence < _backup/db.sql >/dev/null 2>&1; then
            ok "Database restored"
        else
            warn "Database restore finished with warnings (usually harmless on a fresh DB)."
        fi

        if [[ -f _backup/qdrant_data.tar.gz ]]; then
            info "Restoring Qdrant vectors..."
            # Resolve the exact volume qa_qdrant uses (avoids matching another project's *_qdrant_data)
            QVOL=$(docker inspect qa_qdrant --format '{{range .Mounts}}{{if eq .Destination "/qdrant/storage"}}{{.Name}}{{end}}{{end}}' 2>/dev/null)
            if [[ -n "${QVOL:-}" ]]; then
                docker compose stop qdrant >/dev/null 2>&1 || true
                if docker run --rm -v "$QVOL":/data -v "$(pwd)/_backup":/backup alpine \
                    sh -c "rm -rf /data/* && tar xzf /backup/qdrant_data.tar.gz -C /data" >/dev/null 2>&1; then
                    ok "Qdrant vectors restored"
                else
                    warn "Qdrant restore failed — re-index later from the Knowledge Base page."
                fi
                docker compose start qdrant >/dev/null 2>&1 || true
            else
                warn "Qdrant volume not found — re-index later from the Knowledge Base page."
            fi
        else
            warn "No Qdrant backup — re-index later from the Knowledge Base page."
        fi
    fi
fi

# ── 4. Build and start all services ─────────────────────────────
info "Building and starting all services (this may take a few minutes on first run)..."
docker compose up --build -d
ok "docker compose up --build -d complete"

# ── 5. Wait for infrastructure health ───────────────────────────
info "Waiting for infrastructure services..."

wait_healthy() {
    local container="$1" name="$2" timeout=90 elapsed=0
    printf "     Waiting for %-12s" "$name..."
    while (( elapsed < timeout )); do
        status=$(docker inspect --format='{{.State.Health.Status}}' "$container" 2>/dev/null || echo "missing")
        if [[ "$status" == "healthy" ]]; then
            echo -e " ${GREEN}READY${NC}"
            return 0
        fi
        if [[ "$status" == "unhealthy" ]]; then
            echo -e " ${RED}UNHEALTHY${NC}"
            warn "Check logs: docker logs $container"
            return 1
        fi
        sleep 3; (( elapsed += 3 ))
        printf "."
    done
    echo -e " ${YELLOW}TIMEOUT${NC}"
    warn "$name did not become healthy in ${timeout}s — check: docker logs $container"
}

wait_healthy qa_postgres "Postgres"
wait_healthy qa_redis    "Redis"

# Qdrant has no healthcheck — just check it's running
printf "     Waiting for %-12s" "Qdrant..."
elapsed=0
while (( elapsed < 30 )); do
    state=$(docker inspect --format='{{.State.Status}}' qa_qdrant 2>/dev/null || echo "missing")
    if [[ "$state" == "running" ]]; then
        echo -e " ${GREEN}READY${NC}"
        break
    fi
    sleep 2; (( elapsed += 2 )); printf "."
done

# ── 6. Wait for app health endpoint ─────────────────────────────
info "Waiting for app to become ready..."
APP_PORT=8083
elapsed=0
printf "     Waiting for app (port $APP_PORT)..."
while (( elapsed < 60 )); do
    if curl -sf "http://localhost:${APP_PORT}/health" &>/dev/null; then
        echo -e " ${GREEN}READY${NC}"
        break
    fi
    sleep 3; (( elapsed += 3 )); printf "."
done
if (( elapsed >= 60 )); then
    warn "App health check timed out. Check logs: docker logs qa_app -f"
fi

# ── 7. Get WSL IP ────────────────────────────────────────────────
WSL_IP=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "localhost")

# ── 8. Summary ───────────────────────────────────────────────────
echo ""
echo -e "${GREEN}============================================================${NC}"
echo -e "${GREEN}  All services running${NC}"
echo ""
echo -e "  Service      Port    URL"
echo -e "  ─────────────────────────────────────────────────────────"
echo -e "  App          8083    ${CYAN}http://${WSL_IP}:8083${NC}  (from Windows)"
echo -e "  App          8083    http://localhost:8083  (from WSL / Mac / Linux)"
echo -e "  Postgres     5433    postgresql://localhost:5433/qa_intelligence"
echo -e "  Qdrant       6333    http://localhost:6333/dashboard"
echo -e "  Redis        6380    redis://localhost:6380"
echo ""
echo -e "  Login password:  set in ADMIN_PASSWORD in .env"
echo ""
echo -e "  Useful commands:"
echo -e "  ${CYAN}docker logs qa_app -f${NC}           live app logs"
echo -e "  ${CYAN}docker compose ps${NC}               container status"
echo -e "  ${CYAN}docker compose down${NC}             stop all"
echo -e "  ${CYAN}docker compose down -v${NC}          stop + wipe volumes"
echo -e "${GREEN}============================================================${NC}"
echo ""
