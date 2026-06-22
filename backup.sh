#!/usr/bin/env bash
# ============================================================================
#  AI QA Intelligence Agent — create a portable backup (code + DB + vectors)
#
#  Run from the project root, with the stack running, inside WSL / Git Bash / Linux / macOS:
#      bash backup.sh
#
#  Produces a single archive  qa_backup_<timestamp>.tar.gz  containing:
#    - the application code + .env + config (active system prompt)
#    - db.sql              : full PostgreSQL dump (reports, reviews, prompt versions…)
#    - qdrant_data.tar.gz  : the RAG vector store
#  Send that one file to your friend. They extract it and run:  bash start.sh
# ============================================================================
set -uo pipefail

# Must run from the project root
if [ ! -f docker-compose.yml ]; then
  echo "❌ Run this from the project root (where docker-compose.yml lives)."
  exit 1
fi
if ! command -v docker >/dev/null 2>&1; then
  echo "❌ Docker not found. Open WSL where 'docker' works and retry."
  exit 1
fi

STAMP=$(date +%Y%m%d_%H%M%S)
BK="_backup"
ARCHIVE="qa_backup_${STAMP}.tar.gz"

echo "============================================================"
echo "  Creating backup — $STAMP"
echo "============================================================"

rm -rf "$BK"; mkdir -p "$BK"

# 1. PostgreSQL dump (schema + data, drop/recreate on restore) ----------------
echo "==> Dumping PostgreSQL (database: qa_intelligence)…"
if docker exec qa_postgres pg_dump -U postgres --clean --if-exists qa_intelligence > "$BK/db.sql" 2>/dev/null && [ -s "$BK/db.sql" ]; then
  echo "    OK  ($(wc -l < "$BK/db.sql" | tr -d ' ') lines)"
else
  echo "    ❌ Could not reach PostgreSQL. Is the stack running?  docker compose up -d"
  exit 1
fi

# 2. Qdrant vector store (named volume → tar) ---------------------------------
echo "==> Backing up Qdrant vectors…"
# Resolve the EXACT volume this project's qdrant container uses (not a name guess —
# other projects may also have a *_qdrant_data volume on this machine).
QVOL=$(docker inspect qa_qdrant --format '{{range .Mounts}}{{if eq .Destination "/qdrant/storage"}}{{.Name}}{{end}}{{end}}' 2>/dev/null)
if [ -n "${QVOL:-}" ]; then
  docker run --rm -v "$QVOL":/data -v "$(pwd)/$BK":/backup alpine \
    tar czf /backup/qdrant_data.tar.gz -C /data . >/dev/null 2>&1 \
    && echo "    OK  (volume: $QVOL)" \
    || echo "    ⚠  Qdrant backup failed — friend can re-index from the RAG page."
else
  echo "    ⚠  No Qdrant volume found — friend can re-index from the RAG page."
fi

# 3. Manifest -----------------------------------------------------------------
cat > "$BK/MANIFEST.txt" <<EOF
AI QA Intelligence Agent — backup
Created : $STAMP
db.sql            : pg_dump --clean --if-exists  (database qa_intelligence)
qdrant_data.tar.gz: Qdrant storage volume ${QVOL:-<none>}
Restore: extract the archive, then  bash start.sh
EOF

# 4. Build the archive (exclude bulky / re-creatable / junk paths) ------------
echo "==> Creating archive: $ARCHIVE"
tar czf "$ARCHIVE" \
  --exclude='./.git' \
  --exclude='./.venv' \
  --exclude='./venv' \
  --exclude='./.mypy_cache' \
  --exclude='./.ruff_cache' \
  --exclude='*.egg-info' \
  --exclude='*/__pycache__' \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='./repos/*' \
  --exclude='./qdrant_storage/*' \
  --exclude='./node_modules' \
  --exclude='./.pytest_cache' \
  --exclude='./qa_backup_*.tar.gz' \
  . >/dev/null 2>&1

SIZE=$(du -h "$ARCHIVE" | cut -f1)
echo ""
echo "============================================================"
echo "  ✅ Backup ready:  $ARCHIVE  ($SIZE)"
echo ""
echo "  Send this ONE file to your friend."
echo "  They extract it and run:   bash start.sh"
echo ""
echo "  ⚠  NOTE: the archive includes your .env (all API keys /"
echo "     tokens). Only share it with someone you trust."
echo "     The DB stores Jira/Confluence/GitHub + LLM keys ENCRYPTED;"
echo "     .env's CREDENTIAL_ENC_KEY (or SECRET_KEY) is what decrypts them,"
echo "     so it must stay in this archive for the restore to work."
echo "============================================================"
