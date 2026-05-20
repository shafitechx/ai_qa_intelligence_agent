# AI QA Intelligence Agent — System Showcase

**For:** Developers & Managers
**Built by:** srahman@talentnet.com
**Date:** 2026-05-20
**Status:** Core pipeline built — one API key (`ANTHROPIC_API_KEY`) away from going live

---

## What Is This?

A system that reads a Jira ticket and automatically generates a full QA test coverage report — using your organization's own codebase, Confluence docs, and historical QA knowledge as context.

**You give it a ticket number. It gives you back a complete QA report — posted directly into the Jira ticket.**

It does not produce generic AI test cases. It reasons across your actual code, your actual business rules from Confluence, and your actual QA history to produce coverage that is specific to your system.

---

## The Problem It Solves

| Old way | With this system |
|---|---|
| QA engineer reads ticket, checks Confluence manually, checks code manually | System does all retrieval automatically |
| Test coverage depends on who is available and how much context they have | Every ticket gets consistent, thorough coverage |
| Knowledge is siloed — new QA engineers miss historical risks | Historical bug patterns and past QA are surfaced automatically |
| Time to write test cases: 1–3 hours per ticket | Time to get a report: seconds |
| Repeated Claude/ChatGPT calls for every data fetch | Claude called exactly once per ticket — everything else is free REST calls |

---

## How It Works — Simple Version

```
You type:  POST /qa/analyze  {"ticket_id": "BLT-1043", "post_to_jira": true}

System:
  1. Fetches BLT-1043 from Jira                     (free — REST API call)
  2. Searches your GitHub code for relevant chunks   (free — vector search)
  3. Searches your Confluence docs for context       (free — vector search)
  4. Assembles everything into a structured prompt   (free — pure Python)
  5. Sends ONE request to Claude AI                  (ONE token spend)
  6. Posts the QA report back to BLT-1043 in Jira   (free — REST API call)

Result: Full QA report with test cases in BLT-1043 within seconds.
```

---

## How It Works — Technical Version

### Architecture

```
                    ┌─────────────────────────────────────────────┐
                    │           Input Sources                      │
                    │  Jira Ticket  GitHub Repos  Confluence Docs  │
                    └──────────────────┬──────────────────────────┘
                                       │
                    ┌──────────────────v──────────────────────────┐
                    │         RAG Pipeline (No Claude)             │
                    │                                              │
                    │  fetch_ticket()     → ticket data + fields   │
                    │  RAGRetriever       → semantic code search    │
                    │  RAGRetriever       → semantic doc search     │
                    │  AIContextBuilder   → assemble context dict   │
                    └──────────────────┬──────────────────────────┘
                                       │
                    ┌──────────────────v──────────────────────────┐
                    │     Claude AI — ONE call per ticket          │
                    │                                              │
                    │  Input:  assembled context (ticket +         │
                    │          relevant code + relevant docs +     │
                    │          historical QA patterns)             │
                    │                                              │
                    │  Output: structured QA JSON                  │
                    └──────────────────┬──────────────────────────┘
                                       │
                    ┌──────────────────v──────────────────────────┐
                    │         Output Pipeline (No Claude)          │
                    │                                              │
                    │  format_qa_comment()   → Jira wiki markup    │
                    │  push_qa_report()      → posted to ticket    │
                    │  DB write              → stored for history   │
                    └─────────────────────────────────────────────┘
```

### RAG — Why It Matters

RAG = Retrieval-Augmented Generation. Instead of asking Claude to "just know" your system, we:

1. **Index your codebase** — 5 repos, 2,686 files, 3,251 semantic chunks stored in Qdrant
2. **Index your Confluence** — 6 spaces (Architecture, Dev Team, DevOps, Deployments, Agile, Code Brigade)
3. When a ticket comes in, **search** for only the most relevant 5 chunks per source
4. Pass those chunks to Claude as context

Claude sees your actual code and docs. Generic AI tools do not.

### Semantic Chunking Strategy

Code is never split randomly. It is chunked by semantic unit:

| File type | Chunked by |
|---|---|
| Python | Per function / class block |
| TypeScript / JavaScript | Per function, class, or React component |
| PHP | Per class, interface, trait, or function |
| Markdown / RST | Per heading section |
| YAML / Config | Whole file (usually small) |

