# AI QA Intelligence Agent — POC v0.2.0

**Version:** 0.2.0 · **Status:** Fully Operational · **Verified:** 2026-05-23

---

## Executive Summary

The AI QA Intelligence Agent is an organizational-knowledge-aware QA platform that generates production-grade test coverage from a Jira ticket ID in under 20 seconds. It connects to your actual company knowledge — GitHub code, Confluence docs, resolved ticket history — and produces structured, risk-scored QA coverage grounded in real implementation evidence.

**The core insight:** Generic AI produces generic test cases. This system reads your codebase, your business rules, and your past incidents before generating a single test — producing coverage that is specific to your system and your reality.

---

## The Problem It Solves

A QA engineer assigned to a ticket must read the ticket, find the parent epic, locate the relevant Confluence business rules, dig through GitHub to understand the implementation, check past tickets for regression patterns, then write test cases from scratch. This takes 2–4 hours per ticket. Context is frequently missed. Depth varies by engineer.

**The agent automates the context-gathering entirely.** It reads more context than most engineers would manually gather, then applies a structured QA reasoning framework to generate coverage — in under 20 seconds.

---

## Two Ways to Trigger the System

There are two ways to start a QA analysis. Both end up running the exact same 5-step pipeline — the only difference is what starts it.

---

### Trigger Option 1 — Manual: You Provide the Ticket Number

You give the system a Jira ticket ID. That is all it needs.

```
You                         Agent
 │                            │
 │── "BT-9367" ──────────────▶│
 │   (ticket ID entered       │  Runs full 5-step pipeline
 │    in UI, CLI, or API)     │  Fetches ticket from Jira
 │                            │  Retrieves RAG context
 │                            │  Calls LLM once
 │                            │  Generates QA report
 │◀── QA report displayed ────│  (optionally posts to Jira)
```

**Three ways to trigger manually:**

| Method | How |
|--------|-----|
| **Web UI** | Dashboard → Run Analysis → enter ticket ID → click Generate |
| **CLI** | `python run_qa.py BT-9367` |
| **REST API** | `POST /qa/analyze` with `{"ticket_id": "BT-9367", "post_to_jira": true}` |

When triggered from the UI or API you can choose whether the report is also posted back to Jira as a comment. From the webhook it always posts automatically.

---

### Trigger Option 2 — Automatic: Jira Webhook

Jira detects when a ticket moves to a specific status (e.g. "Ready For QA") and sends an event to the agent automatically. **No human action required.**

```
Developer moves ticket
BT-9367 → "Ready For QA"
        │
        ▼
Jira Automation Rule fires
        │
        ▼  POST /webhooks/jira
        │  (full issue event payload)
        │
        ▼
Agent receives Jira's event
        │
        ├── Extracts ticket_id = "BT-9367"
        ├── Extracts status    = "Ready For QA"
        ├── Checks: is "Ready For QA" in JIRA_TRIGGER_STATUSES?
        │         YES → trigger analysis
        │         NO  → log the event, do nothing
        │
        ▼ (background task — Jira gets instant "received: ok" response)
        │
        ├── Runs full 5-step pipeline on BT-9367
        ├── Generates QA report
        └── Posts report as Jira comment automatically
```

**Important detail:** Jira does not send just the ticket number. Jira sends the full issue update event — a JSON payload containing the event type, the complete issue object with all fields, and the new status. The agent extracts the ticket ID and status from this payload, then checks whether the status matches any of the configured trigger statuses before deciding to run the pipeline.

**What Jira sends (simplified):**
```json
{
  "webhookEvent": "jira:issue_updated",
  "issue": {
    "key": "BT-9367",
    "fields": {
      "status": { "name": "Ready For QA" },
      "summary": "User enable/disable — admin panel",
      ...
    }
  }
}
```

**What the agent does with it:**
1. Receives the full payload at `POST /webhooks/jira`
2. Responds immediately with `{"received": "ok"}` — Jira never waits for the QA generation
3. Extracts `ticket_id = "BT-9367"` and `status = "Ready For QA"` from the payload
4. Checks `"Ready For QA"` against `JIRA_TRIGGER_STATUSES` in config
5. If matched → runs the full pipeline in the background, posts result to Jira
6. Every event (matched or not) is logged to the database for audit

**Setting up the webhook in Jira (one-time):**
1. Go to Dashboard → **Webhooks** — copy the endpoint URL
2. In Jira: Project Settings → Automation → New Rule → Issue transitioned
3. Condition: status changed to "Ready For QA" (or whichever status you use)
4. Action: Send web request → paste the endpoint URL
5. In the agent's **Webhooks** page: set `JIRA_TRIGGER_STATUSES` to match (e.g. `Ready For QA,QA Review`)
6. Optionally set a **Webhook Secret** — the agent verifies the HMAC-SHA256 signature on every request

From this point on, every ticket that moves to "Ready For QA" automatically gets a full QA report posted as a Jira comment within 10–20 seconds. Zero manual steps.

---

## The 5-Step Pipeline

