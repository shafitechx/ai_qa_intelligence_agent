# AI QA Intelligence Agent

An organizational knowledge-aware QA intelligence platform for enterprise software teams. Give it a Jira ticket ID — it reads your codebase, Confluence docs, and ticket history, then generates professional test coverage and posts it directly to Jira in under 15 seconds.

---

## The Problem

QA engineers manually read Jira tickets, chase down context across Confluence, dig through GitHub to understand implementation details, then write test cases from scratch — for every ticket, every sprint. This takes hours per ticket, produces inconsistent depth, and frequently misses edge cases that only exist in the codebase or buried Confluence docs.

## The Solution

The AI QA Intelligence Agent connects to your actual organizational knowledge — not generic AI training data — and generates test coverage that is specific to your system, your business rules, and your implementation.

```
Jira ticket BT-9367
       |
       ├── Fetches ticket + parent AC from Jira
       ├── Retrieves related code from GitHub (semantic search)
       ├── Retrieves related docs from Confluence (semantic search)
       ├── Calls Claude / Groq ONCE with full context
       └── Posts QA report to Jira parent ticket + saves .md file

Done in ~10 seconds.
```

**Output example:**
```
Verified clicking disable action on an active user opens UserStatusConfirmationModal - PASS
Verified PATCH /bench/users/{userId} with { isEnabled: false } returns 200 OK - PASS
Verified attempting to disable a user without admin-edit permission returns 403 Forbidden - PASS
Verified selfAdminDisableUsers Unleash flag hides feature when disabled - PASS

Missing: No test for disabling the last active admin — potential full tenant lockout
[HIGH] Active session not invalidated synchronously — disabled user stays logged in until JWT expires
```

---

## Quick Start

### Prerequisites

- Docker Desktop with WSL2 integration enabled
- A Jira Cloud workspace with API token
- GitHub PAT with `repo:read` scope
- One of: Groq API key (free) or Anthropic API key

### 1. Clone

```bash
git clone https://github.com/your-org/ai-qa-intelligence-agent.git
cd ai-qa-intelligence-agent
```

### 2. Configure environment

```bash
cp .env.example .env
```

Fill in `.env` — minimum required:

```env
# LLM — pick one (Groq is free)
GROQ_API_KEY=gsk_...
# ANTHROPIC_API_KEY=sk-ant-...

# Jira
JIRA_URL=https://your-org.atlassian.net
JIRA_EMAIL=you@your-org.com
JIRA_API_TOKEN=ATATT3x...

# Confluence
CONFLUENCE_URL=https://your-org.atlassian.net/wiki

# GitHub
GITHUB_PAT=ghp_...

# Web dashboard login
ADMIN_PASSWORD=change-me-secure-password
SECRET_KEY=change-me-in-production   # python -c "import secrets; print(secrets.token_hex(32))"
```

### 3. Start the full stack

**From WSL (recommended):**
```bash
bash start.sh
```

**From Windows PowerShell:**
```powershell
.\start_services.ps1
```

Both commands build the Docker image, start all services, wait for health checks, and print the access URL.

> First run takes 3–5 minutes (Docker image build + pip install). Subsequent starts take ~15 seconds.

### 4. Open in browser

The startup script prints your WSL IP. Open:

```
http://<WSL-IP>:8083
```

Log in with the `ADMIN_PASSWORD` you set in `.env`.

> **Why WSL IP?** Docker containers run in WSL2. The `localhost` portproxy is unreliable on Windows for containers using host networking. Your WSL IP (e.g. `172.24.x.x`) is always reachable from Windows.

### Port map

| Service  | Host port | Notes |
|----------|-----------|-------|
| App      | 8083      | Web dashboard + API |
| Postgres | 5433      | Maps to container 5432 |
| Qdrant   | 6333      | Dashboard: http://localhost:6333/dashboard |
| Redis    | 6380      | Maps to container 6379 |

### Useful commands

```bash
docker logs qa_app -f          # live app logs
docker compose ps              # check container status
docker compose down            # stop all
docker compose down -v         # stop + wipe all data volumes
curl http://localhost:8083/health   # health check (all services)
```

### 4. Index your knowledge base (from the UI)

Go to **Knowledge Base** in the sidebar and:

1. Click **Add Repo** → enter `org/repo-name`, pick a collection, save
2. Click **Index** next to each repo — progress updates live
3. Click **Index Confluence Docs** and **Index Jira History** in the right panel

Alternatively run the scripts directly:

```bash
python scripts/index_github.py
python scripts/index_confluence.py
python scripts/index_jira.py
python scripts/index_qa_docs.py
```

### 5. Generate QA coverage

**From the UI:** Go to **Jira → Run Analysis**, enter a ticket ID (e.g. `BT-9367`), and click **Generate QA Coverage**.

