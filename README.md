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

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    run_qa.py  /  POST /qa/analyze            │
└──────────────────────────┬──────────────────────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │         Step 1: Jira Fetch        │
          │  ticket + parent + AC + comments  │
          └────────────────┬─────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │         Step 2: RAG Retrieval     │
          │  fastembed query → Qdrant search  │
          │  5 collections × top-8 chunks     │
          └────────────────┬─────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │      Step 3: Context Builder      │
          │  GitHub code + Confluence docs +  │
          │  ticket fields + parent AC        │
          └────────────────┬─────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │      Step 4: ONE LLM Call         │
          │  Claude Sonnet 4.6 (primary)      │
          │  Groq LLaMA 3.3-70B (free alt)    │
          └────────────────┬─────────────────┘
                           │
          ┌────────────────▼─────────────────┐
          │    Step 5: Format + Publish       │
          │  Markdown → docs/qa_reports/      │
          │  ADF JSON → Jira comment          │
          │  (parent ticket if sub-task)      │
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
| LLM reasoning | Anthropic Claude Sonnet 4.6 (primary) / Groq LLaMA 3.3-70B (free) |
| Embeddings | fastembed `BAAI/bge-small-en-v1.5` — local, no API key, 384 dims |
| Vector DB | Qdrant — local file mode (no Docker) or server mode |
| Jira / Confluence | Atlassian REST API v3 (ADF format) |
| GitHub | GitPython (clone) + custom semantic chunker |
| API server | FastAPI + uvicorn (Phase 0.2 webhook server) |
| Database | PostgreSQL (Phase 0.2+) |
| Queue / Cache | Redis (Phase 0.2+) |
| Language | Python 3.11+ |

---

## Project Structure

```
ai_qa_intelligence_agent/
│
├── run_qa.py                        # CLI entry point
├── start_services.ps1               # Start Postgres + Qdrant + Redis (Docker)
├── stop_services.ps1                # Stop all services
├── docker-compose.yml               # Infrastructure services
│
├── app/
│   ├── config.py                    # All settings (reads .env)
│   ├── main.py                      # FastAPI app + /health endpoint
│   │
│   ├── agents/
│   │   └── qa_agent.py              # Main pipeline orchestrator
│   │
│   ├── api/
│   │   ├── routes.py
│   │   └── endpoints/
│   │       ├── qa.py                # POST /qa/analyze
│   │       └── webhooks.py          # Jira webhook receiver (Phase 0.2)
│   │
│   ├── integrations/
│   │   ├── jira/
│   │   │   ├── client.py            # JiraClient — ticket hierarchy + custom fields
│   │   │   └── utils.py             # fetch_ticket, push_qa_report, search_tickets
│   │   ├── confluence/
│   │   │   └── client.py            # ConfluenceClient — space + page fetcher
│   │   └── github/
│   │       └── client.py            # GitHub helpers (Phase 0.1)
│   │
│   ├── rag/
│   │   ├── retriever.py             # RAGRetriever — embed + Qdrant search
│   │   ├── qdrant_factory.py        # Local file mode vs server mode switch
│   │   └── indexers/
│   │       ├── github_indexer.py    # Clone repos → chunk → embed → Qdrant
│   │       ├── confluence_indexer.py
│   │       ├── jira_indexer.py
│   │       └── qa_docs_indexer.py
│   │
│   ├── ai_context_builder/
│   │   └── builder.py               # Consolidates Jira + RAG into LLM context
│   │
│   └── qa_engine/
│       ├── engine.py                # LLM call (Claude / Groq)
│       ├── prompts.py               # System + user prompt templates
│       └── formatter.py             # ADF (Jira) + Markdown output
│
├── scripts/
│   ├── index_github.py              # Index all GitHub repos
│   ├── index_confluence.py          # Index Confluence spaces
│   ├── index_jira.py                # Index Jira ticket history
│   ├── index_qa_docs.py             # Index past QA reports
│   ├── find_story.py                # Search Jira by JQL
│   └── test_*.py                    # Integration smoke tests
│
├── docs/
│   └── qa_reports/                  # Generated QA reports (Markdown)
│
├── .env.example                     # Environment template
├── .gitignore
└── pyproject.toml
```

---

## Quick Start

### Prerequisites

- Python 3.11+
- A Jira Cloud workspace with API token
- GitHub PAT with `repo:read` scope
- One of: Groq API key (free) or Anthropic API key

### 1. Clone and install

```bash
git clone https://github.com/your-org/ai-qa-intelligence-agent.git
cd ai-qa-intelligence-agent
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt # or: pip install -e .
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your credentials:

```env
# Choose your LLM (Groq is free — get key at console.groq.com)
GROQ_API_KEY=gsk_...

# Jira (get token at id.atlassian.com → Security → API tokens)
JIRA_URL=https://your-org.atlassian.net
JIRA_EMAIL=you@your-org.com
JIRA_API_TOKEN=ATATT3x...

# Confluence (same Atlassian token works)
CONFLUENCE_URL=https://your-org.atlassian.net/wiki

