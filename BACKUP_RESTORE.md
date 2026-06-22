# Backup & Restore — full app transfer

Move the entire application (code + database + RAG vectors + config) to another
machine. Your friend extracts one file and runs one script.

---

## A. Create the backup (on YOUR machine)

The stack must be running. In WSL / Git Bash / Linux / macOS, from the project root:

```bash
docker compose up -d        # if not already running
bash backup.sh
```

This produces a single file:

```
qa_backup_<timestamp>.tar.gz
```

It contains the code, your `.env`, the active system prompt (`config/`), a full
PostgreSQL dump (`_backup/db.sql`), and the Qdrant vector store
(`_backup/qdrant_data.tar.gz`).

> ⚠️ **The archive includes your `.env` — all API keys and tokens.** Only send it to
> someone you trust. If you'd rather not share secrets, delete or blank the keys in
> `.env` inside the extracted folder before zipping, and let your friend fill in their own.

Send **that one `.tar.gz` file** to your friend (Slack, Drive, USB — anything).

---

## B. Restore on the FRIEND's machine

**Prerequisite:** Docker Desktop installed and running.

1. **Extract** the archive.
   - Windows 11: right-click the `.tar.gz` → **Extract All** (built-in), or use 7-Zip.
   - Mac/Linux: `tar xzf qa_backup_*.tar.gz`
2. **Open the extracted folder** in a terminal:
   - Windows: open **WSL** (Ubuntu) or **Git Bash** and `cd` into the folder.
   - Mac/Linux: open Terminal and `cd` into the folder.
3. **Run:**
   ```bash
   bash start.sh
   ```

`start.sh` will:
- start Docker infrastructure,
- restore the database and vectors from the backup (only on first run — it never overwrites existing data),
- build and start the app,
- print the URL.

When it finishes:

```
Open:   http://localhost:8083
Login:  the ADMIN_PASSWORD value inside .env
```

---

## Notes & troubleshooting

| Situation | What to do |
|-----------|-----------|
| "Docker is not installed / not running" | Install **Docker Desktop**, start it, re-run `bash start.sh`. |
| First run is slow | The app image builds on first run (3–5 min). Later starts take ~15s. |
| Qdrant restore failed / RAG empty | Log in → **Knowledge Base** → re-index. The friend needs the GitHub PAT in `.env` for repo indexing. |
| Re-ran `start.sh`, worried about data | Safe — it skips restore if the database already has data. |
| Want a clean re-restore | `docker compose down -v` (wipes volumes), then `bash start.sh` again. |
| Both machines must use the same Docker images | The compose file pins `postgres:16`, `qdrant/qdrant:latest`, `redis:7`. Keep them consistent. |

## What is and isn't included

| Included | Excluded (re-created automatically) |
|----------|-------------------------------------|
| App code, `.env`, `config/` (active prompt) | `.git/`, `__pycache__/`, `*.pyc` |
| PostgreSQL data (reports, reviews, prompt versions, webhook log) | `repos/` (GitHub clones — re-cloned on indexing) |
| Qdrant vectors (RAG index) | `qdrant_storage/` (unused in Docker server mode) |
| `docker-compose.yml`, `Dockerfile`, `start.sh`, `backup.sh` | prior `qa_backup_*.tar.gz` archives |