This means when Claude searches for "resume parsing", it gets the actual `parseResume()` function — not a random 400-token window that might start mid-function.

---

## Framework & Technology Stack

| Layer | Technology | Why |
|---|---|---|
| API Server | **FastAPI** (Python) | Async, fast, auto-docs at `/docs` |
| AI Reasoning | **Claude AI** (Anthropic) — `claude-sonnet-4-6` | Best reasoning for QA analysis |
| Embeddings | **fastembed** `BAAI/bge-small-en-v1.5` (384 dimensions) | No API key, no cost, runs locally, ~45MB model |
| Vector Database | **Qdrant** v1.18 | Stores all code + doc embeddings, runs locally |
| Jira / Confluence | **Atlassian REST API v3** + direct `httpx` | No SDK overhead |
| GitHub | **gitpython** + GitHub REST API | Repo cloning + PAT auth |
| Config | **Pydantic Settings** | Type-safe env var loading |
| Logging | **structlog** | Structured JSON logs |
| Background Tasks | **FastAPI BackgroundTasks** | Webhook processing without blocking |

**Not used:** LangChain, LlamaIndex, local LLMs, Ollama, OpenAI, any framework that abstracts away token control.
Everything is written directly so token spend is fully visible and controllable.

---

## Token Efficiency

This is the core design principle: **Claude is called exactly once per ticket.**

### What costs Claude tokens

| Step | Tokens used |
|---|---|
| `QAIntelligenceEngine.generate()` | ~2,000–4,000 tokens per ticket (input + output) |
| **Everything else** | **0 Claude tokens** |

### What does NOT cost Claude tokens

Every other operation is a direct API call or pure Python:

- Fetching the Jira ticket → Atlassian REST API
- Searching code/docs → Qdrant vector search
- Building context → Python dict assembly
- Formatting the report → Python string formatting
- Posting the Jira comment → Atlassian REST API
- Heavy objects (RAGRetriever, QAEngine) → created once, reused across all requests

### Before vs After (optimizations made)

| Issue | Before | After | Saving |
|---|---|---|---|
| Jira fetch | atlassian SDK (heavy) | direct `httpx` REST | Fewer dependencies |
| Object creation | 4 new objects per request | Module-level singletons | Memory + init time |
| Comment posting | `JiraClient` re-instantiated | `push_qa_report()` direct REST | Simpler, faster |
| Key mismatch | Would crash silently | Fixed — `title`, `retrieval_query`, `acceptance_criteria` all aligned | Reliability |

---

## How to Use It — 3 Ways

### 1. Manual API call (Phase 0.1 — works now once keys are added)

```bash
# Analyze a ticket and get JSON back
curl -X POST http://localhost:8000/qa/analyze \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "BLT-1043"}'

# Analyze AND post the report to Jira automatically
curl -X POST http://localhost:8000/qa/analyze \
  -H "Content-Type: application/json" \
  -d '{"ticket_id": "BLT-1043", "post_to_jira": true}'
```

### 2. Jira Webhook (Phase 0.2 — fully automated)

Configure Jira to call `POST /webhooks/jira` when a ticket moves to:
- "Ready For QA"
- "QA Review"
- "Development Complete"

The system picks it up, runs the full pipeline, and posts the QA report back to the ticket — no human involved.

### 3. Direct Python (for scripting / batch)

```python
import asyncio
from app.integrations.jira.utils import fetch_ticket, push_qa_report
from app.agents.qa_agent import QAIntelligenceAgent

async def run():
    agent = QAIntelligenceAgent()
    result = await agent.analyze("BLT-1043", post_to_jira=True)
    print(result["feature_summary"])

asyncio.run(run())
```

---

## QA Report Output Format

Every report has the same structure — making it predictable and automatable:

```
Feature Summary         — plain English explanation of what was changed
Impacted Modules        — which services / components are affected
Business Rules          — rules that must hold, derived from Confluence + ticket
Functional Coverage     — "Verified [X] - PASS" test cases for happy paths
Validation Coverage     — edge cases, invalid inputs, boundary conditions
UI Coverage             — front-end flow verification (if applicable)
API Coverage            — endpoint-level test cases
Risk Areas              — what could go wrong, flagged explicitly
Missing Validations     — gaps in the existing test coverage, identified by AI
Regression Recommendations — what other areas to re-test
```

