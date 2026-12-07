# AI QA Intelligence Agent

**Version 0.2.0** — Organizational Knowledge-Aware QA Intelligence Platform

Give it a Jira ticket ID. It reads your codebase, Confluence docs, and ticket history, generates structured Frontend/Backend test coverage, and posts the report directly to Jira — in under 20 seconds.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Frontend Architecture](#2-frontend-architecture)
3. [Backend Architecture](#3-backend-architecture)
4. [Frontend–Backend Integration](#4-frontendbackend-integration)
5. [Database Architecture](#5-database-architecture)
6. [RAG Implementation](#6-rag-implementation)
7. [End-to-End System Workflow](#7-end-to-end-system-workflow)
8. [Productivity and Business Value](#8-productivity-and-business-value)
9. [Deployment and Infrastructure](#9-deployment-and-infrastructure)
10. [Security](#10-security)
11. [Future Enhancements](#11-future-enhancements)

---

## 1. Project Overview

### Purpose

AI QA Intelligence Agent is an enterprise QA automation platform that generates structured, context-aware test coverage for software tickets. It removes the manual effort of writing test cases by reading the actual codebase, business documentation, and ticket history before producing test plans — so every test case references a real component, endpoint, or business rule from your organisation.

### Key Business Problems Solved

| Problem | How the System Solves It |
|---------|--------------------------|
| QA engineers spend hours writing test cases from scratch | One LLM call generates 20–50 structured test cases per ticket in under 20 seconds |
| Test cases reference imaginary components that don't exist | RAG retrieval pulls real code, so every test names an actual endpoint, component, or service class |
| Knowledge is siloed across Jira, Confluence, and GitHub | The system reads all three sources and consolidates them into a single AI context before generating tests |
| No feedback loop to improve test quality over time | Phase 2/3 feedback: team thumbs-up/down ratings are injected into every future prompt as learning examples |
| QA coverage has to be manually posted back to Jira | Optional auto-post: report appears as a Jira comment within 20 seconds of ticket reaching "Ready For QA" |

### High-Level Architecture

```
                        ┌─────────────────────────────────────────────────────┐
                        │                  AI QA Intelligence Agent           │
                        │                                                     │
  Jira Ticket ID ──────►│  Step 1: Fetch Jira ticket + parent + comments      │
                        │  Step 2: RAG retrieval from 5 Qdrant collections    │
                        │  Step 3: Build unified AI context (code + docs)     │
                        │  Step 3.5: Inject team feedback learnings           │
                        │  Step 4: ONE Claude API call (16K tokens output)    │
                        │  Step 5: Persist report to PostgreSQL               │
                        │  Step 6: Post ADF comment to Jira (optional)        │
                        └────────────────┬────────────────────────────────────┘
                                         │
                        ┌────────────────▼────────────────────────────────────┐
                        │  Output: Frontend + Backend × Positive/Negative/Edge│
                        │  Every test case names a REAL entity from codebase  │
                        └─────────────────────────────────────────────────────┘
```

---

## 2. Frontend Architecture

The frontend is **server-side rendered** — there is no separate frontend container or build step. HTML pages are rendered by FastAPI using the Jinja2 template engine and delivered to the browser on every request.

### Technologies

| Technology | Version | Role |
|------------|---------|------|
| Jinja2 | 3.1+ | Server-side HTML templating (rendered inside FastAPI) |
| Tailwind CSS | CDN | Utility-first styling — no build step required |
| Alpine.js | 3.14 CDN | Lightweight reactivity for dropdowns, toggles, optimistic UI |
| Marked.js | CDN | Renders markdown report content in the browser |

### Template Structure

```
app/web/templates/
├── base.html                  # Layout shell: sidebar nav, global topbar, flash messages
├── auth/
│   └── login.html             # Password-only login form
├── dashboard/
│   └── index.html             # Stats, cost tracker, quick-analyze form, recent reports
├── jira/
│   ├── analyze.html           # Ticket ID entry form + inline result display
│   └── webhooks.html          # Webhook event log, trigger status config
├── rag/
│   └── index.html             # Qdrant collection stats, GitHub repo management, index jobs
├── settings/
│   └── index.html             # Editable .env fields, connection test buttons, system prompt editor, feedback insights
└── tickets/
    ├── list.html              # Searchable table of all generated reports
    └── detail.html            # Full report view, edit, push-to-Jira, thumbs feedback per test
```

### Application Layout

Every page extends `base.html` which provides:

- **Fixed sidebar** (left, 240px wide) — navigation links with active state highlighting, user avatar and name at the bottom
- **Sticky global topbar** (top-right) — logged-in username, dropdown with Sign Out
- **Flash message bar** — success/error messages that auto-dismiss
- **Main content area** — each page's `{% block content %}`

### User Workflow

```
Login (/login)
   │
   └─► Dashboard (/)
           ├─► Quick Analysis form → submit ticket ID → /jira/analyze (POST)
           ├─► Recent reports list → /tickets/{id}
           ├─► Full report list (/tickets) with search
           │       └─► Report Detail (/tickets/{id})
           │               ├─► Thumbs up/down on each test case (AJAX)
           │               ├─► Edit report markdown (AJAX save)
           │               └─► Push to Jira (AJAX confirm + POST)
           ├─► Knowledge Base (/rag)
           │       ├─► Add GitHub repo, trigger indexing
           │       └─► View collection stats + job status (polling)
           ├─► Webhook Config (/jira/webhooks)
           └─► Settings (/settings)
                   ├─► Edit all .env credentials
                   ├─► Test connections (Jira, Confluence, GitHub, Anthropic, Qdrant)
                   ├─► Edit / reset system prompt
                   └─► View feedback learnings
```

### Frontend–Backend Communication

All data exchange happens through standard HTTP:

- **Form submissions** — `<form method="post">` for login, analysis runs, settings save
- **AJAX (fetch API)** — used for feedback ratings, save-report, push-to-Jira, connection tests, and job status polling
- **Server-Sent HTML** — full page renders for navigation; only interactive panels use AJAX
- Alpine.js manages local UI state (open/closed panels, loading spinners, optimistic feedback state) without any external state management library

---

## 3. Backend Architecture

### Technologies and Frameworks

| Layer | Technology |
|-------|-----------|
| Web framework | FastAPI 0.115+ with async request handling |
| Templating | Jinja2 (server-side rendering) |
| ORM | SQLAlchemy 2.0 async with asyncpg driver |
| Database | PostgreSQL 16 |
| Vector DB | Qdrant (local file mode or server mode) |
| Cache | Redis 7 |
| Embeddings | fastembed `BAAI/bge-small-en-v1.5` — runs locally, no API cost |
| LLM | Anthropic Claude (claude-sonnet-4-6) |
| Jira / Confluence | Atlassian REST API v3 |
| GitHub | PyGithub + GitPython for repo cloning and file walking |
| Config | pydantic-settings — reads from `.env`, validated on startup |
| Logging | structlog — structured JSON logs |

### Application Entry Point

`app/main.py` — FastAPI application with:

- **CORS middleware** — allows all origins (internal tool, adjustable)
- **Request logging middleware** — logs method, path, status, duration in ms
- **Auth middleware** — validates `qa_session` cookie for all protected routes; public paths: `/login`, `/logout`, `/health`, `/qa/*`, `/webhooks/*`
- **Startup handler** — initialises database tables (`init_db`), connects to Qdrant, pings Redis
- **Health endpoint** — `GET /health` returns status of all four services

### API Design

#### Public API (no authentication)

```
POST /qa/analyze
     Body: { "ticket_id": "BT-9367", "post_to_jira": true }
     Returns: full QA coverage JSON

POST /webhooks/jira
     Body: Jira webhook payload
     Headers: x-hub-signature (HMAC-SHA256, optional)
     Action: logs event, triggers analysis if status matches trigger list
```

#### Web Dashboard (session cookie required)

All routes under `/`, `/tickets`, `/rag`, `/settings`, `/jira` require an active session.

### Authentication and Security

- **Session-based auth** — `POST /login` validates `ADMIN_PASSWORD`, issues a random 32-byte URL-safe token stored in an in-memory dict (`app/web/auth.py`)
- **Cookie settings** — `httponly=True`, `samesite="lax"`, `max_age=86400 * 7` (7 days)
- **Webhook HMAC** — if `JIRA_WEBHOOK_SECRET` is set, incoming webhooks are validated against the `x-hub-signature` header using HMAC-SHA256
- **Jira ticket guard** — the LLM is never called unless the ticket ID matches `^[A-Z][A-Z0-9]+-\d+$`; this prevents accidental LLM calls for invalid inputs
- **Encrypted credentials** — service credentials (Jira/Confluence/GitHub + LLM keys) are stored Fernet-encrypted in the DB, keyed by `CREDENTIAL_ENC_KEY` in `.env`; only bootstrap/infra secrets remain in `.env`, which is never committed to source control

### Service Responsibilities

| Service/Module | Responsibility |
|----------------|---------------|
| `app/agents/qa_agent.py` | Orchestrates the full 7-step pipeline end to end |
| `app/qa_engine/engine.py` | Makes the single Claude API call, calculates cost, parses JSON response |
| `app/qa_engine/prompts.py` | Builds system prompt (default or custom), builds user prompt from context dict, injects feedback learnings |
| `app/qa_engine/formatter.py` | Renders result dict to Markdown (for DB/file), ADF (for Jira), or wiki markup (legacy) |
| `app/qa_engine/feedback_learner.py` | Queries `qa_test_feedback` table to extract top-rated and bottom-rated test patterns |
| `app/rag/retriever.py` | Embeds query, queries all 5 Qdrant collections, merges and ranks results |
| `app/rag/qdrant_factory.py` | Returns correct Qdrant client: local file mode (`QDRANT_PATH`) or server mode (`QDRANT_URL`) |
| `app/ai_context_builder/builder.py` | Merges ticket data + RAG chunks into a single context dict with per-section character budgets |
| `app/integrations/jira/` | Fetches tickets, posts ADF comments, resolves parent hierarchy |
| `app/integrations/confluence/` | Crawls and indexes pages from configured Confluence spaces |
| `app/integrations/github/` | Clones repos, walks source files, chunks by semantic unit |

---

## 4. Frontend–Backend Integration

### Request Flow

```
Browser                     FastAPI                      Services
   │                            │                            │
   │─── GET /tickets/BT-9367 ──►│                            │
   │                            │── SELECT qa_reports ──────►│ PostgreSQL
   │                            │◄── report row ─────────────│
   │                            │── render detail.html ──────│
   │◄── HTML page ──────────────│                            │
   │                            │                            │
   │── POST /tickets/{id}/feedback ──────────────────────────│
   │   Body: {layer, category,  │                            │
   │          test_index,       │── UPSERT qa_test_feedback ►│ PostgreSQL
   │          test_text,        │◄── ok ─────────────────────│
   │          rating: "up"}     │                            │
   │◄── {success: true} ────────│                            │
```

### Form Submissions vs AJAX

| Action | Method | Type | Endpoint |
|--------|--------|------|----------|
| Login | POST | Form | `/login` |
| Run analysis | POST | Form | `/jira/analyze` |
| Save settings | POST | Form | `/settings/save` |
| Test connection | POST | AJAX | `/settings/test/{service}` |
| Save report edits | POST | AJAX | `/tickets/{id}/save` |
| Push to Jira | POST | AJAX | `/tickets/{id}/push-to-jira` |
| Rate test case | POST/DELETE | AJAX | `/tickets/{id}/feedback` |
| Trigger indexing | POST | AJAX | `/rag/index/{source}` |
| Poll job status | GET | AJAX | `/rag/jobs/{job_id}/status` |

### Data Exchange Format

- **Templates receive** Python dicts rendered by Jinja2 — no JSON serialisation cost for page renders
- **AJAX endpoints** return `application/json` — `{"success": true}`, `{"ok": true, "message": "..."}`, or `{"feedback": [...]}`
- **Analysis result** is a structured dict matching the JSON schema defined in the system prompt:

```json
{
  "feature_analysis": {
    "feature_type": "B",
    "test_budget": "30",
    "risk_score": "28/50",
    "test_distribution": {
      "frontend_positive": 5, "frontend_negative": 4, "frontend_edge": 3,
      "backend_positive": 8, "backend_negative": 6, "backend_edge": 4,
      "total": 30
    }
  },
  "frontend": {
    "positive":    ["Verify <ComponentName> renders correctly when..."],
    "negative":    ["Verify error state displays when..."],
    "edge_cases":  ["Verify behaviour when browser navigates back..."]
  },
  "backend": {
    "positive":    ["Verify POST /api/endpoint returns 200 when..."],
    "negative":    ["Verify POST /api/endpoint returns 422 when..."],
    "edge_cases":  ["Verify idempotency when same request is sent twice"]
  },
  "risk_areas":    ["..."],
  "coverage_gaps": ["..."],
  "self_review":   {"total_tests": 30, "budget_status": "on target", ...}
}
```

### Error Handling

- **LLM parse failure** — if the Claude response is not valid JSON, `_parse_response()` falls back to `_EMPTY_RESULT` with the raw text in `feature_summary`; the pipeline never crashes
- **Jira fetch failure** — raised as exception, returned to the caller as a 500 with structured error message
- **DB unavailability** — all DB operations are wrapped in try/except; startup continues even if DB is unreachable (logs a warning)
- **Feedback AJAX** — optimistic updates applied immediately in the browser; reverted on network error

---

## 5. Database Architecture

### Technology

**PostgreSQL 16** via **SQLAlchemy 2.0 async** with the `asyncpg` driver. Tables are auto-created by `Base.metadata.create_all` at startup — no migration scripts required for a fresh installation.

### Tables

#### `qa_reports` — Primary output store

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID (PK) | Report identifier |
| `ticket_id` | String(50), indexed | Jira key (e.g. `BT-9367`) |
| `parent_ticket_id` | String(50), nullable | Parent ticket if this is a sub-task |
| `report_md` | Text | Full Markdown report saved to disk and DB |
| `report_json` | JSON | Parsed QA coverage object (the exact LLM output) |
| `provider` | String(20) | Always `"anthropic"` |
| `jira_pushed` | Boolean | Whether report was posted to Jira |
| `jira_comment_id` | String(100) | Jira comment ID once posted |
| `jira_posted_to` | String(50) | Target ticket key (may differ from ticket_id if sub-task) |
| `duration_seconds` | Float | Wall-clock time for the full pipeline |
| `input_tokens` | Integer | Claude input token count |
| `output_tokens` | Integer | Claude output token count |
| `cost_usd` | Float | Calculated cost at $3/MTok in · $15/MTok out |
| `created_at` | DateTime | Report generation timestamp |

#### `qa_test_feedback` — Per-test ratings (Phase 2/3)

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID (PK) | Feedback record identifier |
| `report_id` | UUID, indexed | References `qa_reports.id` |
| `layer` | String(20) | `"frontend"` or `"backend"` |
| `category` | String(20) | `"positive"`, `"negative"`, or `"edge_cases"` |
| `test_index` | Integer | 0-based position within the category list |
| `test_text` | Text | Full text of the rated test case |
| `rating` | String(10) | `"up"` (good) or `"down"` (poor) |
| `created_at`, `updated_at` | DateTime | Timestamps |

**Constraint**: `UNIQUE (report_id, layer, category, test_index)` — one rating per test case.

#### `github_repos` — Tracked repositories

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID (PK) | |
| `name` | String(200), unique | `"org/repo-name"` format |
| `collection` | String(50) | `"github_backend"` or `"github_frontend"` |
| `is_indexed` | Boolean | True after first successful index |
| `last_indexed_at` | DateTime | Timestamp of last index run |
| `chunks_indexed` | Integer | Number of vectors currently in Qdrant |

#### `index_jobs` — Background indexing status

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID (PK) | |
| `source` | String(50) | `"github"`, `"confluence"`, `"jira"`, `"qa_docs"` |
| `status` | String(20) | `"pending"` → `"running"` → `"done"` or `"failed"` |
| `chunks_indexed` | Integer | Vectors upserted to Qdrant |
| `error` | Text | Error message if failed |

#### `webhook_events` — Jira webhook audit log

| Column | Type | Description |
|--------|------|-------------|
| `id` | UUID (PK) | |
| `ticket_id` | String(50), indexed | Jira key that triggered the event |
| `ticket_status` | String(100) | Status value at time of trigger |
| `processed` | Boolean | True if analysis completed successfully |
| `processing_error` | Text | Error if processing failed |
| `payload` | JSON | Full raw webhook body from Jira |

### Entity Relationships

```
qa_reports (1) ──────────────── (many) qa_test_feedback
               report_id FK (uuid, not enforced in DB — soft link)

github_repos (1) ─────────────── (many) index_jobs
                 repo_name (soft link via repo_name column)
```

---

## 6. RAG Implementation

### Why RAG

Without RAG, the LLM would generate generic test cases like "verify the form submits correctly" — which tells a tester nothing. With RAG, the LLM knows the actual component name (`<PolicyUploadModal>`), the actual endpoint (`POST /api/v2/policies/upload`), and the actual business rule from Confluence — so it produces: "Verify `PolicyUploadModal` shows a validation error when the uploaded file exceeds the 10MB limit defined in ARCH-42."

### Architecture Overview

```
                 ┌───────────────────────────────────────┐
                 │         5 Qdrant Collections          │
                 │                                       │
  Indexing ────► │  github_backend    (384-dim vectors)  │
  (one-time)     │  github_frontend   (384-dim vectors)  │
                 │  confluence_docs   (384-dim vectors)  │
                 │  jira_history      (384-dim vectors)  │
                 │  qa_docs           (384-dim vectors)  │
                 └──────────────┬────────────────────────┘
                                │ cosine similarity search
                 ┌──────────────▼────────────────────────┐
  On each run ──►│  RAG Retriever (app/rag/retriever.py) │
                 │  Embed query → query all 5 collections│
                 │  TOP_K=8 per collection (~40 chunks)  │
                 │  Merge and rank by score              │
                 └──────────────┬────────────────────────┘
                                │ up to 8,000 chars of code context
                                │ up to 6,000 chars of business context
                                │ up to 4,000 chars of past QA patterns
                                │ up to 4,000 chars of historical risks
                 ┌──────────────▼────────────────────────┐
                 │  AI Context Builder                   │
                 │  Merges into single context dict      │
                 └───────────────────────────────────────┘
```

### Collections

| Collection | Source | Content | Chunking Strategy |
|------------|--------|---------|-------------------|
| `github_backend` | Backend GitHub repos | Python, PHP, TypeScript service/API files | One chunk per function, class, or method definition |
| `github_frontend` | Frontend GitHub repos | React/Vue components, hooks, feature files | One chunk per component, function, or arrow function |
| `confluence_docs` | Confluence spaces | Architecture decisions, SOPs, business rules | One chunk per h2/h3 heading section |
| `jira_history` | Resolved Jira tickets | Bug reports, stories, tasks (Done/Closed) | One chunk per ticket (title + description + AC) |
| `qa_docs` | `docs/qa_reports/*.md` | Previously generated QA reports | One chunk per heading section |

**Embedding model**: `BAAI/bge-small-en-v1.5` via fastembed — 384 dimensions, runs entirely locally with no API cost, ~45MB model file cached on first run.

### Data Ingestion Process

#### GitHub Indexer (`app/rag/indexers/github_indexer.py`)

1. Clones or pulls each tracked repository using GitPython
2. Walks all source files by extension: `.py`, `.js`, `.ts`, `.tsx`, `.jsx`, `.php`, `.rb`, `.go`, `.cs`, `.md`, `.yaml`, `.yml`, `.json`
3. Chunks by semantic unit using regex detection:
   - Python/Go/Ruby: `def`, `class`, `async def` boundaries
   - JavaScript/TypeScript: `function`, `class`, `const X =`, arrow functions
   - PHP: `class`, `interface`, `trait`, `function` boundaries
   - Markdown: heading (h1–h3) sections
   - YAML/JSON: whole file as one chunk
4. Embeds each chunk locally and upserts to `github_backend` or `github_frontend`

#### Confluence Indexer (`app/rag/indexers/confluence_indexer.py`)

1. Fetches pages from 6 prioritised spaces: Architecture, Development Team, DevOps, Deployments, Agile Delivery, Code Brigade
2. Extracts plain text from Confluence HTML body
3. Splits by h2/h3 headings into sections (skips sections under 50 chars)
4. Upserts to `confluence_docs` with page title, section heading, and URL as metadata

#### Jira Indexer (`app/rag/indexers/jira_indexer.py`)

1. JQL query: `issuetype in (Bug, Story, Task, Sub-task) AND status in (Done, Closed, Resolved)`
2. Fetches up to 500 resolved tickets
3. Combines title, description, acceptance criteria, labels, and risk fields into one text chunk per ticket
4. Upserts to `jira_history` — used as historical risk and regression pattern signals

#### QA Docs Indexer (`app/rag/indexers/qa_docs_indexer.py`)

1. Scans `docs/qa_reports/*.md` for all generated reports
2. Chunks each report by heading sections
3. Upserts to `qa_docs` — creates a self-improving feedback loop where past QA output informs future generation

### Retrieval Process

On every analysis run (`app/rag/retriever.py`):

1. Build a retrieval query string from the ticket title, description, and labels
2. Embed the query using fastembed (local, ~5ms)
3. Run cosine similarity search against all 5 collections in parallel (TOP_K=8 per collection)
4. Return up to ~40 ranked chunks with source label and similarity score

### Context Assembly

`AIContextBuilder` (`app/ai_context_builder/builder.py`) separates retrieved chunks by source and assembles the context with character budgets:

| Context Section | Source Collections | Max Chars |
|----------------|-------------------|-----------|
| Technical context | `github_backend`, `github_frontend` | 8,000 |
| Business context | `confluence_docs` | 6,000 |
| QA patterns | `qa_docs` | 4,000 |
| Historical risks | `jira_history` | 4,000 |

For sub-tasks with no description, the builder automatically fetches the parent User Story's full AC and description so the LLM always has rich requirements to work from.

---

## 7. End-to-End System Workflow

### Trigger Paths

```
Manual:  User enters ticket ID → Web UI / REST API / CLI
                                        │
Automatic: Jira status changes to "Ready For QA"
           → Jira sends webhook → POST /webhooks/jira
                                        │
                                        ▼
                              QAIntelligenceAgent.analyze()
```

### 7-Step Pipeline

```
Step 1 — FETCH JIRA TICKET                                    (~500ms)
│
│  fetch_ticket(ticket_id)
│  → Jira REST API v3: GET /issue/{id}?fields=summary,description,
│                       customfield_10014 (AC), parent, labels, priority
│  → Returns: title, description, acceptance_criteria, parent, issue_type,
│             status, priority, comments, epic
│
Step 2 — RAG RETRIEVAL                                        (~1–3s)
│
│  RAGRetriever.retrieve(query, ticket)
│  → Build query string from title + description + labels
│  → fastembed: embed query locally (384-dim vector, ~5ms)
│  → Query all 5 Qdrant collections (cosine similarity, TOP_K=8 each)
│  → Returns ~40 ranked text chunks with source and score
│
Step 3 — BUILD UNIFIED AI CONTEXT                             (<200ms)
│
│  AIContextBuilder.build(ticket_data, rag_chunks)
│  → Split chunks by source category (code vs docs vs history vs QA)
│  → Truncate each section to character budget
│  → If sub-task with no description: fetch parent AC from Jira
│  → Returns structured context dict
│
Step 3.5 — INJECT FEEDBACK LEARNINGS                          (<100ms)
│
│  get_feedback_examples()
│  → SELECT top 6 most-upvoted test texts from qa_test_feedback
│  → SELECT top 6 most-downvoted test texts from qa_test_feedback
│  → Appended to context: ai_context["feedback_good_examples"]
│                          ai_context["feedback_bad_examples"]
│
Step 4 — ONE LLM CALL (Claude)                                (~10–20s)
│
│  QAIntelligenceEngine.generate(ai_context)
│  → build_system_prompt() → DEFAULT_SYSTEM_PROMPT or config/system_prompt.txt
│  → build_user_prompt(context) → ticket + code + docs + history + feedback
│  → anthropic.messages.create(model="claude-sonnet-4-6", max_tokens=16000)
│  → _parse_response(): extract JSON from response, merge with _EMPTY_RESULT
│  → Returns: (result_dict, usage_dict)
│
Step 5 — PERSIST TO DATABASE                                  (<200ms)
│
│  _save_to_db()
│  → format_qa_markdown(ticket_id, ticket_data, result) → Markdown string
│  → INSERT qa_reports (report_md, report_json, provider, tokens, cost, duration)
│  → Also writes Markdown file to docs/qa_reports/{ticket_id}_qa_coverage.md
│
Step 6 — POST TO JIRA (optional)                              (~500ms)
│
│  _resolve_post_target() — determine posting target:
│    User Story       → post to itself
│    Sub-task (US parent) → post to parent User Story
│    Sub-task (Epic parent) → skip (no valid target)
│    Epic            → skip
│
│  format_qa_adf(ticket_id, ticket_data, result)
│  → Atlassian Document Format JSON comment body
│  → POST /rest/api/3/issue/{target_id}/comment
│
Step 7 — RETURN RESULT                                        (<100ms)

  result dict returned to API caller or Web UI
  Total time: 12–25 seconds
```

### Webhook Auto-Trigger Flow

```
Jira Automation Rule
  └─► POST /webhooks/jira (payload: issue status = "Ready For QA")
          │
          ├── Validate HMAC signature (if JIRA_WEBHOOK_SECRET set)
          ├── Log to webhook_events table
          ├── Check: ticket status in JIRA_TRIGGER_STATUSES?
          │        Yes → FastAPI BackgroundTask: _process_ticket(ticket_id)
          │        No  → log and return 200
          └── Pipeline runs asynchronously (all 7 steps)
              → QA comment appears on Jira ticket within 20 seconds
```

### Feedback Loop

```
Report generated → Saved to qa_reports (report_json stored)
        │
        ▼
User views /tickets/{id} → Test Coverage panel shown
        │
        ▼
User clicks 👍 or 👎 on a test case
        │
        ├── AJAX POST /tickets/{id}/feedback
        │   → UPSERT qa_test_feedback (layer, category, test_index, test_text, rating)
        │
        ▼
Next analysis run
        │
        ├── get_feedback_examples() reads top-rated and bottom-rated test texts
        └── Injected into LLM user prompt as few-shot examples
            "Follow these patterns (👍) / Avoid these patterns (👎)"
```

---

## 8. Productivity and Business Value

### Time Savings

| Task | Manual Effort | With AI QA Agent | Saving |
|------|--------------|-----------------|--------|
| Write test cases for one ticket | 1–3 hours | 15–25 seconds | ~99% |
| Post QA coverage to Jira | 10–15 minutes | 0 seconds (webhook auto-posts) | 100% |
| Review past tickets for regression signals | 30–60 minutes | Automatic (jira_history RAG collection) | 100% |
| Align test cases with business rules | 20–40 minutes | Automatic (confluence_docs RAG) | 100% |

### Test Quality vs Traditional Approaches

**Without the system:**
- "Verify the form submits correctly"
- "Test the API returns the right data"
- "Check error messages display"

**With the system (real entity names from codebase):**
- "Verify `PolicyUploadModal` displays a validation error when the uploaded file exceeds 10MB — test against the `POST /api/v2/policies/bulk-upload` endpoint"
- "Verify `usePermissionGuard` hook prevents access to `/admin/billing` when `user.role !== 'ADMIN'` — confirm 403 response"
- "Verify `PaymentService.processRefund()` is idempotent when called twice with the same `transactionId`"

### Feedback-Driven Improvement

Phase 2 and Phase 3 create a compound improvement loop:

1. QA engineers rate test cases over time (thumbs up/down)
2. Top-rated patterns become few-shot examples in every future prompt
3. The model continuously calibrates its output to match the team's standards
4. No prompt engineering required — the system self-improves from usage

### Benefits by Role

| Role | Benefit |
|------|---------|
| QA Engineers | Eliminate hours of manual test case writing; focus on exploratory testing |
| Developers | Receive structured test coverage immediately when ticket is ready for QA |
| Tech Leads | Consistent test coverage format across all tickets and team members |
| Managers | Full audit trail: every report tracked with token cost, duration, Jira link |
| New Team Members | Instantly understand what to test on any ticket without deep codebase knowledge |

### ROI Indicators

- A QA engineer writing 5 tickets per day saves ~5–10 hours of test case writing per day
- Automatic Jira posting eliminates the formatting and posting step entirely
- Feedback loop means quality improves without additional human effort

---

## 9. Deployment and Infrastructure

### Quick Start

#### Prerequisites

- Docker (Docker Desktop on Windows/Mac, Docker Engine on Linux, or Docker in WSL2)
- Jira Cloud workspace with API token
- GitHub PAT with `repo:read` scope
- Anthropic API key

#### 1. Clone and configure

```bash
git clone https://github.com/your-org/ai_qa_intelligence_agent.git
cd ai_qa_intelligence_agent
cp .env.example .env
```

Minimum required in `.env`:

```env
# LLM
ANTHROPIC_API_KEY=sk-ant-...
CLAUDE_MODEL=claude-sonnet-4-6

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
```

> **Do not set** `POSTGRES_URL`, `REDIS_URL`, or `QDRANT_URL` — these are managed by `docker-compose.yml` automatically.

#### 2. Start the full stack

```bash
docker compose up --build -d
```

> **First run:** 3–5 minutes (image build + fastembed model download). Subsequent starts: ~15 seconds.

#### 3. Open the dashboard

```
http://localhost:8083
```

Log in with `ADMIN_PASSWORD` from your `.env`.

#### 4. Index your knowledge base

Go to **Knowledge Base** in the sidebar:

1. **Add Repo** → enter `org/repo-name`, select backend or frontend, save
2. **Index** next to each repo — chunks and embeds code into Qdrant
3. **Index Confluence Docs** — crawls the configured Confluence spaces
4. **Index Jira History** — embeds resolved tickets as regression signals
5. **Index QA Reports** — re-indexes `docs/qa_reports/` for the feedback loop

#### 5. Generate QA coverage

**Web UI:** Dashboard → Quick Analysis → enter ticket ID → Run Analysis

**REST API:**
```bash
curl -X POST http://localhost:8083/qa/analyze \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "BT-9367", "post_to_jira": true}'
```

**CLI:**
```bash
python run_qa.py BT-9367
```

---

### Infrastructure Services

| Service | Image | Host Port | Internal Port | Data Volume |
|---------|-------|-----------|---------------|-------------|
| App | Custom (Python 3.11-slim) | 8083 | 8083 | `./docs/qa_reports`, `./repos`, `./config` |
| PostgreSQL | postgres:16-alpine | 5433 | 5432 | `postgres_data` (named volume) |
| Qdrant | qdrant/qdrant:latest | 6333, 6334 | 6333, 6334 | `qdrant_data` (named volume) |
| Redis | redis:7-alpine | 6380 | 6379 | `redis_data` (named volume) |

### Platform Compatibility

| Platform | Status | Access URL |
|----------|--------|------------|
| Linux (Docker Engine) | Works | `http://localhost:8083` |
| Docker Desktop — Windows | Works | `http://localhost:8083` |
| Docker Desktop — Mac | Works | `http://localhost:8083` |
| WSL2 (Docker Engine inside WSL) | Works | `http://localhost:8083` |

The app uses standard Docker bridge networking — service-to-service communication uses Docker DNS names (`postgres:5432`, `qdrant:6333`, `redis:6379`). The `docker-compose.yml` `environment:` block overrides any local `.env` URLs so the correct container-internal addresses are always used inside Docker.

### Rebuild App Only (after code changes)

```bash
docker compose up --build -d --no-deps app
```

### Common Docker Commands

```bash
# Start everything (first run builds the image)
docker compose up --build -d

# Restart only the app container (no rebuild)
docker compose up -d --no-deps app

# Rebuild and restart only the app
docker compose up --build -d --no-deps app

# Stop all services
docker compose down

# Stop and wipe all data (destructive)
docker compose down -v

# Follow app logs
docker logs qa_app -f

# Health check
curl http://localhost:8083/health
```

### Environment Variables Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `ANTHROPIC_API_KEY` | **Yes** | — | Claude API key |
| `CLAUDE_MODEL` | No | `claude-sonnet-4-6` | Anthropic model ID |
| `JIRA_URL` | **Yes** | — | `https://your-org.atlassian.net` |
| `JIRA_EMAIL` | **Yes** | — | Jira account email |
| `JIRA_API_TOKEN` | **Yes** | — | Atlassian API token |
| `JIRA_TRIGGER_STATUSES` | No | `Ready For QA,QA Review,Development Complete` | Comma-separated statuses that trigger webhook |
| `JIRA_WEBHOOK_SECRET` | No | — | HMAC-SHA256 secret for webhook verification |
| `CONFLUENCE_URL` | No | — | `https://your-org.atlassian.net/wiki` |
| `CONFLUENCE_API_TOKEN` | No | — | Falls back to `JIRA_API_TOKEN` if not set |
| `GITHUB_PAT` | No | — | GitHub PAT with `repo:read` scope |
| `ADMIN_PASSWORD` | **Yes** | `admin` | Dashboard login password |
| `CREDENTIAL_ENC_KEY` | Recommended | — | Encrypts DB-stored credentials at rest. Set once, never change. Falls back to `SECRET_KEY` if empty. |
| `APP_PORT` | No | `8083` | App server port |
| `LOG_LEVEL` | No | `INFO` | Logging level |

> `POSTGRES_URL`, `REDIS_URL`, `QDRANT_URL`, `QDRANT_PATH` are set automatically by `docker-compose.yml`. Do not override them in `.env`.

> **Credential storage:** `JIRA_*`, `CONFLUENCE_*`, `GITHUB_PAT`, and LLM provider keys are **seed values** — on first run they are copied into the database (Fernet-encrypted) and thereafter managed in **Settings → Connections & Credentials** (live, no restart). After the first boot you can remove them from `.env` with `python scripts/migrate_credentials_to_db.py --apply`. Infra config (`POSTGRES_URL`, `REDIS_URL`, `QDRANT_*`) stays in `.env`/compose only.

### Webhook Automation Setup

```
1. Go to /jira/webhooks in the dashboard — copy the Webhook Endpoint URL
2. Jira: Project Settings → Automation → New Rule → Issue Transitioned
3. Condition: status changed to "Ready For QA"
4. Action: Send web request → paste endpoint URL
5. In the agent's Webhooks page: confirm JIRA_TRIGGER_STATUSES includes "Ready For QA"
6. Optional: set JIRA_WEBHOOK_SECRET for HMAC verification
```

> **Local testing with ngrok:** `ngrok http 8083` — use the ngrok HTTPS URL as the Jira webhook endpoint.

### Monitoring

- **`/health`** — returns `{"status": "ok"|"degraded", "checks": {"postgres": "ok", "qdrant": "ok", "redis": "ok"}}`
- **Dashboard** — shows total reports, reports today, webhook event count, total token usage, and cumulative cost
- **`docker logs qa_app -f`** — structured JSON logs from structlog; all pipeline steps are logged with timing and token counts
- **Qdrant Dashboard** — `http://localhost:6333/dashboard` — inspect collections and vector counts directly

### Backup & Restore — move the whole app to another machine

Transfer the entire application — code, database, RAG vectors, `.env`, and the active
system prompt — to a teammate's laptop as a single file. Full guide: [`BACKUP_RESTORE.md`](BACKUP_RESTORE.md).

**Create a backup** (your machine, stack running, in WSL / Git Bash / Linux / macOS):

```bash
bash backup.sh
```

Produces `qa_backup_<timestamp>.tar.gz` containing the code, `.env`, `config/` (active prompt),
a full PostgreSQL dump, and the Qdrant vector store. Send that one file.

> ⚠️ The archive includes your `.env` (all API keys/tokens). Only share it with someone you trust.

**Restore** (teammate's machine — Docker Desktop required):

```bash
# 1. extract the .tar.gz   2. open the folder in a terminal   3. run:
bash start.sh
```

`start.sh` brings up Docker, restores the database + vectors **only on first run** (it never
overwrites existing data), builds the app, and prints `http://localhost:8083`.

| What transfers | What is rebuilt on the new machine |
|----------------|------------------------------------|
| Code, `.env`, active prompt, PostgreSQL data (reports, reviews, prompt versions) | `repos/` (GitHub clones — re-cloned on indexing) |
| Qdrant vectors (if indexed) | empty RAG → re-index from **Knowledge Base** if needed |

> Both machines must use the same pinned Docker images (`postgres:16`, `qdrant/qdrant:latest`, `redis:7`) — already set in `docker-compose.yml`.

---

## 10. Security

This system is designed as an **internal enterprise tool** — it sits behind your company network and is accessed by a trusted team. The threat model reflects that: it is not a public-facing API. The security controls described here are appropriate for that context, with additional hardening options for stricter environments.

### Authentication and Sessions

| Control | Implementation | Notes |
|---------|---------------|-------|
| Dashboard login | Single `ADMIN_PASSWORD` — set via `.env` | Required on every browser session |
| Session token | `secrets.token_urlsafe(32)` (256-bit entropy) — cryptographically strong | Stored in `httponly`, `samesite=lax` cookie |
| Session storage | In-memory dict (`app/web/auth.py`) | Resets on server restart — acceptable for internal single-server tool |
| Session expiry | 7 days via cookie `max_age` | |
| Public endpoints | `/qa/analyze`, `/webhooks/jira`, `/health` bypass auth middleware | By design — Jira webhooks cannot send session cookies |

**Hardening**: Set `ADMIN_PASSWORD` to a strong password (minimum 16 characters). Never leave it as the default `admin`. The app logs a startup warning if the default is detected.

### API Key Protection for `/qa/analyze`

The REST API endpoint `POST /qa/analyze` is publicly accessible by default so it can be called from CLI (`python run_qa.py`) and CI pipelines without a browser session.

To restrict it, set `QA_API_KEY` in `.env`:

```env
QA_API_KEY=your-random-secret-key
```

Once set, every request must include the header:

```bash
curl -X POST http://localhost:8083/qa/analyze \
  -H "X-API-Key: your-random-secret-key" \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "BT-9367"}'
```

Requests without the header receive `401 Unauthorized`. Generate a secure key with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Webhook Security (HMAC-SHA256)

Jira webhook payloads are validated using HMAC-SHA256 when `JIRA_WEBHOOK_SECRET` is configured:

```env
JIRA_WEBHOOK_SECRET=your-shared-secret
```

The app verifies the `x-hub-signature` header using constant-time comparison (`hmac.compare_digest`) to prevent timing attacks. Requests with missing or invalid signatures are rejected with `401`.

**Without a secret**: the webhook endpoint accepts any payload. This is the default to simplify setup. Set a secret in production. The app logs a startup warning when no secret is configured.

### CORS

By default, CORS is restricted to `localhost:8083` only. To allow access from a specific internal domain:

```env
ALLOWED_ORIGINS=https://qa.internal.yourcompany.com,http://localhost:8083
```

The API only allows `GET`, `POST`, and `DELETE` methods with `Content-Type` and `X-API-Key` headers.

### Input Validation

| Input | Validation Applied |
|-------|--------------------|
| Jira ticket ID | Regex `^[A-Z][A-Z0-9]+-\d+$` — blocks any non-Jira string before LLM call |
| Feedback layer | Must be exactly `"frontend"` or `"backend"` |
| Feedback category | Must be exactly `"positive"`, `"negative"`, or `"edge_cases"` |
| Feedback rating | Must be exactly `"up"` or `"down"` |
| Report file path | `Path(report_id).name` strips directory traversal before filesystem access |
| Search query | SQLAlchemy `.ilike()` — parameterised, not interpolated |

### Secrets and Credentials

Service credentials (Jira/Confluence/GitHub + LLM provider keys) are stored in the database **encrypted at rest** (Fernet/AES via `app/security/crypto.py`), keyed by `CREDENTIAL_ENC_KEY` (falling back to `SECRET_KEY`). They are seeded once from `.env`, then managed in **Settings → Connections & Credentials**. Bootstrap/infra config (`POSTGRES_URL`, `REDIS_URL`, `QDRANT_*`, `SECRET_KEY`, `CREDENTIAL_ENC_KEY`, `ADMIN_PASSWORD`) stays in `.env` — it must exist before the DB does. The Settings UI masks secrets — showing only the first and last 4 characters — to prevent accidental screen exposure.

> **Do not change `CREDENTIAL_ENC_KEY` (or `SECRET_KEY` if you rely on the fallback) after credentials are stored** — the existing ciphertext becomes undecryptable and you must re-enter the credentials. The key lives only in `.env`, so a leaked DB dump alone cannot reveal the credentials.

**In Docker**: the `docker-compose.yml` `environment:` block overrides `.env` for internal service URLs only. The encryption key and bootstrap secrets still come from `.env` via `env_file:`.

| Secret | Where Stored | Rotation |
|--------|-------------|---------|
| LLM provider keys (Anthropic/Groq/…) | DB (`llm_provider`, encrypted) — seeded from `.env` | Edit in Settings → LLM Providers; revoke in provider console |
| Jira API token | DB (`app_credential`, encrypted) — seeded from `.env` | Edit in Settings → Connections; revoke in Atlassian account |
| Confluence token | DB (`app_credential`, encrypted) | Edit in Settings → Connections |
| GitHub PAT | DB (`app_credential`, encrypted) | Edit in Settings → Connections; revoke in GitHub → Tokens |
| Webhook secret | DB (`app_credential`, encrypted) | Edit in Settings → Connections; update Jira Automation rule |
| Credential encryption key | `.env` → `CREDENTIAL_ENC_KEY` | Do not rotate after seeding (re-enter creds if you must) |
| Admin password | `.env` → `ADMIN_PASSWORD` | Edit `.env`, restart app |

### Startup Security Checks

On every startup, the app logs warnings for:

```
⚠ ADMIN_PASSWORD is set to the default 'admin' — change it in .env
⚠ SECRET_KEY is using the default value — set a random key in .env
⚠ JIRA_WEBHOOK_SECRET is not set — webhook endpoint accepts unsigned requests
⚠ ANTHROPIC_API_KEY is not set — QA analysis will fail
```

Watch for these in `docker logs qa_app` after first setup.

### Error Response Sanitisation

The public `/qa/analyze` endpoint returns generic error messages (`"Analysis failed. Check server logs."`) rather than raw exception text. Full stack traces are written to server logs only, never returned to the caller.

### What Is NOT in Scope for This Tool

This system is intentionally simple in its security model. The following are **not implemented** because the tool is internal-only and single-tenant:

- Multi-user accounts with per-user roles
- Rate limiting / request throttling
- Audit logging of dashboard actions
- CSRF tokens (mitigated by `samesite=lax` cookies)
- Database password rotation (Docker internal postgres — not externally exposed beyond port 5433)

For deployments in higher-risk environments, consider placing the app behind an existing SSO proxy (e.g. Cloudflare Access, AWS Cognito, or your company's VPN).

---

## 11. Future Enhancements

### Roadmap

| Version | Description | Status |
|---------|-------------|--------|
| **v0.1** | CLI pipeline — RAG + LLM + Jira posting | Done |
| **v0.2** | Web dashboard, webhooks, per-test feedback ratings, feedback-driven learning | **Current** |
| **v0.3** | Two-agent architecture: Claude writer + Claude reviewer (separate analysis and critique passes) | Designed |
| **v1.0** | Regression intelligence, Cypress/Playwright test generation, team analytics dashboard | Planned |

### v0.3 — Two-Agent Architecture

The planned v0.3 upgrade splits the single LLM call into two:

1. **Writer agent** (Claude Sonnet) — generates initial test coverage from the full context
2. **Reviewer agent** (Claude Opus) — critiques the coverage, identifies gaps, checks for hallucinated entity names, scores completeness

This produces measurably higher quality output at ~2× cost, with the reviewer catching the main failure mode (test cases that reference components that don't exist in the codebase).

### v1.0 — Regression Intelligence

- **Cypress/Playwright generation** — convert structured test cases into executable test scripts targeting the actual frontend routes and API endpoints found in the RAG context
- **Regression scoring** — use `jira_history` to identify which historical bugs were caused by changes to the same code paths, and flag them as mandatory regression tests
- **Team analytics** — coverage trends over time, cost per ticket, most-tested modules, feedback rating trends per team member

### Scalability Considerations

| Concern | Current Approach | Scale Path |
|---------|-----------------|------------|
| Concurrent analyses | FastAPI async — handles multiple in parallel | Add Redis queue (Bull/Celery) to limit concurrent LLM calls |
| Qdrant storage | Local file mode (default) or server mode | Qdrant Cloud for managed horizontal scaling |
| Session storage | In-memory dict (resets on restart) | Persist sessions to Redis or PostgreSQL |
| GitHub indexing | Clone locally to `./repos` | Stream files from GitHub API to avoid disk usage |
| Multi-tenant | Single `ADMIN_PASSWORD` | Add user table with per-user API key bindings |

---

## Project Structure

```
ai_qa_intelligence_agent/
├── app/
│   ├── config.py                         # All settings (pydantic-settings, reads from .env)
│   ├── main.py                           # FastAPI app, middleware, startup, health
│   ├── agents/
│   │   └── qa_agent.py                   # 7-step pipeline orchestrator
│   ├── api/
│   │   └── endpoints/
│   │       ├── qa.py                     # POST /qa/analyze
│   │       └── webhooks.py               # POST /webhooks/jira
│   ├── db/
│   │   ├── models.py                     # QAReport, QATestFeedback, GitHubRepo, IndexJob, WebhookEvent
│   │   └── session.py                    # Async engine, init_db
│   ├── integrations/
│   │   ├── jira/                         # fetch_ticket, push_qa_report (ADF), hierarchy resolution
│   │   ├── confluence/                   # Page fetcher and space crawler
│   │   └── github/                       # Repo cloner and file walker
│   ├── rag/
│   │   ├── retriever.py                  # Query all 5 collections, rank results
│   │   ├── qdrant_factory.py             # Local vs server mode client
│   │   └── indexers/
│   │       ├── github_indexer.py         # Clone, chunk by semantic unit, embed
│   │       ├── confluence_indexer.py     # Crawl spaces, chunk by heading
│   │       ├── jira_indexer.py           # Fetch resolved tickets, chunk
│   │       └── qa_docs_indexer.py        # Index generated reports (feedback loop)
│   ├── ai_context_builder/
│   │   └── builder.py                    # Merge ticket + RAG into context dict with budgets
│   ├── qa_engine/
│   │   ├── engine.py                     # Claude API call, cost calculation, JSON parse
│   │   ├── prompts.py                    # System prompt, user prompt builder, feedback injection
│   │   ├── formatter.py                  # Markdown + ADF + wiki formatters
│   │   └── feedback_learner.py           # Query top-rated patterns for prompt injection
│   └── web/
│       ├── auth.py                       # In-memory session management
│       ├── flash.py                      # Flash message cookie helper
│       ├── templates_config.py           # Jinja2 setup, render() helper with current_user injection
│       ├── routes/                       # auth, dashboard, tickets, rag, settings, jira_config
│       └── templates/                    # base.html + all page templates
├── config/
│   └── .gitkeep                          # Mount point for custom system_prompt.txt
├── docs/
│   └── qa_reports/                       # Generated Markdown report files
├── .env.example
├── docker-compose.yml
├── Dockerfile
└── pyproject.toml
```

---

## Token and Cost Tracking

| Provider | Model | Input | Output | Avg cost per ticket |
|----------|-------|-------|--------|---------------------|
| **Anthropic** | claude-sonnet-4-6 | $3.00/MTok | $15.00/MTok | ~$0.08–0.12 |

All token counts and costs are stored in `qa_reports` and displayed in the dashboard and report detail pages. The dashboard shows cumulative cost across all reports.

---

## License

MIT
