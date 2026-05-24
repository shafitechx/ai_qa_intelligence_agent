# AI QA Intelligence Agent

**Version 0.2.0** — Organizational knowledge-aware QA platform for enterprise software teams.

Give it a Jira ticket ID. It reads your codebase, Confluence docs, and ticket history, generates structured, risk-scored test coverage, and posts the report directly to Jira — in under 20 seconds.

---

## How It Works

There are two ways to trigger the system. Both run the exact same pipeline.

**Option 1 — Manual:** Enter a Jira ticket ID in the web UI, CLI, or REST API.

**Option 2 — Automatic (Webhook):** Configure Jira to POST to the agent when a ticket reaches a specific status (e.g. "Ready For QA"). Jira sends the full issue event to the agent, which extracts the ticket ID and status, checks it against your configured trigger statuses, and runs the pipeline automatically in the background. The QA report appears on the Jira ticket within 20 seconds — zero manual steps.

### The 5-Step Pipeline

```
Jira Ticket ID
      │
      ├─ Step 1: Fetch ticket + parent AC + epic + comments  (~1–2s)
      │
      ├─ Step 2: RAG retrieval — 5 Qdrant collections        (~2–4s)
      │          github_backend · github_frontend
      │          confluence_docs · qa_docs · jira_history
      │
      ├─ Step 3: Build unified AI context                    (<0.5s)
      │          Code + docs + ticket + history combined
      │
      ├─ Step 4: ONE LLM call                                (~6–12s)
      │          Groq LLaMA 3.3-70B (free) or
      │          Anthropic Claude Sonnet 4.6 (paid)
      │          9-step Principal QA Architect framework
      │          P0/P1/P2/P3 priority-tiered output
      │
      └─ Step 5: Format + Publish                            (<0.5s)
                 Markdown → docs/qa_reports/
                 ADF comment → Jira (parent ticket if sub-task)
                 Tokens + cost + duration → PostgreSQL
```

---

## Quick Start

### Prerequisites

- Docker Desktop with WSL2 integration enabled
- Jira Cloud workspace with API token
- GitHub PAT with `repo:read` scope
- One of: Groq API key (free) or Anthropic API key

### 1. Clone and configure

```bash
git clone https://github.com/your-org/ai-qa-intelligence-agent.git
cd ai-qa-intelligence-agent
cp .env.example .env
```

Minimum required in `.env`:

```env
# LLM — Groq is free, Anthropic is higher quality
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

# Dashboard login
ADMIN_PASSWORD=your-secure-password
SECRET_KEY=  # python -c "import secrets; print(secrets.token_hex(32))"
```

### 2. Start the full stack

```bash
# WSL / Linux
bash start.sh

# Windows PowerShell
.\start_services.ps1
```

Both commands build the Docker image, start all services, wait for health checks, and print the access URL.

> **First run:** 3–5 minutes (Docker image build). Subsequent starts: ~15 seconds.

### 3. Open the dashboard

The startup script prints your access URL (WSL IP on Windows):

```
http://<WSL-IP>:8083
```

Log in with the `ADMIN_PASSWORD` from your `.env`.

> **Why WSL IP?** Containers use host networking in WSL2. Use the printed WSL IP — `localhost` is unreliable for host-networked containers on Windows.

### 4. Index your knowledge base

Go to **Knowledge Base** in the sidebar:

1. **Add Repo** → enter `org/repo-name`, select backend or frontend, save
2. **Index** next to each repo — chunks and embeds the code into Qdrant
3. **Index Confluence Docs** — crawls configured spaces
4. **Index Jira History** — embeds resolved tickets as regression signals
5. **Index QA Reports** — re-indexes `docs/qa_reports/` for the feedback loop

Or run the scripts directly:

```bash
python scripts/index_github.py
python scripts/index_confluence.py
python scripts/index_jira.py
python scripts/index_qa_docs.py
```

### 5. Generate QA coverage

**Web UI:** Dashboard → Run Analysis → enter ticket ID → Generate QA Coverage

**CLI:**
```bash
python run_qa.py BT-9367
```

**REST API:**
```bash
curl -X POST http://localhost:8083/qa/analyze \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "BT-9367", "post_to_jira": true}'
```

---

## Port Map