---

## What Data Is Indexed

### GitHub Repositories (3,251 chunks ready)

| Repo | Type | Language | Files | Chunks |
|---|---|---|---|---|
| ssr-community | Frontend | TypeScript | 497 | 621 |
| ssr-bench | Backend | TypeScript | 1,297 | 1,680 |
| deadpool | Backend | PHP | 374 | 385 |
| the-batman | Backend | PHP | 270 | 286 |
| green-lantern | Backend | PHP | 248 | 279 |
| **Total** | | | **2,686** | **3,251** |

### Confluence Spaces (ready to index)

| Space | Priority |
|---|---|
| ARCH — Architecture | High |
| DT — Development Team | High |
| devops — DevOps | Medium |
| DEP — Deployments | Medium |
| AD — Agile Delivery | Low |
| CB — Code Brigade | Low |

---

## API Keys — What Each One Does

A common question: "we already connected Jira, GitHub, and Confluence — why do we still need `ANTHROPIC_API_KEY`?"

Each key has a completely different job in the pipeline:

```
JIRA_API_TOKEN        → fetches the ticket (title, ACs, comments, parent, epic)
GITHUB_PAT            → clones repos, indexes code into Qdrant
Confluence            → reuses JIRA_API_TOKEN — fetches docs, indexes into Qdrant

fastembed             → converts all that text to vectors  ← NO KEY (runs locally)
Qdrant                → stores & searches those vectors    ← NO KEY (runs locally)

ANTHROPIC_API_KEY     → takes everything above and THINKS:
                        "given this ticket + this code + these docs,
                         what are the test cases, edge cases, risks,
                         and missing validations?"
```

**Without `ANTHROPIC_API_KEY`:** Jira fetch works, GitHub indexing works, Confluence indexing works, RAG retrieval works — but **QA report generation fails**. You'd have all the raw data with no reasoning applied to it.

`ANTHROPIC_API_KEY` is the **brain**. The other keys are the **data sources**. It is called exactly once per ticket in `app/qa_engine/engine.py` — nowhere else.