```
  Jira Ticket ID
       │
       ▼
┌─────────────────────────────────────────────────────┐
│ STEP 1 — JIRA FETCH                        ~1–2s    │
│ ticket + parent AC + epic + last 5 comments         │
│ sub-task inherits parent acceptance criteria        │
└──────────────────────────┬──────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────┐
│ STEP 2 — RAG RETRIEVAL                     ~2–4s    │
│ fastembed (local, free) → 384-dim query vector      │
│ 5 Qdrant collections × top-8 chunks each            │
│ github_backend · github_frontend · confluence_docs  │
│ qa_docs · jira_history → sorted by relevance        │
└──────────────────────────┬──────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────┐
│ STEP 3 — CONTEXT BUILDER                   <0.5s    │
│ Jira fields + code chunks + business rules          │
│ + past QA reports + regression signals              │
│ Token budget: 12K (Groq) · 200K (Anthropic)         │
└──────────────────────────┬──────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────┐
│ STEP 4 — ONE LLM CALL                     ~6–12s    │
│ Provider: Groq LLaMA 3.3-70B (free)                 │
│        or Anthropic Claude Sonnet 4.6 (paid)        │
│ Guard: ticket ID must match ^[A-Z][A-Z0-9]+-\d+$    │
│ Output: structured JSON — feature analysis,         │
│         P0–P3 tests, risks, gaps, self-review       │
└──────────────────────────┬──────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────┐
│ STEP 5 — FORMAT + PUBLISH                  <0.5s    │
│ Markdown → docs/qa_reports/TICKET.md                │
│ ADF JSON → Jira comment (parent if sub-task)        │
│ PostgreSQL → tokens + cost + duration stored        │
└─────────────────────────────────────────────────────┘
```

---

## The QA Intelligence Framework

The output quality is determined by the **9-step Principal QA Architect system prompt** — a structured reasoning framework, not a generic "write test cases" instruction.

### Feature Classification (Step 1)
Before generating any tests, the model classifies the feature type and calculates a risk score:

| Type | Feature Category | Test Budget |
|------|-----------------|-------------|
| TYPE A | Display / UI Component | 20–35 tests |
| TYPE B | Simple Form / CRUD | 30–50 tests |
| TYPE C | Multi-Step Workflow | 50–75 tests |
| TYPE D | Integration / Orchestration | 70–100 tests |
| TYPE E | Migration / Deprecation | 40–70 tests |
| TYPE F | Critical Security / Payment | 80–120 tests |

**Risk score (0–50)** across five dimensions: data loss potential, security impact, user impact %, rollback complexity, integration complexity. Risk ≥ 7/10 triggers the upper end of the type's budget.

### Priority Distribution (Steps 5–6)
Tests are allocated across four priority tiers with enforced percentages:

| Priority | Budget | Focus |
|----------|--------|-------|
| **P0 Blocker** | 25–30% | Happy path + critical failure paths |
| **P1 High** | 35–45% | Edge cases, error handling, key regressions |
| **P2 Medium** | 20–25% | Secondary regressions, observability |
| **P3 Low** | 5–15% | Nice-to-have edge cases |

### Quality Controls Built Into the Prompt
- **7 consolidation rules** prevent test bloat (responsive layouts → one test, API error codes → two tests max, null/empty variations → one test)
- **Scope boundaries** hard-separate frontend from backend responsibility
- **Evidence labeling** — CONFIRMED / INFERRED / SPECULATIVE on every test; LLM blocked from inventing endpoints or services not in evidence
- **Mandatory self-review** checks budget compliance, priority distribution, and scope creep before outputting JSON
- **Test status lifecycle** — every test starts `DESIGNED`; `EXECUTED - PASS` requires human evidence

---

## RAG: 5 Qdrant Collections

| Collection | Source | What It Contributes |
|------------|--------|---------------------|
| `github_backend` | Backend repos | API handlers, permission guards, service logic |
| `github_frontend` | Frontend repos | Components, hooks, modals, feature flags |
| `confluence_docs` | Confluence spaces | Business rules, SOPs, architectural decisions |
| `qa_docs` | Past QA reports | Prior coverage — prevents duplication, surfaces gaps |
| `jira_history` | Resolved tickets | Historical bugs, regression patterns |

**Semantic chunking** — code is split by function/class/component boundary, never by token window. A permission guard stays with the function it guards. A React component stays intact. This is what makes the retrieved chunks useful rather than fragmented.

**Embeddings** — `fastembed BAAI/bge-small-en-v1.5`, 384 dimensions, runs fully locally. Zero API cost.

---

## Verified Working Features

| Feature | Status |
|---------|--------|
| 5-step QA pipeline end-to-end | ✓ Verified |
| Jira ticket fetch + parent AC inheritance | ✓ Verified |
| RAG retrieval across all 5 collections | ✓ Verified |
| Groq LLM integration (free tier) | ✓ Verified |
| Anthropic Claude integration (paid) | ✓ Verified |
| Jira comment posting (ADF format) | ✓ Verified |
| Markdown report generation | ✓ Verified |
| PostgreSQL persistence | ✓ Verified |
| Per-ticket token + cost tracking | ✓ Verified |
| Jira ticket ID guard (blocks invalid IDs) | ✓ Verified |
| Web dashboard — all 7 pages | ✓ Verified |
| Settings UI — edit credentials from browser | ✓ Verified |
| System prompt editor — no restart needed | ✓ Verified |
| GitHub repo indexing (semantic chunking) | ✓ Verified |
| Confluence indexing | ✓ Verified |
| Jira history indexing | ✓ Verified |
| Webhook receiver + auto-trigger | ✓ Verified |
| Docker Compose full stack | ✓ Verified |
| Health endpoint (all services) | ✓ Verified |

