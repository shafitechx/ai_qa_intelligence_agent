# AI QA Intelligence Agent — Project Understanding

## What This Is

An **Organizational Knowledge-Aware QA Intelligence Platform** that:
1. Takes a Jira ticket as input
2. Retrieves organizational knowledge from Jira, GitHub repos, and Confluence via RAG
3. Uses Claude AI to reason across that knowledge
4. Generates contextual QA test coverage, edge cases, risk analysis, and missing validation detection

This is **not** a test automation generator, a Cypress bot, or a generic prompt wrapper.

---

## The Core Problem It Solves

Enterprise business logic lives across Jira tickets, Confluence docs, SOPs, release notes, and architecture docs — not just in source code. Existing AI QA tools only analyze code/prompts and produce generic, weak test cases.

This platform retrieves the **full organizational knowledge context** before reasoning, producing business-aware, contextual QA intelligence.

---

## Architecture at a Glance

```
Jira Ticket ID (input)
        ↓
OpenClaw Agent
        ↓
┌───────────────────────────────┐
│  Multi-Source RAG Retrieval   │
│  • GitHub (backend/frontend/QA repos) │
│  • Confluence (docs/SOPs/BRs) │
│  • Historical QA/Jira history │
└───────────────┬───────────────┘
                ↓
     AI Context Builder
     (consolidates all knowledge)
                ↓
     QA Intelligence Engine
     (Claude AI reasoning)
                ↓
     Structured QA Output (JSON)
     • Functional coverage
     • Validation scenarios
     • Edge cases
     • Risk analysis
     • Missing validations
     • Regression recommendations
```

---

## Tech Stack (Confirmed — Do Not Deviate)

| Layer | Technology |
|---|---|
| AI Orchestration | OpenClaw |
| AI Reasoning | Claude AI (Anthropic) |
| Vector Database | Qdrant |
| Embeddings | OpenAI Embeddings API |
| Main Database | PostgreSQL |
| Queue/Cache | Redis (optional MVP) |
| Containers | Docker |
| Knowledge Sources | Jira REST API, GitHub REST API, Confluence REST API |

**NOT used:** local LLMs, Ollama, local embedding pipelines, Laravel

---

## RAG Architecture Principles

- **Never** dump entire repos or Confluence spaces into prompts
- **Always** chunk by semantic unit (class/function/component for code; section/heading for docs; ticket for Jira)
- Retrieve ONLY what is relevant to the current ticket
- Prompt = System Role + Retrieved Context (business + technical + historical) + Task Instructions

---

## Qdrant Collections

| Collection | Source |
|---|---|
| github_backend | Backend repo (controllers, services, APIs, routes) |
| github_frontend | Frontend repo (components, pages, state, UI flows) |
| qa_docs | QA repo (test patterns, fixtures, regression suites) |
| confluence_docs | Business rules, workflows, SOPs, release notes |
| jira_history | Historical tickets, bug discussions, regression patterns |
| historical_bugs | Production incidents, flaky modules |

---

## PostgreSQL Tables

`jira_tickets` · `indexed_documents` · `embeddings_metadata` · `retrieval_logs` · `generated_reports` · `historical_risks` · `qa_knowledge` · `module_relationships`

---

## Structured QA Output Format (JSON)

```json
{
  "feature_summary": "",
  "impacted_modules": [],
  "business_rules": [],
  "functional_coverage": [],
  "validation_coverage": [],
  "ui_coverage": [],
  "api_coverage": [],
  "risk_areas": [],
  "missing_validations": [],
  "regression_recommendations": [],
  "related_documentation": []
}
```

Human-readable test case format:
```
Verified [test-case description] - PASS
```

---

## Development Phases

### Phase 0.1 — Manual Jira Ticket QA Intelligence (MVP Start)
User provides ticket ID → agent retrieves full Jira hierarchy → RAG pulls context → Claude generates QA coverage → structured output returned

### Phase 0.2 — Automated Jira Workflow QA Intelligence
Jira webhook fires on status change ("Ready For QA") → auto-posts generated QA back into the ticket as a comment

### Phase 2 — Intelligent QA Expansion (Future)
Historical bug learning, regression intelligence, PR impact analysis

### Phase 3 — Autonomous QA Engineering (Future)
AI-generated Cypress/Playwright automation, self-healing selectors

### Phase 4 — Autonomous QA Platform (Future)
Production monitoring, Slack integration, autonomous bug reporting

---

## Development Steps (Within MVP)

1. **Jira Integration** — webhook listener + ticket retrieval + parsing
2. **GitHub Repository Indexing** — clone + parse + chunk + embed
3. **Confluence Integration** — doc retrieval + indexing + embedding pipeline
4. **RAG Infrastructure** — Qdrant setup + retrieval engine + semantic search
5. **AI Context Builder** — consolidate multi-source retrievals into unified context
6. **QA Intelligence Engine** — Claude reasoning, edge cases, risk, missing validations
7. **Structured Reporting** — JSON + markdown + dashboard-ready output

---

## Credentials Needed (Before Implementation Starts)

- Jira workspace URL + Atlassian API Token
- Confluence workspace URL (same token)
- GitHub PAT (for repo cloning + API access)
- GitHub repository URLs (backend, frontend, QA repos)
- OpenAI API key (embeddings)
- Anthropic API key (Claude reasoning)
