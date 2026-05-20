# Claude Token Usage Map

**Rule:** If it's fetch, format, store, post, search, or transform — do it without Claude.
Claude tokens are spent ONLY on the QA reasoning step — one call per ticket, nothing else.

---

## Pipeline Efficiency — Current State

| What changed | Before | After |
|---|---|---|
| Jira ticket fetch | `JiraClient` (atlassian SDK) | `fetch_ticket()` — direct httpx REST |
| Object creation per request | 4 new objects every request | Module-level singletons, created once |
| Posting QA comment | `JiraClient().post_qa_comment()` | `push_qa_report()` — direct httpx REST |
| Manual analyze endpoint | Returned JSON only | `post_to_jira=True` flag posts directly |
| Key mismatch | `summary` vs `title` crash risk | `fetch_ticket()` returns both, plus `retrieval_query`, `acceptance_criteria` |
| Webhook comment posting | Re-instantiated JiraClient | `post_to_jira=True` in `agent.analyze()` |

---

## Full Flow — Token Spend Map

```
Jira webhook fires  (or POST /qa/analyze)
        |
        v
fetch_ticket(ticket_id)             <-- NO Claude  [jira/utils.py]
        |
        v
RAGRetriever.retrieve()             <-- NO Claude  [rag/retriever.py]
  - OpenAI embed query (not Claude)
  - Qdrant vector search
        |
        v
AIContextBuilder.build()            <-- NO Claude  [ai_context_builder/builder.py]
  - Pure Python dict assembly
        |
        v
QAIntelligenceEngine.generate()     <-- CLAUDE CALLED HERE (once per ticket)
        |
        v
format_qa_comment(result)           <-- NO Claude  [qa_engine/formatter.py]
        |
        v
push_qa_report(ticket_id, report)   <-- NO Claude  [jira/utils.py]
        |
        v
DB write (generated_reports)        <-- NO Claude
```

**Claude is called exactly once per ticket. Every other step costs zero Claude tokens.**

---

## NO Claude Token — All Utility Functions

### Jira — `app/integrations/jira/utils.py`

| Function | What it does | Used by |
|---|---|---|
| `fetch_ticket(ticket_id)` | Full ticket data via Jira REST v3, returns normalized dict with `title`, `acceptance_criteria`, `retrieval_query` | `qa_agent.py` Step 1 |
| `fetch_comments(ticket_id)` | All comments on a ticket | Ad-hoc, future batch use |
| `fetch_issue_links(ticket_id)` | Linked tickets — parent, blocks, approvals | Ad-hoc |
| `fetch_transitions(ticket_id)` | Available workflow transitions | `transition_ticket()` |
| `push_comment(ticket_id, body)` | Post raw markdown comment to a ticket | `push_qa_report()` |
| `push_qa_report(ticket_id, report)` | Post QA report — accepts dict or string, formats if dict | `qa_agent.py` Step 5, `webhooks.py` |
| `transition_ticket(ticket_id, name)` | Move ticket to a new status by name | Future: auto-close after QA |
| `search_tickets(jql)` | JQL search, returns list of ticket summaries | Future: batch processing |
| `build_retrieval_query(...)` | Build RAG search query from ticket fields | `fetch_ticket()` internally |

### GitHub — `app/rag/indexers/github_indexer.py`

| Function | What it does |
|---|---|
| `CodeChunker.chunk_file()` | Chunk source file by semantic unit (class/function/component) |
| `GitHubIndexer.index_repo()` | Clone + walk + chunk + embed + upsert to Qdrant |
| `GitHubIndexer._walk_files()` | Walk repo files filtered by extension and skip dirs |
| `GitHubIndexer._inject_pat()` | Inject GitHub PAT into clone URL for private repos |
| `Repo.clone_from()` | Shallow git clone via gitpython |
| `repo.remotes.origin.pull()` | Pull latest on already-cloned repo |

### Confluence — `app/integrations/confluence/client.py` + `app/rag/indexers/confluence_indexer.py`

| Function | What it does |
|---|---|
| `ConfluenceClient.get_all_pages()` | Fetch all pages from a Confluence space via REST |
| `ConfluenceClient._extract_text()` | Strip Atlassian storage XML to plain text |
| `ConfluenceChunker.chunk_page()` | Split Confluence page into heading sections |
| `ConfluenceIndexer.index_space()` | Index all pages from one space into Qdrant |
| `ConfluenceIndexer.index_all()` | Index all configured spaces (priority 1–3) |

