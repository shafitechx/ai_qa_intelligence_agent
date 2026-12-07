# AI QA Intelligence Agent

> Organizational knowledge-aware QA test coverage, generated from a single Jira ticket ID.

<p>
  <img alt="Python" src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white">
  <img alt="Qdrant" src="https://img.shields.io/badge/Qdrant-vector%20search-DC244C">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white">
  <img alt="Docker" src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white">
  <img alt="Status" src="https://img.shields.io/badge/version-0.2.0-blue">
</p>

Give it a Jira ticket ID. It reads your **codebase**, **Confluence docs**, and **ticket history**, generates structured **Frontend/Backend test coverage** (positive, negative, and edge cases), and posts the report straight back to Jira — in under 20 seconds, with **one LLM call**.

Every test case references a **real** endpoint, component, or business rule pulled from your organization's knowledge — not invented ones.

**~15s** to generate  ·  **20–50** structured test cases per ticket  ·  **1** LLM call  ·  **4** entry points (dashboard · CLI · REST API · Jira webhook)

<p align="center">
  <img src="docs/system_images/dashboard.png" alt="AI QA Intelligence Agent — dashboard" width="900">
</p>

---

## Table of Contents

- [Business Problem & Solution](#business-problem--solution)
- [Features](#features)
- [FDE Case Study](#fde-case-study)
- [Business Impact](#business-impact)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Architecture](#architecture)
- [Setup & run](#setup--run)
- [Environment variables (.env)](#environment-variables-env)
- [Usage](#usage)
- [Project structure](#project-structure)
- [End-to-end flow](#end-to-end-flow)
- [Security & limitations](#security--limitations)
- [Development](#development)
- [Future improvements](#future-improvements)
- [Documentation](#documentation)

---

## Business Problem & Solution

**The problem.** QA engineers spend significant time reviewing Jira tickets, understanding requirements, and manually preparing test coverage. The information they need is scattered across source code, technical documentation, and historical tickets. The result is repetitive work that slows QA preparation and increases the risk of missing important test scenarios.

**The solution.** AI QA Intelligence Agent connects these knowledge sources and generates structured, organization-aware test coverage from a single Jira ticket. It fits into the existing QA workflow — engineers review, refine, and publish the generated coverage directly back to Jira — rather than replacing their judgment.

| Pain point | How the agent addresses it |
|---------|--------------------|
| Writing test cases by hand takes hours per ticket | One LLM call produces 20–50 structured cases in ~15 seconds |
| AI tools hallucinate components that don't exist | RAG retrieval grounds every case in real code, docs, and tickets |
| Knowledge is siloed across Jira, Confluence, and GitHub | All three sources are consolidated into one context before generation |
| No way to improve test quality over time | 👍/👎 feedback on each case is fed back into future prompts as few-shot examples |
| Coverage has to be pasted back into Jira manually | Optional auto-post as a formatted Jira comment when a ticket hits "Ready For QA" |

---

## Features

- **🎯 One ticket → full coverage** — Frontend + Backend × Positive / Negative / Edge cases, plus risk areas and coverage gaps.
- **🧠 Grounded in your knowledge (RAG)** — retrieves related code, Confluence pages, and prior tickets from Qdrant, or reads code **live from GitHub** per ticket.
- **🔌 Multi-provider LLM** — Anthropic Claude, Groq (free tier), or any OpenAI-compatible endpoint (OpenAI, Together, OpenRouter, Ollama). Switchable from the dashboard.
- **🖥️ Web dashboard** — run analyses, browse/edit reports, manage connections, tune the system prompt, and view feedback insights.
- **⌨️ CLI** — `python run_qa.py BT-1234` for a one-shot run from the terminal.
- **🪝 Jira webhook auto-trigger** — generate and post coverage automatically when a ticket reaches a configured status.
- **👍 Feedback-driven learning** — per-test ratings become few-shot examples that steer future generations.
- **📋 QMetry integration** — push AI-generated test cases into QMetry.
- **🔐 Encrypted credentials at rest** — Jira/Confluence/GitHub and LLM keys are Fernet-encrypted in the database.

---

## FDE Case Study

How I approached this as the engineer responsible for delivering an end-to-end solution.

**Problem discovery.** Identified the repetitive effort in preparing QA test coverage and the difficulty of pulling together the engineering knowledge it depends on — requirements, source code, and historical context — which lives across separate systems.

**Solution design.** Designed a knowledge-aware AI workflow that combines Jira requirements, Confluence documentation, and GitHub source code to generate relevant, grounded test scenarios, with a human-in-the-loop review step before anything is published.

**Implementation.** Built the application with FastAPI, a RAG pipeline over Qdrant, PostgreSQL, and Redis, containerized with Docker — plus integrations for Jira, Confluence, GitHub, and QMetry, and a pluggable multi-provider LLM layer.

**Workflow integration.** Made the agent reachable through four entry points — web dashboard, CLI, REST API, and Jira webhook — so it slots into existing engineering workflows rather than replacing them.

**Validation.** Evaluated on real Jira tickets, with QA engineers reviewing the generated coverage and rating individual test cases through the built-in 👍/👎 feedback loop. *(Client and project details are confidential under contract.)* Their feedback confirmed the generated coverage is valid and useful in practice. A repeatable eval harness (`evals/`) scores output against a curated expectation set to catch regressions as the prompt evolves.

---

## Business Impact

**Workflow efficiency**
- Automates the preparation of structured QA test coverage.
- Removes most of the manual effort of gathering context from multiple engineering systems.
- Publishes coverage directly to Jira, keeping QA in one place.

**Performance**
- Generates 20–50 test cases in ~15 seconds.
- Completes the end-to-end pipeline in ~12–25 seconds per ticket.

**Quality & reliability**
- Grounds every test case in retrieved code, documentation, and ticket history.
- Covers positive, negative, and edge-case scenarios for both frontend and backend.
- Improves over time through a feedback loop that steers future generations.

> Validated qualitatively by QA engineers as valid and useful. Quantitative time-savings will be published once measured against a controlled manual baseline.

---

## Screenshots

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/system_images/run-analysis.png" alt="Run Analysis — generate coverage for a Jira ticket"><br>
      <b>Run Analysis</b> — drop in any Jira ticket ID and generate coverage.
    </td>
    <td width="50%" valign="top">
      <img src="docs/system_images/knowledge-base.png" alt="Knowledge Base — indexed RAG sources"><br>
      <b>Knowledge Base</b> — manage GitHub repos and index Confluence, Jira, and QA sources.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/system_images/settings-connections.png" alt="Settings — connections and credentials"><br>
      <b>Connections & Credentials</b> — Jira, Confluence, GitHub, Qdrant — encrypted at rest.
    </td>
    <td width="50%" valign="top">
      <img src="docs/system_images/settings-qa-engine.png" alt="Settings — QA engine system prompt and feedback"><br>
      <b>QA Engine</b> — edit the system prompt, version it, and view feedback-driven learnings.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/system_images/webhooks.png" alt="Jira webhooks — auto-trigger configuration"><br>
      <b>Jira Webhooks</b> — auto-trigger coverage on status changes, with HMAC verification.
    </td>
    <td width="50%" valign="top"></td>
  </tr>
</table>

---

## How it works

```
Jira ticket ID
      │
  1 · Fetch Jira ticket (+ parent, AC, comments, labels)
  2 · RAG retrieval — code + Confluence + ticket history
  3 · Build one unified AI context (budgeted per section)
  3.5 · Inject 👍/👎 feedback examples from past ratings
  4 · ONE LLM call  →  structured JSON test coverage
  5 · Persist report (PostgreSQL + Markdown file)
  6 · Post formatted comment to Jira (optional)
      │
      ▼
Frontend + Backend  ×  Positive / Negative / Edge  ·  Risks  ·  Gaps
```

Total time: **~12–25 seconds** per ticket.

---

## Architecture

Server-rendered FastAPI app (no separate frontend build) backed by PostgreSQL, Qdrant, and Redis — all orchestrated with Docker Compose.

```
┌─────────────────────────── Docker Compose ───────────────────────────┐
│                                                                       │
│   ┌──────────────────────────── qa_app ───────────────────────────┐  │
│   │  FastAPI + Jinja2 (SSR)                                        │  │
│   │  ├─ Web dashboard  ├─ REST API  ├─ Jira webhook receiver       │  │
│   │  ├─ QA engine (LLM call, cost tracking, JSON parsing)          │  │
│   │  ├─ RAG retriever (fastembed → Qdrant)  +  live GitHub reader  │  │
│   │  └─ Integrations: Jira · Confluence · GitHub · QMetry          │  │
│   └───────────────┬──────────────┬──────────────┬─────────────────┘  │
│                   │              │              │                     │
│            ┌──────▼─────┐ ┌──────▼─────┐ ┌──────▼─────┐               │
│            │ PostgreSQL │ │   Qdrant   │ │   Redis    │               │
│            │  reports,  │ │  vector    │ │  cache /   │               │
│            │  feedback  │ │  search    │ │  queue     │               │
│            └────────────┘ └────────────┘ └────────────┘               │
└───────────────────────────────────────────────────────────────────────┘
        │                    │                    │
   Anthropic / Groq /   GitHub · Jira ·      Embeddings run
   OpenAI-compatible    Confluence · QMetry  locally (fastembed)
```

| Layer | Technology |
|-------|-----------|
| Web / API | FastAPI 0.115+ (async), Jinja2 SSR, Tailwind + Alpine.js (CDN) |
| Database | PostgreSQL 16 via SQLAlchemy 2.0 async (`asyncpg`) |
| Vector search | Qdrant (server or local file mode) |
| Embeddings | `fastembed` · `BAAI/bge-small-en-v1.5` — local, no API cost |
| Cache / queue | Redis 7 |
| LLM | Anthropic Claude · Groq · any OpenAI-compatible endpoint |
| Integrations | Atlassian REST v3 (Jira/Confluence), PyGithub, QMetry API |

For the full deep-dive (data model, RAG internals, request flows, security model), see **[ARCHITECTURE.md](ARCHITECTURE.md)**.

---

## Setup & run

You only need two things: **Docker** and **one LLM API key**. Everything else (database, vector store, cache, embeddings) runs inside Docker — nothing to install.

### Prerequisites

| You need | Why | Where to get it |
|----------|-----|-----------------|
| **Docker + Docker Compose** | Runs the whole stack | [Docker Desktop](https://www.docker.com/products/docker-desktop/) or [Colima](https://github.com/abiosoft/colima) |
| **One LLM API key** | Generates the test coverage | [Groq](https://console.groq.com) *(free)* or [Anthropic](https://console.anthropic.com/settings/keys) |
| *(optional)* Jira / Confluence token, GitHub PAT | Real retrieval + auto-posting | [Jira token](https://id.atlassian.com/manage-profile/security/api-tokens) · [GitHub PAT](https://github.com/settings/tokens) |

### Step 1 — Get the code

```bash
git clone https://github.com/shafi-rahman/ai_qa_intelligence_agent.git
cd ai_qa_intelligence_agent
```

### Step 2 — Create your `.env`

```bash
cp .env.example .env
```

Generate the two security keys and copy each line into your `.env`:

```bash
python -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32))"
python -c "import secrets; print('CREDENTIAL_ENC_KEY=' + secrets.token_hex(32))"
```

Then open `.env` and fill in the **minimum to boot** — a login password and one LLM key:

```ini
# ── Required ──────────────────────────────────────────────
ADMIN_PASSWORD=pick-a-login-password
SECRET_KEY=<paste generated value>
CREDENTIAL_ENC_KEY=<paste generated value>

# ── One LLM key (Groq is free) ────────────────────────────
GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxx
# …or use Anthropic instead:
# ANTHROPIC_API_KEY=sk-ant-xxxxxxxxxxxx
```

That's all you need to log in and run. Add Jira / GitHub / Confluence keys later (see [Environment variables](#environment-variables-env)) to unlock real retrieval and Jira auto-posting — or paste them in the dashboard under **Settings → Connections** (stored encrypted).

> ⚠️ Set `CREDENTIAL_ENC_KEY` **before the first run and never change it** — it decrypts the credentials saved in the database.

### Step 3 — Start it

```bash
./start.sh
```

This builds the image, starts all services, restores seed data from `_backup/` if present, and waits until everything is healthy. (Prefer raw Compose? `docker compose up --build -d`.)

> First run builds the image and downloads the embedding model — give it a few minutes. Later runs start in seconds.

### Step 4 — Open it

| What | URL |
|------|-----|
| **App (log in here)** | **http://localhost:8083** |
| Health check | http://localhost:8083/health |
| Qdrant dashboard | http://localhost:6333/dashboard |

Log in with the `ADMIN_PASSWORD` from your `.env`. Done. 🎉

### Everyday commands

```bash
docker compose ps                 # see what's running
docker compose logs -f app        # follow the app logs
docker compose down               # stop (keeps your data)
docker compose up -d              # start again
docker compose up --build -d app  # rebuild just the app after code changes
docker compose down -v            # stop AND wipe all data (destructive)
```

> **Port already in use?** Default host ports are `8083` (app), `5433` (Postgres), `6333` (Qdrant), `6380` (Redis). If another app owns them, create a `docker-compose.override.yml` remapping the published ports — the app talks to its services over Compose's internal network, so only host-side ports change.

---

## Environment variables (.env)

Everything is configured in `.env` (full annotated template: [`.env.example`](.env.example)). Only the **Required** rows and **one LLM key** are needed to boot; the rest unlock integrations and can also be set later from **Settings → Connections** in the dashboard (encrypted at rest).

**Required to boot**

| Variable | Description |
|----------|-------------|
| `ADMIN_PASSWORD` | Password you use to log in to the dashboard |
| `SECRET_KEY` | Signs session cookies — generate with the command above |
| `CREDENTIAL_ENC_KEY` | Encrypts credentials stored in the DB — **set once, never rotate** |

**LLM provider** *(set at least one)*

| Variable | Description |
|----------|-------------|
| `GROQ_API_KEY` | Groq key (free tier). Takes priority over Anthropic when set |
| `GROQ_MODEL` | Groq model (default `llama-3.3-70b-versatile`) |
| `ANTHROPIC_API_KEY` | Anthropic Claude key |
| `CLAUDE_MODEL` | Claude model (default `claude-sonnet-4-6`) |

**Integrations** *(optional — enable what you need)*

| Variable | Description |
|----------|-------------|
| `JIRA_URL` · `JIRA_EMAIL` · `JIRA_API_TOKEN` | Fetch tickets and post QA comments back to Jira |
| `JIRA_TRIGGER_STATUSES` | Statuses that auto-trigger analysis (comma-separated) |
| `JIRA_WEBHOOK_SECRET` | HMAC secret to verify incoming Jira webhooks |
| `CONFLUENCE_URL` · `CONFLUENCE_API_TOKEN` | Index Confluence docs (token defaults to the Jira token) |
| `GITHUB_PAT` | GitHub PAT (`repo:read`) to retrieve real code |
| `QMETRY_API_KEY` · `QMETRY_PROJECT_KEY` | Push generated test cases into QMetry |

**Advanced** *(sensible defaults — change only if needed)*

| Variable | Default | Description |
|----------|---------|-------------|
| `APP_PORT` | `8083` | Port the app listens on |
| `CODE_RETRIEVAL_MODE` | `live` | `live` (read GitHub per ticket) or `qdrant` (pre-indexed) |
| `QDRANT_URL` / `QDRANT_PATH` | server | Qdrant server URL, or a local file path for serverless mode |
| `POSTGRES_URL` · `REDIS_URL` | Docker | Connection strings (preset for Docker) |
| `QA_API_KEY` | empty | If set, required as `X-API-Key` on the REST API |
| `ALLOWED_ORIGINS` | localhost | Comma-separated CORS allow-list |

---

## Usage

### Web dashboard

1. Go to http://localhost:8083 and log in.
2. **Dashboard** → enter a ticket ID in *Quick Analysis* → run.
3. **Tickets** → open a report to view/edit it, rate test cases (👍/👎), or push it to Jira.
4. **Knowledge Base** → add GitHub repos and trigger indexing.
5. **Settings** → manage connections, switch LLM provider, and edit the system prompt.

### CLI

```bash
# Inside the running container (service name is "app"):
docker compose exec app python run_qa.py BT-1234          # generate + save report
docker compose exec app python run_qa.py BT-1234 --post   # also post to Jira

# Accepts any project-key format, and free-form text:
docker compose exec app python run_qa.py "QA ticket: NLTS-001"
```

Reports are written to `docs/qa_reports/{TICKET}_qa_coverage.md`.

### REST API

```bash
curl -X POST http://localhost:8083/qa/analyze \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $QA_API_KEY" \
  -d '{"ticket_id": "BT-1234", "post_to_jira": true}'
```

`X-API-Key` is required only if `QA_API_KEY` is set in `.env`.

### Jira webhook (auto-trigger)

Point a Jira automation rule at `POST /webhooks/jira`. When a ticket's status matches `JIRA_TRIGGER_STATUSES`, the pipeline runs in the background and posts coverage within ~20 seconds. Set `JIRA_WEBHOOK_SECRET` to require HMAC-signed requests.

---

## Project structure

```
ai_qa_intelligence_agent/
│
├── app/                            # ── Application code ──────────────────────
│   ├── main.py                     # FastAPI app: middleware, routing, startup, /health
│   ├── config.py                   # pydantic-settings — loads & validates .env
│   │
│   ├── api/                        # Public REST API
│   │   ├── routes.py               # Router wiring
│   │   └── endpoints/
│   │       ├── qa.py               # POST /qa/analyze
│   │       └── webhooks.py         # POST /webhooks/jira (auto-trigger)
│   │
│   ├── web/                        # Server-rendered dashboard
│   │   ├── auth.py                 # Session login / cookie handling
│   │   ├── flash.py                # Flash messages
│   │   ├── routes/                 # dashboard · tickets · rag · settings · jira_config · qmetry
│   │   └── templates/              # Jinja2 pages (base, auth, dashboard, tickets, rag, settings, jira)
│   │
│   ├── agents/
│   │   └── qa_agent.py             # Orchestrates the full pipeline end to end
│   │
│   ├── qa_engine/                  # The "brain"
│   │   ├── engine.py               # The single LLM call + cost/usage tracking
│   │   ├── llm_providers.py        # Anthropic · Groq · OpenAI-compatible providers
│   │   ├── prompts.py              # System + user prompt builders
│   │   ├── prompt_versions.py      # Versioned system-prompt history
│   │   ├── formatter.py            # Result → Markdown / Jira ADF
│   │   ├── feedback_learner.py     # Turns 👍/👎 ratings into few-shot examples
│   │   └── credentials.py          # Hydrate settings from encrypted DB credentials
│   │
│   ├── rag/                        # Retrieval-augmented generation
│   │   ├── retriever.py            # Embed query → search Qdrant → rank chunks
│   │   ├── live_code.py            # Read code live from GitHub per ticket
│   │   ├── qdrant_factory.py       # Qdrant client (server or local-file mode)
│   │   ├── query_utils.py          # Query building helpers
│   │   └── indexers/               # github · confluence · jira · qa_docs indexers
│   │
│   ├── ai_context_builder/
│   │   └── builder.py              # Merge ticket + RAG chunks into one budgeted context
│   │
│   ├── integrations/               # External system clients
│   │   ├── jira/                   # client · ac_parser · utils
│   │   ├── confluence/             # client
│   │   ├── github/                 # client
│   │   └── qmetry/                 # client · test_cases
│   │
│   ├── security/
│   │   └── crypto.py               # Fernet encryption for stored credentials
│   │
│   └── db/
│       ├── models.py               # SQLAlchemy models (reports, feedback, repos, jobs, events)
│       └── session.py              # Async engine + init_db()
│
├── scripts/                        # CLI indexers + connection test scripts
├── config/system_prompt.txt        # Active (editable) QA system prompt
├── docs/                           # ARCHITECTURE.md, specs, system_images/, qa_reports/
├── tests/                          # pytest suite
│
├── run_qa.py                       # CLI entry point (python run_qa.py BT-1234)
├── start.sh                        # One-command setup (build · restore · health-wait)
├── backup.sh                       # Back up DB + vectors
├── docker-compose.yml              # app + postgres + qdrant + redis
├── Dockerfile                      # App image (python:3.11-slim)
├── pyproject.toml                  # Dependencies & tooling config
└── .env.example                    # Annotated configuration template
```

---

## End-to-end flow

Every analysis — whether started from the dashboard, the CLI, the REST API, or a Jira webhook — runs the same pipeline. Here's each step and the file that owns it:

```
   Entry point:  web dashboard  ·  run_qa.py  ·  POST /qa/analyze  ·  Jira webhook
         │
         ▼
┌─ 1 · FETCH TICKET ─────────────────────────────────────────────────────────┐
│   app/integrations/jira/utils.py → fetch_ticket()                           │
│   Pulls summary, description, acceptance criteria, parent, labels, comments │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─ 2 · RETRIEVE CONTEXT (RAG) ───────────────────────────────────────────────┐
│   app/rag/retriever.py  +  app/rag/live_code.py                             │
│   Embed the ticket locally (fastembed) → search Qdrant collections and/or   │
│   read matching code live from GitHub → ranked chunks (code, docs, history) │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─ 3 · BUILD AI CONTEXT ─────────────────────────────────────────────────────┐
│   app/ai_context_builder/builder.py                                         │
│   Merge ticket + retrieved chunks into one structured, budgeted context     │
│   3.5 · app/qa_engine/feedback_learner.py injects 👍/👎 examples            │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─ 4 · GENERATE (one LLM call) ──────────────────────────────────────────────┐
│   app/qa_engine/engine.py  +  prompts.py  +  llm_providers.py               │
│   One call to Claude / Groq / OpenAI-compatible → structured JSON coverage  │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─ 5 · PERSIST ──────────────────────────────────────────────────────────────┐
│   app/db/models.py → qa_reports     +   docs/qa_reports/{TICKET}.md         │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
┌─ 6 · POST TO JIRA (optional) ──────────────────────────────────────────────┐
│   app/qa_engine/formatter.py (→ Jira ADF)  +  integrations/jira/client.py   │
│   Posts to the ticket, or its parent User Story for sub-tasks               │
└─────────────────────────────────────────────────────────────────────────────┘
         │
         ▼
   Result: Frontend + Backend × Positive / Negative / Edge  ·  Risks  ·  Gaps
   The whole run takes ~12–25 seconds.
```

The **feedback loop** closes this: when you rate a test 👍/👎 in the dashboard, it's saved to `qa_test_feedback` and step 3.5 feeds the top-rated and worst-rated examples into the next run's prompt — so coverage gets more on-target over time.

---

## Security & limitations

**Security**
- Session-based dashboard login; cookies are `httponly` + `samesite=lax`.
- Service credentials (Jira / Confluence / GitHub + LLM keys) are Fernet-encrypted at rest in the database.
- Optional HMAC-SHA256 verification on the Jira webhook, and an optional `X-API-Key` on the REST endpoint.
- Secrets live only in `.env` (git-ignored) or encrypted in the DB — never in source control.

Full details in [ARCHITECTURE.md](ARCHITECTURE.md#10-security).

**Limitations**
- Generated coverage is a strong first draft intended for engineer review — not a replacement for QA judgment.
- Retrieval quality depends on how well the codebase and docs are indexed; very large or sparsely-documented repos may need tuning.
- Automated scoring of generated coverage is still being expanded (see `evals/`).
- Quantitative business impact has not yet been measured against a controlled manual baseline.

---

## Development

```bash
# Install dev dependencies (Python 3.11+)
pip install -e ".[dev]"

# Run tests
pytest

# Lint & type-check
ruff check .
mypy app
```

Useful Docker commands:

```bash
docker compose logs -f app     # follow app logs
docker compose ps              # container status
docker compose down            # stop (keeps data)
docker compose down -v         # stop + wipe all volumes (destructive)
docker compose up --build -d app   # rebuild just the app after code changes
```

Back up / restore the whole app (DB + vectors) with `./backup.sh` — see [`BACKUP_RESTORE.md`](BACKUP_RESTORE.md).

---

## Future improvements

- **Playwright automation generation** — extend the agent to emit runnable Playwright E2E tests from the generated coverage *(in planning)*.
- Evaluate generated coverage against expert-reviewed test cases as a scored benchmark.
- Improve retrieval quality for large and complex codebases.
- Expand automated validation of generated test cases.
- Measure business impact across different QA workflows.
- Improve monitoring and operational visibility for production deployments.

---

## Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)** — full architecture deep-dive: data model, RAG internals, request flows, pipeline steps, and security model.
- **[.env.example](.env.example)** — annotated configuration reference.
- **[BACKUP_RESTORE.md](BACKUP_RESTORE.md)** — moving the app to another machine.

---

<sub>Built with FastAPI, Qdrant, and Claude. Server-rendered, single-LLM-call, and grounded in your organization's real knowledge.</sub>