---

## Web Dashboard

| Page | URL | Purpose |
|------|-----|---------|
| **Dashboard** | `/` | Stats (total reports, today, Jira-pushed, cost, tokens), recent reports, quick analyze |
| **QA Reports** | `/tickets` | Full report list — provider badge, cost, token counts, search |
| **Report Detail** | `/tickets/{id}` | Full rendered markdown, metadata, risk tables, priority distribution |
| **Run Analysis** | `/jira/analyze` | Enter ticket ID, run pipeline, view results inline |
| **Webhooks** | `/jira/webhooks` | Endpoint URL, Jira automation setup guide, last-50 event log |
| **Knowledge Base** | `/rag` | Manage repos, trigger indexing, live Qdrant collection stats |
| **Settings** | `/settings` | Edit all credentials, test connections, edit system prompt |

---

## Token & Cost Model

### How Tokens Are Counted

Token counts come directly from the API response — `message.usage.input_tokens` and `message.usage.output_tokens` from Anthropic's SDK. These are the same counts Anthropic uses for billing. No estimation, no tiktoken approximation.

### Cost Formula

```python
cost = (input_tokens  / 1_000_000 × input_price_per_MTok)
     + (output_tokens / 1_000_000 × output_price_per_MTok)
```

**Worked example** — claude-sonnet-4-6, typical ticket:

| | Tokens | Rate | Cost |
|-|--------|------|------|
| Input | 12,841 | $3.00/MTok | $0.038523 |
| Output | 3,942 | $15.00/MTok | $0.059130 |
| **Total** | **16,783** | | **$0.097653** |

### Provider Pricing

| Provider | Model | Input | Output | Per Ticket (avg) |
|----------|-------|-------|--------|-----------------|
| **Groq** | llama-3.3-70b-versatile | Free | Free | **$0.00** |
| **Anthropic** | claude-sonnet-4-6 | $3.00/MTok | $15.00/MTok | **~$0.097** |
| Anthropic | claude-opus-4-7 | $15.00/MTok | $75.00/MTok | ~$0.45 |
| Anthropic | claude-haiku-4-5 | $0.80/MTok | $4.00/MTok | ~$0.026 |

### At Sprint Scale

| Volume | Groq | Anthropic Sonnet |
|--------|------|-----------------|
| 10 tickets | $0.00 | ~$0.97 |
| 50 tickets | $0.00 | ~$4.85 |
| 200 tickets | $0.00 | ~$19.50 |

**vs. Manual effort:** 50 tickets × 3 hours × $50/hr = $7,500/sprint. The AI cost is negligible.

Cost is stored per report to 6 decimal places in PostgreSQL and aggregated on the dashboard. Groq always stores `0.0` — never NULL — so `SUM(cost_usd)` is always accurate.

---

## Performance

| Stage | Duration |
|-------|----------|
| Jira fetch | 1–2s |
| RAG retrieval (5 collections, parallel) | 1–3s |
| Context building | <0.5s |
| LLM call — Groq | 4–8s |
| LLM call — Anthropic | 6–12s |
| Format + persist | <0.5s |
| **Total (Groq)** | **~8–15s** |
| **Total (Anthropic)** | **~10–20s** |

---

## Setup

```bash
# 1. Configure
cp .env.example .env
# Set: GROQ_API_KEY, JIRA_URL, JIRA_EMAIL, JIRA_API_TOKEN, ADMIN_PASSWORD, SECRET_KEY

# 2. Start
bash start.sh          # WSL
.\start_services.ps1   # Windows PowerShell
# Prints access URL: http://172.24.x.x:8083

# 3. Index knowledge base
# Dashboard → Knowledge Base → Add repos → Index → Index Confluence → Index Jira History

# 4. Run first analysis
# Dashboard → Run Analysis → enter ticket ID → Generate QA Coverage

# 5. Verify
curl http://localhost:8083/health
# → {"status":"ok","checks":{"app":"ok","postgres":"ok","qdrant":"ok","redis":"ok"}}
```

**First run:** 3–5 min (Docker build). Subsequent starts: ~15 seconds.

---

## What's Next: v0.3.0

v0.2.0 proves the core value proposition — organizational-knowledge-aware QA coverage, generated automatically, grounded in real code and business rules.

v0.3.0 enhances this foundation with a **two-agent architecture**: Groq as skill-guided writer, Claude as independent reviewer. The result is explicit layer guarantees, independent quality assurance, and a living methodology document that evolves without code changes.

See [`POC_v0.3.0.md`](POC_v0.3.0.md) for the full design.