**From the CLI:**

```bash
python run_qa.py BT-9367
```

---

## Web Dashboard

The dashboard is available at **http://localhost:8000** after starting the server.

### Login

All pages are protected. Log in with the password set in `ADMIN_PASSWORD` (`.env`).

Sessions persist for 7 days. Log out from the top-right menu.

### Pages

| Page | URL | What it does |
|---|---|---|
| **Dashboard** | `/` | Live stats — total reports, today's count, Jira pushed count. Quick analyze form. Recent reports list. |
| **QA Reports** | `/tickets` | Full list of all generated reports with search. Provider badge (Groq / Anthropic), Jira-pushed indicator. |
| **Report Detail** | `/tickets/{id}` | Full rendered markdown report for a single ticket. |
| **Run Analysis** | `/jira/analyze` | Enter a Jira ticket ID, run the full pipeline, view results inline. Optionally post to Jira. |
| **Webhooks** | `/jira/webhooks` | Webhook endpoint URL, setup guide, config form, and last-50 event log. |
| **Knowledge Base** | `/rag` | Manage GitHub repos and indexing. See Qdrant collection stats. Trigger Confluence/Jira/QA-docs indexing. |
| **Settings** | `/settings` | Edit all `.env` values from the browser. Per-section test-connection buttons. |

### Running Analysis

1. Navigate to **Jira → Run Analysis**
2. Enter a ticket ID — any Jira project key works (`BT-`, `BLT-`, `NLTS-`, etc.)
3. Tick **Post report to Jira** to push the report as a comment automatically
4. Click **Generate QA Coverage** — the page shows a spinner while the pipeline runs (~10–20 seconds)
5. On completion you'll see section counts (Functional, Validation, API, Risks, Missing) and a feature summary
6. View the full report under **QA Reports → [ticket]**

### Webhook Automation

Jira can trigger analysis automatically when a ticket reaches a specific status (e.g. "Ready For QA"):

1. Go to **Jira → Webhooks**
2. Copy the **Webhook Endpoint URL**
3. In Jira: Project Settings → Automation → New webhook → paste the URL, select **Issue Updated**, filter by JQL: `status changed to "Ready For QA"`
4. Set **Trigger Statuses** in the config form (comma-separated Jira status names) and save
5. Optionally set a **Webhook Secret** for HMAC-SHA256 signature verification