# GitHub (repo:read scope)
GITHUB_PAT=ghp_...

# Qdrant — local file mode (no Docker needed)
QDRANT_PATH=./qdrant_storage
```

### 3. Index your knowledge base

Run these once (or re-run when repos/docs are updated):

```bash
# Index GitHub repositories (clones + semantic chunks + embeddings)
python scripts/index_github.py

# Index Confluence documentation
python scripts/index_confluence.py

# Index past QA reports (feedback loop)
python scripts/index_qa_docs.py

# Index historical Jira tickets
python scripts/index_jira.py
```

Each indexer stores embeddings in `./qdrant_storage/` locally — no Docker required.

### 4. Generate QA coverage

```bash
python run_qa.py BT-9367
```

That's it. The pipeline will:
1. Fetch ticket BT-9367 and its parent from Jira
2. Retrieve related code + docs from local Qdrant
3. Build context and call the LLM once
4. Save `docs/qa_reports/BT-9367_qa_coverage.md`
5. Post the report to Jira (parent ticket if sub-task, with child reference link)

---

## Usage

### CLI — generate QA for any ticket

```bash
python run_qa.py BT-9367
python run_qa.py BLT-1043
python run_qa.py NLTS-201
python run_qa.py "ticket: BT-9357"      # free-form input — ticket ID is parsed
```

### Claude Code slash command

If you use Claude Code, type in any conversation:

```
/qa BT-9367
```

### Re-index GitHub with clean slate

```bash
python scripts/index_github.py --clean     # drop old data + re-index
python scripts/index_github.py --reclone   # force fresh git clone
python scripts/index_github.py ssr-bench   # index a single repo
```

### Start Docker infrastructure (optional)

Only needed for the full webhook server. The CLI (`run_qa.py`) works without Docker.

```powershell
.\start_services.ps1              # start Postgres + Qdrant + Redis
.\stop_services.ps1               # stop all
.\stop_services.ps1 -Clean        # stop + wipe volumes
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

Posted automatically as a structured Jira comment using Atlassian Document Format (API v3). Compatible with all Jira plugins including Checklists. If the ticket is a sub-task, the report is posted to the parent with a clickable child ticket reference at the top.

---

## LLM Provider Selection

The engine auto-selects based on which key is set in `.env`:

| Provider | Key | Model | Cost | Quality |
|---|---|---|---|---|
| **Groq** (default if set) | `GROQ_API_KEY` | `llama-3.3-70b-versatile` | Free tier | Good |
| **Anthropic** | `ANTHROPIC_API_KEY` | `claude-sonnet-4-6` | Paid | Best |

Groq is used if `GROQ_API_KEY` is present, regardless of whether an Anthropic key also exists. To force Anthropic, remove or clear `GROQ_API_KEY`.

**Groq free tier limits:** 12,000 tokens/request, 30 requests/minute. The pipeline is designed to stay within these limits by default.

---

## Indexing Reference

| Script | Collection | Re-run when |
|---|---|---|
| `scripts/index_github.py` | `github_backend`, `github_frontend` | New code merged to main |
| `scripts/index_confluence.py` | `confluence_docs` | New Confluence pages added |
| `scripts/index_jira.py` | `jira_history` | Weekly — picks up resolved tickets |
| `scripts/index_qa_docs.py` | `qa_docs` | After generating new QA reports |

---

## Environment Variables

See [`.env.example`](.env.example) for the full reference with descriptions.

| Variable | Required | Description |
|---|---|---|
| `GROQ_API_KEY` | One of these | Free LLM via Groq |
| `ANTHROPIC_API_KEY` | One of these | Claude Sonnet via Anthropic |
| `JIRA_URL` | Yes | Your Jira Cloud base URL |
| `JIRA_EMAIL` | Yes | Jira account email |
| `JIRA_API_TOKEN` | Yes | Atlassian API token |
| `CONFLUENCE_URL` | Yes | Confluence base URL |
| `GITHUB_PAT` | Yes | GitHub personal access token |
| `QDRANT_PATH` | No | Local file mode path (default: `./qdrant_storage`) |
| `POSTGRES_URL` | Phase 0.2+ | PostgreSQL connection string |
| `REDIS_URL` | Phase 0.2+ | Redis connection string |

---

## Roadmap

| Phase | Description | Status |
|---|---|---|
| **0.1** | CLI: `python run_qa.py TICKET` — full RAG + LLM pipeline | **Done** |
| **0.2** | Jira webhook automation — auto-trigger on "Ready For QA" status | Planned |
| **2** | Historical regression intelligence — learn from past bugs | Planned |
| **3** | Test script generation — Cypress / Playwright output | Planned |
| **4** | Autonomous QA platform with Slack integration | Planned |

---

## Contributing

1. Fork the repo
2. Copy `.env.example` to `.env` and fill in credentials
3. Run `python scripts/index_github.py` to build local knowledge base
4. Test with `python run_qa.py YOUR-TICKET-ID`
5. Open a PR

---

## License

MIT