| Service  | Host Port | Notes |
|----------|-----------|-------|
| App      | **8083**  | Web dashboard + API |
| Postgres | 5433      | Maps container 5432 |
| Qdrant   | 6333      | Dashboard: `http://localhost:6333/dashboard` |
| Redis    | 6380      | Maps container 6379 |

---

## Web Dashboard

| Page | URL | What it does |
|------|-----|--------------|
| **Dashboard** | `/` | Stats (total, today, Jira-pushed, cost, tokens), recent reports, quick analyze |
| **QA Reports** | `/tickets` | All generated reports — provider badge, token counts, cost column, search |
| **Report Detail** | `/tickets/{id}` | Full rendered QA report with risk tables, priority distribution, metadata |
| **Run Analysis** | `/jira/analyze` | Enter ticket ID, run pipeline, view results inline |
| **Webhooks** | `/jira/webhooks` | Endpoint URL, Jira automation setup guide, event log |
| **Knowledge Base** | `/rag` | Add GitHub repos, trigger indexing, live Qdrant collection stats |
| **Settings** | `/settings` | Edit all `.env` credentials from the browser, test connections, edit system prompt |

---

## Webhook Automation

Jira triggers analysis automatically when a ticket reaches a target status:

1. Go to **Jira → Webhooks** in the dashboard — copy the **Webhook Endpoint URL**
2. In Jira: Project Settings → Automation → New Rule → Issue transitioned
3. Set condition: status changed to "Ready For QA"
4. Action: Send web request → paste the endpoint URL
5. In the agent's **Webhooks** page: set `JIRA_TRIGGER_STATUSES` (e.g. `Ready For QA,QA Review`)
6. Optional: set a **Webhook Secret** — the agent verifies HMAC-SHA256 signatures

Every matched event runs the full pipeline in the background and posts the QA report to Jira automatically. Every event (matched or not) is logged.