**Note:** Claude Code (the tool used to build this system) is a separate Anthropic subscription and does not share this API key. The app needs its own key from [console.anthropic.com](https://console.anthropic.com) → API Keys → Create.

---

## What Is Needed to Go Live

One API key is the only remaining blocker:

| Key | Where to get | What it unlocks |
|---|---|---|
| `ANTHROPIC_API_KEY` | console.anthropic.com → API Keys | The one Claude call per ticket that generates the QA report |

Jira, GitHub, Confluence, and embeddings are already configured and working.

### Go-live checklist

```
[ ] Add ANTHROPIC_API_KEY to .env             (get from console.anthropic.com)
[ ] Run: python scripts/index_github.py       (indexes all code into Qdrant — ~10 min)
[ ] Run: python scripts/index_confluence.py   (indexes all docs into Qdrant — ~5 min)
[ ] Start server: uvicorn app.main:app --reload
[ ] Test: POST /qa/analyze {"ticket_id": "BLT-1043", "post_to_jira": true}
[ ] Configure Jira webhook → POST /webhooks/jira for Phase 0.2
```

---

## What We Still Need to Improve

### Short term (before full rollout)

| Item | Priority | Effort |
|---|---|---|
| Add `cyborg-node` and other repos to the indexed GitHub repos | High | Low — add to `REPOS` list in `github_indexer.py` |
| Add Redis caching for `fetch_ticket()` — skip re-fetch within 5 min TTL | High | Medium |
| Add `is_already_processed()` — skip Claude call if ticket was QA'd today | High | Low |
| PostgreSQL tables for storing generated reports | Medium | Medium |
| `mark_qa_complete()` — auto-transition ticket after report is posted | Medium | Low |

### Medium term (Phase 0.2 production hardening)

| Item | Priority |
|---|---|
| Webhook HMAC secret configured in Jira | High |
| Rate limiting on `/qa/analyze` endpoint | Medium |
| Retry logic on Jira/OpenAI/Qdrant failures | Medium |
| `fetch_pr_diff()` — include PR code diff as additional Claude context | Medium |
| Slack notification when QA report is posted | Low |

### Long term (Phase 2+)

| Phase | What it adds |
|---|---|
| Phase 2 | Historical bug learning — patterns from past incidents fed into Qdrant |
| Phase 3 | AI-generated Cypress/Playwright test scripts from the QA report |
| Phase 4 | Production monitoring, autonomous bug reporting, Slack-native interface |

---

## How to Deploy to Production

### Option A — Docker (recommended)

```bash
# Build
docker build -t qa-intelligence-agent .

# Run with env file
docker run -p 8000:8000 --env-file .env qa-intelligence-agent

# Qdrant (separate container or use Qdrant Cloud)
docker run -p 6333:6333 qdrant/qdrant
```

### Option B — Cloud (AWS / GCP / Azure)

| Component | Service |
|---|---|
| FastAPI app | AWS ECS / GCP Cloud Run / Azure Container Apps |
| Qdrant | Qdrant Cloud (managed) — no self-hosting needed |
| PostgreSQL | RDS / Cloud SQL / Azure Database |
| Redis | ElastiCache / Memorystore / Azure Cache |
| Secrets | AWS Secrets Manager / GCP Secret Manager |

### Option C — Minimal (current dev setup)

```bash
# Qdrant running natively on Windows at localhost:6333
# Start FastAPI
uvicorn app.main:app --reload --port 8000
```

### Environment variables required in production

```env
ANTHROPIC_API_KEY=sk-ant-...        # Claude reasoning — the only AI API key needed
JIRA_URL=https://teamtalentnet.atlassian.net
JIRA_EMAIL=srahman@talentnet.com
JIRA_API_TOKEN=...                  # also used for Confluence (same Atlassian token)
CONFLUENCE_URL=https://teamtalentnet.atlassian.net/wiki
GITHUB_PAT=ghp_...
QDRANT_URL=https://your-cluster.qdrant.io  (or http://localhost:6333)
QDRANT_API_KEY=...  (if using Qdrant Cloud)
POSTGRES_URL=postgresql+asyncpg://...
REDIS_URL=redis://...
# No OPENAI_API_KEY needed — embeddings run locally via fastembed
```

---

## Project File Structure

```
ai_qa_intelligence_agent/
├── app/
│   ├── main.py                          FastAPI entry point, /health endpoint
│   ├── config.py                        All env vars via Pydantic Settings
│   ├── agents/
│   │   └── qa_agent.py                  Orchestrator — connects all steps
│   ├── api/endpoints/
│   │   ├── qa.py                        POST /qa/analyze
│   │   └── webhooks.py                  POST /webhooks/jira
│   ├── integrations/
│   │   ├── jira/
│   │   │   ├── utils.py                 fetch_ticket, push_qa_report, search_tickets ...
│   │   │   └── client.py                Legacy JiraClient (kept for reference)
│   │   └── confluence/
│   │       └── client.py                ConfluenceClient
│   ├── rag/
│   │   ├── retriever.py                 Qdrant semantic search
│   │   └── indexers/
│   │       ├── github_indexer.py        Code chunker + embedder
│   │       └── confluence_indexer.py    Doc chunker + embedder
│   ├── ai_context_builder/
│   │   └── builder.py                   Assembles context before Claude call
│   └── qa_engine/
│       ├── engine.py                    The ONE Claude call
│       ├── prompts.py                   System + user prompt templates
│       └── formatter.py                 QA dict → Jira wiki markup
├── scripts/
│   ├── clone_repos.py                   Clone + count chunks (no OpenAI key needed)
│   ├── index_github.py                  Embed code into Qdrant
│   ├── index_confluence.py              Embed docs into Qdrant
│   ├── test_github.py                   Verify GitHub PAT access
│   └── test_confluence.py               Verify Confluence connection
├── docs/
│   ├── system_showcase.md               This document
│   ├── claude_token_usage_map.md        Full token spend map
│   ├── project_understanding.md         Architecture reference
│   └── qa_reports/                      Generated QA reports per ticket
│       ├── BLT-1043_qa_coverage.md
│       └── BLT-1121_qa_coverage.md
├── repos/                               Cloned GitHub repos (git-ignored)
└── .env                                 Credentials (git-ignored)
```

---

*AI QA Intelligence Agent — built by srahman@talentnet.com — 2026-05-20*