### Embeddings — `app/rag/indexers/`

| Function | What it does | API used |
|---|---|---|
| `GitHubIndexer._embed_and_upsert()` | Embed code chunks + upsert to Qdrant | OpenAI (not Claude) |
| `GitHubIndexer._ensure_collection()` | Create Qdrant collection if missing | Qdrant |
| `ConfluenceIndexer._embed_and_upsert()` | Embed doc chunks + upsert to Qdrant | OpenAI (not Claude) |

### RAG Retrieval — `app/rag/retriever.py`

| Function | What it does | API used |
|---|---|---|
| `RAGRetriever.retrieve()` | Embed query + search all 5 Qdrant collections | OpenAI embed + Qdrant |
| `RAGRetriever._embed()` | Embed a query string | OpenAI text-embedding-3-large |
| `RAGRetriever._search()` | Search one Qdrant collection via `query_points()` | Qdrant |

### AI Context Builder — `app/ai_context_builder/builder.py`

| Function | What it does |
|---|---|
| `AIContextBuilder.build()` | Assembles ticket data + RAG chunks into structured context dict |
| `_summarize_chunks()` | Concatenates and trims chunks by source and char limit |

### Formatting / Output — `app/qa_engine/formatter.py`

| Function | What it does |
|---|---|
| `format_qa_comment()` | Convert QA result dict to Jira wiki markup (h2/h3/bullets) |

### Webhook Handler — `app/api/endpoints/webhooks.py`

| Function | What it does |
|---|---|
| `POST /webhooks/jira` | Receive Jira status-change webhook, validate signature, enqueue background task |
| `_process_ticket()` | Background task — calls `agent.analyze(post_to_jira=True)`, no extra Claude |
| `_verify_signature()` | HMAC-SHA256 validation of Jira webhook secret |

### Agent Singletons — `app/agents/qa_agent.py`

| Singleton | What it is | Why singleton |
|---|---|---|
| `_retriever` | `RAGRetriever` | Holds OpenAI + Qdrant clients — expensive to re-create |
| `_context_builder` | `AIContextBuilder` | Pure Python, cheap — singleton for consistency |
| `_qa_engine` | `QAIntelligenceEngine` | Holds Anthropic client — expensive to re-create |

---

## YES Claude Token — One Place Only

### `app/qa_engine/engine.py` → `QAIntelligenceEngine.generate()`

**Input assembled before Claude is called (all free):**

| Input field | Source |
|---|---|
| `ticket_id`, `feature_title`, `description` | `fetch_ticket()` |
| `acceptance_criteria`, `priority`, `labels` | `fetch_ticket()` |
| `parent_context`, `epic_context`, `recent_comments` | `fetch_ticket()` |
| `business_context` | Qdrant `confluence_docs` collection |
| `technical_context` | Qdrant `github_backend` / `github_frontend` collections |
| `existing_qa_patterns` | Qdrant `qa_docs` collection |
| `historical_risks` | Qdrant `jira_history` / `historical_bugs` collections |

**Claude output (structured JSON):**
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

**After Claude returns — zero more Claude tokens:**
- `format_qa_comment(result)` → Jira wiki markup
- `push_qa_report(ticket_id, report)` → posted to Jira via REST
- DB write → stored in `generated_reports`

---

## Future Functions to Build (All No-Claude)

| Function | File | Why |
|---|---|---|
| `fetch_epic_tickets(epic_id)` | `jira/utils.py` | Batch QA for all tickets in an epic |
| `mark_qa_complete(ticket_id)` | `jira/utils.py` | Auto-transition ticket after QA report is posted |
| `fetch_pr_diff(repo, pr_number)` | `github/utils.py` | Pass PR diff as code context to Claude |
| `search_confluence(query, space)` | `confluence/utils.py` | Full-text search without embedding cost |
| `get_release_tickets(version)` | `jira/utils.py` | All tickets in a fix version for release QA |
| `post_slack_notification(msg)` | `notifications/slack.py` | Send QA summary to Slack on completion |
| `cache_ticket(ticket_id, data)` | `cache/redis.py` | Cache ticket data — skip Jira re-fetch within TTL |
| `is_already_processed(ticket_id)` | `db/reports.py` | Skip Claude call if ticket was already QA'd today |
| `get_qa_history(ticket_id)` | `db/reports.py` | Retrieve past QA reports for a ticket |