> **Local testing:** Use [ngrok](https://ngrok.com) to expose your local server: `ngrok http 8083`

---

## Settings & System Prompt

The **Settings** page lets you edit all `.env` credentials without touching the file system:

- Secret fields are masked (`sk-an••••1234`) with a show/hide toggle
- Each integration section has a **Test connection** button that validates live
- Changes write to `.env` and reload the config in-process — no restart needed

The **QA System Prompt** editor (bottom of Settings) lets you edit the AI's reasoning framework directly from the browser:

- Changes persist to `config/system_prompt.txt` (Docker volume-mounted — survives rebuilds)
- Every analysis reads the file fresh — no container restart needed
- **Reset to default** restores the built-in 9-step Principal QA Architect framework

---

## Token & Cost Tracking

Every report stores the exact token counts and calculated cost:

| Provider | Model | Input | Output | Avg cost/ticket |
|----------|-------|-------|--------|----------------|
| **Groq** | llama-3.3-70b-versatile | Free | Free | **$0.00** |
| **Anthropic** | claude-sonnet-4-6 | $3.00/MTok | $15.00/MTok | **~$0.097** |

Token counts come directly from the API response object — the same counts the provider uses for billing. Cost is calculated as:

```
cost = (input_tokens / 1,000,000 × input_rate) + (output_tokens / 1,000,000 × output_rate)
```

Visible on: dashboard total, reports list per-report, report detail full precision.

---

## QA Intelligence Framework

Output quality is driven by a **9-step Principal QA Architect system prompt** — a structured reasoning framework, not a generic instruction.

### Feature Classification
Before writing any tests, the model classifies the ticket into one of six types with calibrated test budgets:

| Type | Category | Budget |
|------|----------|--------|
| TYPE A | Display / UI Component | 20–35 tests |
| TYPE B | Simple Form / CRUD | 30–50 tests |
| TYPE C | Multi-Step Workflow | 50–75 tests |
| TYPE D | Integration / Orchestration | 70–100 tests |
| TYPE E | Migration / Deprecation | 40–70 tests |
| TYPE F | Critical Security / Payment | 80–120 tests |

### Risk Score
Each ticket is scored 0–50 across: data loss potential, security impact, user impact %, rollback complexity, integration complexity. High-risk tickets use the upper end of the budget range.

### Priority Distribution
Tests are allocated across four tiers:

| Priority | Share | Focus |
|----------|-------|-------|
| **P0 Blocker** | 25–30% | Happy path + critical failures |
| **P1 High** | 35–45% | Edge cases, error handling, regressions |
| **P2 Medium** | 20–25% | Secondary regressions, observability |
| **P3 Low** | 5–15% | Nice-to-have edge cases |

### Built-in Quality Controls
- **7 consolidation rules** — responsive layouts → one test, API errors → two tests max
- **Scope boundaries** — frontend and backend responsibility are explicitly separated
- **Evidence labeling** — CONFIRMED / INFERRED / SPECULATIVE on every test
- **Jira ticket guard** — LLM calls blocked for any ID that doesn't match real Jira key format
- **Mandatory self-review** — budget, distribution, and scope checked before JSON is output
- **Test status lifecycle** — all tests start `DESIGNED`; `EXECUTED - PASS` requires human evidence

---

## RAG: 5 Qdrant Collections

| Collection | Source | Purpose |
|------------|--------|---------|
| `github_backend` | Backend repos (PHP, TypeScript) | API handlers, permission guards, service logic |
| `github_frontend` | Frontend repos (React/TypeScript) | Components, hooks, modals, feature flags |
| `confluence_docs` | Confluence spaces | Business rules, SOPs, architectural decisions |
| `qa_docs` | `docs/qa_reports/` | Past QA coverage — feedback loop |
| `jira_history` | Resolved tickets | Historical bugs, regression patterns |

**Semantic chunking** — code is split by class/function/component boundaries, not token windows. Embeddings use `fastembed BAAI/bge-small-en-v1.5` (384 dims, runs locally, zero API cost).

---

## LLM Provider Selection

| Provider | Key | Model | Cost | Notes |
|----------|-----|-------|------|-------|
| **Groq** (default if key set) | `GROQ_API_KEY` | llama-3.3-70b-versatile | Free tier | Good quality, fast |
| **Anthropic** | `ANTHROPIC_API_KEY` | claude-sonnet-4-6 | ~$0.097/ticket | Highest quality |

Groq is used when `GROQ_API_KEY` is present. To use Anthropic, remove or clear `GROQ_API_KEY`.

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Web framework | FastAPI + Jinja2 + Tailwind CSS (CDN) + Alpine.js |
| LLM | Anthropic Claude Sonnet 4.6 / Groq LLaMA 3.3-70B |
| Embeddings | fastembed `BAAI/bge-small-en-v1.5` — local, no API key |
| Vector DB | Qdrant (local file or server mode) |
| Database | PostgreSQL 16 via asyncpg + SQLAlchemy 2.0 async |
| Cache | Redis 7 |
| Jira / Confluence | Atlassian REST API v3 (ADF format comments) |
| Code indexing | GitPython + custom semantic chunker |
| Language | Python 3.11+ |
| Deployment | Docker Compose (app + postgres + qdrant + redis) |

---

## Docker Commands

```bash
# Start everything
bash start.sh              # WSL/Linux
.\start_services.ps1       # Windows PowerShell

# Stop
docker compose down

# Stop and wipe all data volumes
docker compose down -v

# Logs
docker logs qa_app -f      # app (structured JSON)
docker logs qa_postgres    # postgres
docker logs qa_qdrant      # qdrant
docker logs qa_redis       # redis

# Health check
curl http://localhost:8083/health
# → {"status":"ok","checks":{"app":"ok","postgres":"ok","qdrant":"ok","redis":"ok"},"version":"0.2.0"}
```

---

## Environment Variables

All variables can be edited from the **Settings** page in the dashboard. See `.env.example` for the full reference.

| Variable | Required | Description |
|----------|----------|-------------|
| `GROQ_API_KEY` | One of these | Free LLM via Groq |
| `ANTHROPIC_API_KEY` | One of these | Claude Sonnet via Anthropic |
| `JIRA_URL` | Yes | Jira Cloud base URL |
| `JIRA_EMAIL` | Yes | Jira account email |
| `JIRA_API_TOKEN` | Yes | Atlassian API token |
| `JIRA_TRIGGER_STATUSES` | No | Comma-separated statuses that trigger webhook (default: `Ready For QA,QA Review`) |
| `JIRA_WEBHOOK_SECRET` | No | HMAC-SHA256 secret for webhook signature verification |
| `CONFLUENCE_URL` | Yes | Confluence base URL |
| `CONFLUENCE_API_TOKEN` | No | Confluence token (falls back to Jira token if not set) |
| `GITHUB_PAT` | Yes | GitHub PAT with `repo:read` scope |
| `QDRANT_PATH` | No | Local file mode path (leave empty to use server mode) |
| `QDRANT_URL` | No | Qdrant server URL (default: `http://localhost:6333`) |
| `POSTGRES_URL` | No | PostgreSQL connection string |
| `REDIS_URL` | No | Redis connection string |
| `ADMIN_PASSWORD` | Yes | Web dashboard login password |
| `SECRET_KEY` | Yes | Session signing key — generate with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `APP_PORT` | No | App port (default: 8000; Docker override: 8083) |
| `LOG_LEVEL` | No | Logging level (default: INFO) |

---

## Project Structure

```
ai_qa_intelligence_agent/
├── app/
│   ├── config.py                     # All settings (Pydantic BaseSettings)
│   ├── main.py                       # FastAPI app, auth middleware, startup
│   ├── agents/qa_agent.py            # Main pipeline orchestrator
│   ├── api/endpoints/
│   │   ├── qa.py                     # POST /qa/analyze
│   │   └── webhooks.py               # POST /webhooks/jira
│   ├── db/
│   │   ├── models.py                 # QAReport, GitHubRepo, IndexJob, WebhookEvent
│   │   └── session.py                # Async engine, migrations
│   ├── integrations/
│   │   ├── jira/                     # Jira REST API v3 client
│   │   ├── confluence/               # Confluence REST API client
│   │   └── github/                   # GitHub client
│   ├── rag/
│   │   ├── retriever.py              # RAG query across 5 collections
│   │   ├── qdrant_factory.py         # Qdrant client (local or server)
│   │   └── indexers/                 # Semantic chunkers (GitHub, Confluence, Jira, QA docs)
│   ├── ai_context_builder/builder.py # Consolidates Jira + RAG → LLM context
│   ├── qa_engine/
│   │   ├── engine.py                 # LLM call, cost calculation, JSON parsing
│   │   ├── prompts.py                # System prompt management (default + custom)
│   │   └── formatter.py              # Markdown + ADF output formatters
│   └── web/
│       ├── routes/                   # Dashboard, tickets, settings, RAG, Jira, auth
│       └── templates/                # Jinja2 templates (Tailwind + Alpine.js)
├── scripts/
│   ├── index_github.py
│   ├── index_confluence.py
│   ├── index_jira.py
│   └── index_qa_docs.py
├── docs/
│   ├── POC_v0.2.0.md                 # POC: current system deep dive
│   ├── POC_v0.3.0.md                 # POC: two-agent architecture design
│   ├── architecture_evolution.md
│   ├── qa_skill_process.md
│   └── qa_review_agent_design.md
├── config/
│   └── .gitkeep                      # Mount point for system_prompt.txt (Docker volume)
├── tests/
│   └── test_health.py
├── .env.example
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
├── start.sh                          # One-command startup (WSL/Linux)
└── start_services.ps1                # One-command startup (Windows PowerShell)
```

---

## Roadmap

| Version | Description | Status |
|---------|-------------|--------|
| **v0.1** | CLI pipeline — full RAG + LLM + Jira posting | Done |
| **v0.2** | Enterprise web dashboard, webhook automation, token/cost tracking, prompt editor | **Current** |
| **v0.3** | Two-agent architecture: Groq skill-guided writer + Claude independent reviewer, versioned QA methodology | Designed |
| **v1.0** | Regression intelligence, test script generation (Cypress/Playwright), team analytics | Planned |

See [`docs/POC_v0.3.0.md`](docs/POC_v0.3.0.md) for the full v0.3.0 design.

---

## Contributing

1. Fork the repo
2. Copy `.env.example` → `.env` and fill in credentials
3. `bash start.sh` (WSL) or `.\start_services.ps1` (Windows)
4. Open `http://<WSL-IP>:8083` — log in
5. Index at least one GitHub repo from the Knowledge Base page
6. Test with a real ticket ID in Run Analysis
7. Open a PR

---

## License

MIT