> **Local testing:** Use [ngrok](https://ngrok.com) to expose your local server: `ngrok http 8000`

### Settings

The Settings page lets you edit all credentials without touching the file system:

- Changes write directly to your `.env` file
- Secret fields (API keys, tokens) are masked — shown as `sk-an••••••••key`
- Each integration section has a **Test connection** button that validates the credentials live
- Saving reloads the config in-process — no server restart needed

### Knowledge Base Management

The **Knowledge Base** page manages what the RAG retriever knows:

**GitHub Repositories**
- Add any `org/repo` with a branch and collection type (backend or frontend)
- Click **Index** to clone, chunk, embed, and store in Qdrant — runs as a background job
- Job progress polls every 2.5 seconds; shows chunk count when done
- Delete a repo to remove it from the managed list (Qdrant vectors are not wiped — re-index to refresh)

**Other Sources**
- **Index Confluence Docs** — crawls all configured Confluence spaces
- **Index Jira History** — indexes resolved tickets as regression training data
- **Index QA Reports** — re-indexes `docs/qa_reports/` for the feedback loop

**Collection Stats** — five cards at the top show live Qdrant point counts for each collection.

---

## CLI Usage

The CLI works independently of the web server — no Postgres or web stack needed.

```bash
# Generate QA for any ticket
python run_qa.py BT-9367
python run_qa.py BLT-1043
python run_qa.py NLTS-201

# Re-index with options
python scripts/index_github.py --clean      # wipe + re-index all repos
python scripts/index_github.py --reclone    # force fresh git clone
python scripts/index_github.py ssr-bench    # index a single repo by name
```

### Claude Code slash command

If you use Claude Code, type in any conversation:

```
/qa BT-9367
```

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│           Web Dashboard  /  CLI run_qa.py  /  Webhook       │
└──────────────────────────┬──────────────────────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │         Step 1: Jira Fetch       │
          │  ticket + parent + AC + comments │
          └────────────────┬─────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │         Step 2: RAG Retrieval    │
          │  fastembed query → Qdrant search │
          │  5 collections × top-8 chunks    │
          └────────────────┬─────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │      Step 3: Context Builder     │
          │  GitHub code + Confluence docs + │
          │  ticket fields + parent AC       │
          └────────────────┬─────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │      Step 4: ONE LLM Call        │
          │  Claude Sonnet 4.6 (primary)     │
          │  Groq LLaMA 3.3-70B (free alt)   │
          └────────────────┬─────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │    Step 5: Format + Publish      │
          │  Markdown → docs/qa_reports/     │
          │  Saved to PostgreSQL             │
          │  ADF JSON → Jira comment         │
          │  (parent ticket if sub-task)     │
          └──────────────────────────────────┘
```

### Qdrant Collections

| Collection | Source | What's Indexed |
|---|---|---|
| `github_backend` | Backend repos (PHP, TypeScript) | Classes, functions, API routes, permission guards |
| `github_frontend` | Frontend repo (React/TypeScript) | Components, hooks, modals, UI state |
| `confluence_docs` | Confluence spaces | Business rules, SOPs, workflows, architecture docs |
| `qa_docs` | QA reports directory | Past test coverage for feedback loop |
| `jira_history` | Resolved Jira tickets | Historical bugs, past regression patterns |

### Chunking Strategy

Source code is **never** split by random token windows. It is chunked semantically:

| Language | Chunk unit |
|---|---|
| Python | `class` / `def` / `async def` blocks |
| TypeScript / JavaScript | `function` / `class` / `const` arrow functions / React components |
| PHP | `class` / `interface` / `trait` / `function` blocks |
| Markdown / RST | Heading sections (`##`, `###`) |
| YAML / JSON | Whole file (config files are small) |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Web framework | FastAPI + Jinja2 templates + Tailwind CSS CDN + Alpine.js |
| LLM reasoning | Anthropic Claude Sonnet 4.6 (primary) / Groq LLaMA 3.3-70B (free) |
| Embeddings | fastembed `BAAI/bge-small-en-v1.5` — local, no API key, 384 dims |
| Vector DB | Qdrant — local file mode (no Docker) or server mode |
| Database | PostgreSQL via asyncpg + SQLAlchemy 2.0 async ORM |
| Jira / Confluence | Atlassian REST API v3 (ADF format) |
| GitHub | GitPython (clone) + custom semantic chunker |
| Language | Python 3.11+ |

---

## Project Structure

```
ai_qa_intelligence_agent/
│
├── run_qa.py                        # CLI entry point
├── start.sh                         # One-command startup (WSL/Linux)
├── start_services.ps1               # One-command startup (Windows PowerShell — calls start.sh via WSL)
├── stop_services.ps1                # Stop all services
├── docker-compose.yml               # Full stack: app + postgres + qdrant + redis
│
├── app/
│   ├── config.py                    # All settings (reads .env)
│   ├── main.py                      # FastAPI app, auth middleware, route registration
│   │
│   ├── agents/
│   │   └── qa_agent.py              # Main pipeline orchestrator
│   │
│   ├── api/
│   │   ├── routes.py
│   │   └── endpoints/
│   │       ├── qa.py                # POST /qa/analyze
│   │       └── webhooks.py          # Jira webhook receiver
│   │
│   ├── db/
│   │   ├── models.py                # QAReport, GitHubRepo, IndexJob, WebhookEvent
│   │   └── session.py               # Async engine, get_db(), init_db()
│   │
│   ├── web/
│   │   ├── auth.py                  # In-memory session store
│   │   ├── flash.py                 # Cookie-based flash messages
│   │   ├── templates_config.py      # Jinja2Templates wrapper
│   │   ├── routes/
│   │   │   ├── auth.py              # GET/POST /login, POST /logout
│   │   │   ├── dashboard.py         # GET / — stats + recent reports
│   │   │   ├── tickets.py           # GET /tickets, GET /tickets/{id}
│   │   │   ├── settings.py          # GET/POST /settings, POST /settings/test/*
│   │   │   ├── rag.py               # GET/POST /rag, /rag/repos/*, /rag/index/*
│   │   │   └── jira_config.py       # GET/POST /jira/analyze, /jira/webhooks
│   │   └── templates/
│   │       ├── base.html            # Sidebar layout, flash, marked.js
│   │       ├── auth/login.html
│   │       ├── dashboard/index.html
│   │       ├── tickets/list.html
│   │       ├── tickets/detail.html
│   │       ├── settings/index.html
│   │       ├── rag/index.html
│   │       ├── jira/analyze.html
│   │       └── jira/webhooks.html
│   │
│   ├── integrations/
│   │   ├── jira/client.py
│   │   ├── confluence/client.py
│   │   └── github/client.py
│   │
│   ├── rag/
│   │   ├── retriever.py
│   │   ├── qdrant_factory.py
│   │   └── indexers/
│   │       ├── github_indexer.py
│   │       ├── confluence_indexer.py
│   │       ├── jira_indexer.py
│   │       └── qa_docs_indexer.py
│   │
│   ├── ai_context_builder/
│   │   └── builder.py
│   │
│   └── qa_engine/
│       ├── engine.py
│       ├── prompts.py
│       └── formatter.py
│
├── scripts/
│   ├── index_github.py
│   ├── index_confluence.py
│   ├── index_jira.py
│   ├── index_qa_docs.py
│   └── find_story.py
│
├── docs/
│   └── qa_reports/                  # Generated QA reports (Markdown)
│
├── .env.example
├── .gitignore
└── pyproject.toml
```

---

## Docker Setup

The project runs fully in Docker. One command starts the complete stack.

```bash
# WSL
bash start.sh

# Windows PowerShell
.\start_services.ps1

# Stop
docker compose down

# Stop + wipe all data (Postgres, Qdrant, Redis volumes)
docker compose down -v
```

**Logs:**
```bash
docker logs qa_app -f           # app logs (structured JSON)
docker logs qa_postgres         # postgres
docker logs qa_qdrant           # qdrant
docker logs qa_redis            # redis
```

**Health check:**
```bash
curl http://localhost:8083/health
# {"status":"ok","checks":{"app":"ok","postgres":"ok","qdrant":"ok","redis":"ok"}}
```

---

## Output Format

### Markdown report (`docs/qa_reports/`)

```markdown
# QA Intelligence Report — BT-9367

## Feature Summary
The enable/disable flow allows tenant Admins to deactivate/re-activate users
directly from the Self Admin page via PATCH /bench/users/{userId}...

## Functional Coverage
Verified clicking disable action on active user opens UserStatusConfirmationModal - PASS
Verified PATCH /bench/users/{userId} with { isEnabled: false } marks user disabled - PASS
...

## API Coverage
Verified PATCH /bench/users/{userId} returns 401 when token is missing - PASS
Verified PATCH /bench/users/{userId} returns 403 without admin-edit permission - PASS
...

## Risk Areas
[HIGH] Active session not invalidated synchronously — user stays logged in until JWT TTL
[MEDIUM] selfAdminDisableUsers Unleash flag only checked in UI, not API layer

## Missing Validations
Missing: No test for disabling the last active admin in a tenant — full lockout risk
```

### Jira comment (ADF)

Posted automatically as a structured Jira comment using Atlassian Document Format (API v3). If the ticket is a sub-task, the report is posted to the parent with a clickable child ticket reference at the top.

---

## LLM Provider Selection

| Provider | Key | Model | Cost | Quality |
|---|---|---|---|---|
| **Groq** (default if set) | `GROQ_API_KEY` | `llama-3.3-70b-versatile` | Free tier | Good |
| **Anthropic** | `ANTHROPIC_API_KEY` | `claude-sonnet-4-6` | Paid | Best |

Groq is used if `GROQ_API_KEY` is present. To force Anthropic, remove or clear `GROQ_API_KEY`.

**Groq free tier limits:** 12,000 tokens/request, 30 requests/minute.

---

## Environment Variables

See [`.env.example`](.env.example) for the full reference. All variables can also be edited from the **Settings** page in the web dashboard.

| Variable | Required | Description |
|---|---|---|
| `GROQ_API_KEY` | One of these | Free LLM via Groq |
| `ANTHROPIC_API_KEY` | One of these | Claude Sonnet via Anthropic |
| `JIRA_URL` | Yes | Your Jira Cloud base URL |
| `JIRA_EMAIL` | Yes | Jira account email |
| `JIRA_API_TOKEN` | Yes | Atlassian API token |
| `CONFLUENCE_URL` | Yes | Confluence base URL |
| `GITHUB_PAT` | Yes | GitHub personal access token (`repo:read`) |
| `QDRANT_PATH` | No | Local file mode path (default: `./qdrant_storage`) |
| `ADMIN_PASSWORD` | Yes | Web dashboard login password |
| `SECRET_KEY` | Yes | Session signing secret (generate with `secrets.token_hex(32)`) |
| `POSTGRES_URL` | No | PostgreSQL connection string (reports persist without it) |

---

## Roadmap

| Phase | Description | Status |
|---|---|---|
| **0.1** | CLI: `python run_qa.py TICKET` — full RAG + LLM pipeline | **Done** |
| **0.2** | Enterprise web dashboard — login, reports, settings, RAG management, Jira webhook | **Done** |
| **2** | Historical regression intelligence — learn from past bugs | Planned |
| **3** | Test script generation — Cypress / Playwright output | Planned |
| **4** | Autonomous QA platform with Slack integration | Planned |

---

## Contributing

1. Fork the repo
2. Copy `.env.example` to `.env` and fill in credentials
3. Run `bash start.sh` (WSL) or `.\start_services.ps1` (Windows)
4. Open `http://<WSL-IP>:8083` and log in
5. Index at least one GitHub repo from the Knowledge Base page
6. Test with a ticket ID in Run Analysis
7. Open a PR

---

## License

MIT
