# AI QA Intelligence Agent — POC v0.3.0

**Version:** 0.3.0 · **Status:** Designed — Architecture finalised, implementation planned · **Date:** 2026-05-23

---

## Built on a Proven Foundation

v0.2.0 validated the core hypothesis: one well-structured LLM call, given real organizational knowledge through RAG, produces meaningful, actionable QA coverage in under 20 seconds. That is the foundation. It works.

v0.3.0 is the next layer — a two-agent enhancement that adds explicit layer guarantees, independent quality review, and a living methodology document that evolves without touching code. Every piece of v0.2.0 carries forward. What changes is how the generation and review are orchestrated.

---

## The Architectural Upgrade

v0.2.0 bundles three concerns into one integrated call:

```
v0.2.0 — Proven integrated MVP:
  ╔════════════════════════════════════════════════════╗
  ║  METHODOLOGY  +  EXECUTION  +  QUALITY REVIEW      ║
  ║  (how to do QA)  (generate)   (self-review step)   ║
  ║              ONE CLAUDE CALL                       ║
  ╚════════════════════════════════════════════════════╝
```

v0.3.0 assigns each concern to the component best suited for it:

```
v0.3.0 — Three dedicated components:

  ┌───────────────────┐  ┌───────────────────┐  ┌───────────────────┐
  │   METHODOLOGY     │  │    EXECUTION      │  │  QUALITY REVIEW   │
  │                   │  │                   │  │                   │
  │  OpenClaw QA      │  │  Groq LLaMA       │  │  Claude Sonnet    │
  │  Skill v1.0       │  │  3.3-70B          │  │  Review Agent     │
  │                   │  │                   │  │                   │
  │  Versioned doc    │  │  Follows skill    │  │  Independent      │
  │  Edit to evolve   │  │  step-by-step     │  │  reviewer         │
  │  No rebuild       │  │  FREE tier        │  │  Fresh RAG        │
  └───────────────────┘  └───────────────────┘  └───────────────────┘
```

The upgrade delivers four immediate gains:
- **Explicit layer guarantees** — the skill document enforces minimum test counts per layer
- **Independent review** — Claude reviews what Groq produced, not its own output
- **Fresh targeted RAG** — Claude queries for "what was missed" not "what is the feature"
- **Living methodology** — update `qa_skill_process.md` and the next run uses it

---

## Two Ways to Trigger the System

The trigger mechanism in v0.3.0 is identical to v0.2.0. Both options feed into the same enhanced pipeline.

---

### Trigger Option 1 — Manual: You Provide the Ticket Number

```
You                           Agent
 │                              │
 │── "BT-9367" ────────────────▶│
 │   (UI / CLI / REST API)      │  Runs full v0.3.0 pipeline
 │                              │  Groq writes → Claude reviews
 │◀── QA report + review audit ─│  Posts to Jira if selected
```

| Method | How |
|--------|-----|
| **Web UI** | Dashboard → Run Analysis → enter ticket ID → Generate |
| **CLI** | `python run_qa.py BT-9367` |
| **REST API** | `POST /qa/analyze` with `{"ticket_id": "BT-9367", "post_to_jira": true}` |

---

### Trigger Option 2 — Automatic: Jira Webhook

When a ticket moves to a configured status in Jira, the agent triggers automatically — no human action needed.

```
Developer moves BT-9367 → "Ready For QA"
        │
        ▼
Jira Automation Rule fires
        │
        ▼  POST /webhooks/jira
        │  Jira sends the full issue event payload
        │
        ▼
Agent receives the event — responds "ok" immediately
        │
        ├── Extracts ticket_id = "BT-9367"
        ├── Extracts status    = "Ready For QA"
        └── Is "Ready For QA" in JIRA_TRIGGER_STATUSES?
                YES → run pipeline in background
                NO  → log event, done

Background (10–20 seconds):
        │
        ├── Groq writes coverage (skill-guided, free)
        ├── Claude reviews + patches (independent, targeted RAG)
        ├── Confidence gate: approved → post to Jira
        └── Full QA report posted as Jira comment automatically
```

**What Jira sends** is not just the ticket number — it sends the full issue update event (event type, complete issue object, new status, all fields). The agent extracts the ticket ID and status from this payload, checks the status against the configured trigger list, and only runs the pipeline on a match. Every event — matched or not — is logged to the database.

**One-time Jira setup:**
1. Dashboard → **Webhooks** → copy the endpoint URL
2. Jira: Project Settings → Automation → New Rule → Issue transitioned → target status
3. Action: Send web request → paste the URL
4. Agent Webhooks page: set `JIRA_TRIGGER_STATUSES` (e.g. `Ready For QA,QA Review`)
5. Optionally set a **Webhook Secret** for HMAC-SHA256 signature verification

From this point: every ticket that reaches the trigger status gets a full two-agent QA report posted to Jira within 20 seconds. Zero manual steps.

---

## The Full v0.3.0 Pipeline

```
  Jira Ticket ID
       │
       ▼
┌──────────────────────────────────────────────────────────────┐
│ STEP 1 — JIRA FETCH  (unchanged from v0.2.0)        ~1–2s    │
│ ticket + parent AC + epic + comments                         │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│ STEP 2 — GENERATION RAG  (Groq's context)           ~2–4s    │
│ 4 standard queries: components, endpoints,                   │
│ business domain, historical tickets                          │
│ → rag_context_v1  ("what is this feature?")                  │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│ STEP 3 — GROQ WRITER AGENT                          ~5–8s    │
│ Model: llama-3.3-70b-versatile  (FREE)                       │
│ Injected with: OpenClaw QA Skill v1.0                        │
│                                                              │
│ Skill Step 1 — TICKET PARSING                                │
│   Extract entities: endpoints, components, DB fields,        │
│   feature flags, roles, HTTP codes, services, events         │
│   Classify type: new feature / permission / bug / migration  │
│   Score risk 1–10 across 7 weighted factors                  │
│                                                              │
│ Skill Step 2 — RAG QUERY STRATEGY                            │
│   Standard + classification-specific queries                 │
│   Reject chunks with similarity < 0.72                       │
│   Flag low-context layers (< 3 relevant chunks)              │
│                                                              │
│ Skill Step 3 — MANDATORY TRIGGERS                            │
│   API endpoint found  → 401/403/404/500 REQUIRED             │
│   Feature flag found  → ON/OFF/mid-session REQUIRED          │
│   DB write found      → concurrent write, rollback REQUIRED  │
│   Modal found         → focus trap, ESC, restore REQUIRED    │
│   Permission role     → has access / no access REQUIRED      │
│   Async operation     → loading/success/error/timeout        │
│   Form found          → valid/invalid/double-click REQUIRED  │
│                                                              │
│ Skill Step 4 — LAYER MINIMUMS (12 layers enforced)           │
│   Functional ≥5 · UI/UX ≥3 · Data ≥3 · Network ≥4            │
│   Validation ≥3 · API ≥4 · Observability ≥2                  │
│   Accessibility ≥2 · Deployment ≥2 · Risks ≥2                │
│   Missing Validations ≥2 · Regression ≥2                     │
│   Risk score 8–10: all minimums increase 50–100%             │
│                                                              │
│ Skill Step 5 — PRE-OUTPUT CHECKLIST (10 mandatory checks)    │
│   All layers meet minimums · No invented entities            │
│   No duplicates · HIGH risks have test coverage              │
│   All triggers covered · No PASS status in output            │
│                                                              │
│ Output: coverage JSON + _skill_meta                          │
│   _skill_meta: skill_version, ticket_type, risk_score,       │
│   entities_found, confidence (0.0–1.0),                      │
│   mandatory_triggers_found, mandatory_triggers_covered       │
│                                                              │
│ Confidence routing:                                          │
│   ≥ 0.9  → proceed to Claude review (light touch)            │
│   0.7–0.89 → proceed to Claude review (standard patch)       │
│   0.5–0.69 → proceed to Claude review (heavier patch)        │
│   < 0.5  → route to full Claude generation (v0.2.0 path)     │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│ STEP 4 — REVIEW RAG  (Claude's fresh context)       ~1–2s    │
│ New queries built from _skill_meta — not Groq's queries      │
│                                                              │
│ Q1: "[entities_found] error handling edge cases"             │
│ Q2: "[endpoint paths] permission boundary implementation"    │
│ Q3: "[feature_flag_name] condition checks in codebase"       │
│ Q4: "[low_context_layers] related business rules"            │
│ Q5: similar tickets with production incidents → jira_history │
│                                                              │
│ → rag_context_v2  ("what did Groq likely miss?")             │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│ STEP 5 — CLAUDE REVIEW AGENT                        ~5–9s    │
│ Model: claude-sonnet-4-6  (review only — not generation)     │
│ Persona: Senior QA Manager reviewing a junior engineer       │
│                                                              │
│ Five review criteria:                                        │
│                                                              │
│ ① MANDATORY TRIGGER COVERAGE                                 │
│   triggers_found vs triggers_covered from _skill_meta        │
│   Any trigger found but uncovered = automatic gap            │
│                                                              │
│ ② LAYER MINIMUM ENFORCEMENT                                  │
│   Count per layer against qa_skill_process.md floors         │
│   Any layer below minimum → patch before approval            │
│                                                              │
│ ③ EVIDENCE GROUNDING                                         │
│   Every test must reference a real entity from ticket/RAG    │
│   Invented entities → removed or rewritten with evidence     │
│                                                              │
│ ④ PRODUCTION RISK COMPLETENESS                               │
│   Every HIGH risk_area → at least one test case              │
│   If missing → add test or escalate to missing_validations   │
│                                                              │
│ ⑤ ACCEPTANCE CRITERIA COVERAGE                               │
│   Every AC point → mapped to at least one test               │
│   Target ≥ 90% AC coverage (9 of 10 minimum)                 │
│                                                              │
│ Rule: patch only the gaps — never rewrite correct tests      │
│                                                              │
│ Output: merged coverage JSON + _review_meta                  │
│   _review_meta: gaps_found, gaps_patched, cases_added,       │
│   cases_removed, ac_points_covered, final_confidence,        │
│   approved, approval_reason                                  │
│                                                              │
│ approved: true  → publish to Jira                            │
│ approved: false → route to full Claude generation            │
└──────────────────────────────┬───────────────────────────────┘
                               │
                               ▼
┌──────────────────────────────────────────────────────────────┐
│ STEP 6 — PUBLISH  (unchanged mechanism from v0.2.0) <0.5s    │
│ Markdown → docs/qa_reports/                                  │
│ ADF JSON → Jira comment (parent if sub-task)                 │
│ PostgreSQL → _review_meta stored alongside result            │
└──────────────────────────────────────────────────────────────┘
```

---

## The OpenClaw QA Skill: Living Methodology

The most significant architectural shift in v0.3.0 is not the two-agent flow — it is extracting the QA methodology from the system prompt into a **versioned, standalone document**: `docs/qa_skill_process.md`.

### What It Contains

| Section | Content |
|---------|---------|
| Step 1 — Ticket Parsing | 8 entity types, 6 ticket classification types, 7-factor risk scoring (1–10) |
| Step 2 — RAG Strategy | Standard + classification-specific queries, 0.72 similarity threshold, low-context handling |
| Step 3 — Mandatory Triggers | 9 trigger rules — API endpoints, flags, modals, permissions, forms, async ops |
| Step 4 — Layer Minimums | Floor counts for all 12 layers, elevated for high-risk tickets |
| Step 5 — Pre-Output Checklist | 10 mandatory checks, confidence score definition |

### The Upgrade Difference

| | v0.2.0 | v0.3.0 |
|-|--------|--------|
| Update QA methodology | Edit system prompt → rebuild → redeploy | Edit `qa_skill_process.md` → done |
| Version tracking | Git history of a Python file | Dedicated document with version log |
| Methodology A/B testing | Requires two deployments | Update doc, compare results in dashboard |

### The Self-Improving Loop

```
Review agent adds "focus trap" to 8 of last 10 modal tickets
           │
           ▼
Add to qa_skill_process.md Step 3:
  "If modal found → focus trap (Tab) test is REQUIRED"
           │
           ▼
Groq now generates focus trap tests automatically
           │
           ▼
Metric: cases_added for this gap type drops to 0
  → skill update confirmed effective
```

The `gaps_found` log from every review is the primary input for skill evolution. The system learns from what it consistently misses and encodes that knowledge permanently — with no code changes required.

---

## Claude as Reviewer: The Right Tool for the Right Job

### Why Review Costs Less Than Generation

Reviewing a structured document consumes ~40% of the output tokens of generating one from scratch. Claude reads Groq's coverage JSON, checks it against five criteria, and writes patch tests only for identified gaps. It does not rewrite what is already correct.

| Scenario | Input tokens | Output tokens | Cost (Sonnet 4.6) |
|----------|-------------|---------------|-------------------|
| v0.2.0 full generation | ~12,000 | ~4,000 | ~$0.096 |
| v0.3.0 light review | ~6,000 | ~1,000 | ~$0.033 |
| v0.3.0 standard review + patches | ~8,000 | ~2,000 | ~$0.054 |
| v0.3.0 heavy patch review | ~9,000 | ~2,500 | ~$0.065 |
| Full Claude generation (< 0.5 confidence) | ~12,000 | ~4,000 | ~$0.096 |

**Weighted average (80% standard, 15% heavy, 5% full):** ~$0.051/ticket — a **47% reduction** from v0.2.0, with higher quality output.

### Why Independent Review Produces Better Coverage

A reviewer who did not generate the output brings a different perspective. Claude reads Groq's work cold — no commitment to the choices Groq made, no shared blind spots. This is the same reason peer code review catches different issues than self-review.

Combined with `_skill_meta` (which tells Claude exactly what Groq found, what it covered, and where it flagged low confidence), Claude enters the review already knowing where to focus.

### Why Fresh RAG Matters

Groq queried: *"what is this feature?"*
Claude queries: *"what does the codebase tell me about what Groq may have missed?"*

Different intent produces different chunks. Claude's review is not limited to what Groq already knew — it actively retrieves new evidence that Groq's generation-oriented queries would never surface.

---

## Architecture Comparison

| Dimension | v0.2.0 | Option A: 3× Claude | Option B: 2× Claude | v0.3.0 |
|-----------|--------|---------------------|---------------------|--------|
| Architecture | Integrated single call | 3 sequential calls | 2 Claude agents | Skill + Groq + Claude review |
| Methodology | Integrated prompt | Inside prompts | Inside prompts | **Versioned document** |
| Generator | Claude | Claude | Claude | **Groq (free)** |
| Reviewer | Self-review step | Same Claude | Second Claude | **Independent Claude** |
| RAG in review | — | — | Reused chunks | **Fresh targeted queries** |
| Layer guarantee | Prompt-enforced | Prompt-enforced | Prompt-enforced | **Skill-enforced minimums** |
| AC coverage tracking | — | — | Partial | **Per-point mapping** |
| Methodology updates | Redeploy | Redeploy | Redeploy | **Edit one file** |
| Cost per ticket | $0.096 | $0.23 | $0.46 | **$0.051** |
| Coverage quality | Strong MVP | Good | Excellent | **Excellent** |

**v0.3.0 is the only option that improves quality and reduces cost simultaneously.** All other multi-call options improve quality by adding Claude calls — which increases cost linearly. v0.3.0 uses free Groq for structured generation and reserves Claude for the higher-value review role.

---

## The Confidence Gate

```
Groq outputs: confidence 0.0 – 1.0

  ≥ 0.9 ────────→ Claude review (light)     ~$0.033   "All checks passed"
  0.7–0.89 ─────→ Claude review (standard)  ~$0.054   Patch 2–4 gaps
  0.5–0.69 ─────→ Claude review (heavy)     ~$0.065   Patch multiple layers
  < 0.5 ────────→ Full Claude generation    ~$0.096   v0.2.0 proven path

Claude review output:
  approved: true  ──→ publish to Jira (provider: "groq+claude_review")
  approved: false ──→ full Claude generation (provider: "anthropic_full")
```

The < 0.5 confidence routing means Groq quality is never a reliability risk. For unusual tickets, complex domains, or low RAG context, the system routes to the proven v0.2.0 full-Claude path. Users always receive quality output — the two-agent architecture is an optimisation, not a reliability trade-off.

---

## Quality Improvement: Three Compounding Factors

**Factor 1 — Skill focuses Groq on execution, not methodology reasoning**
In v0.2.0, the model reasons about QA methodology and applies it simultaneously. In v0.3.0, the methodology is pre-decided in the skill document. Groq's capacity goes entirely to executing explicit steps — producing more consistent, measurable output.

**Factor 2 — Independent reviewer brings a fresh perspective**
Claude reads Groq's output without having generated it. No shared decisions, no shared blind spots. The `_skill_meta` block tells Claude exactly where Groq flagged uncertainty — so it knows where to focus attention before reading a single test case.

**Factor 3 — Fresh RAG surfaces evidence Groq never had**
Groq retrieves context for generation. Claude retrieves context for gap detection. Different queries, different chunks, different evidence. Claude's review is grounded in information it independently retrieved — not a re-read of what Groq already knew.

These three factors compound: better initial generation + independent review + fresh evidence = higher first-pass quality at lower total cost.

---

## Observability: New Metrics Unlocked

The two-agent architecture produces a layer of observability the integrated v0.2.0 pipeline does not have:

| Metric | What It Signals | Action |
|--------|-----------------|--------|
| `groq_confidence_input` avg | Is the skill working? | Low → update skill for that ticket type |
| `cases_added` per review | How much did Claude add? | High → improve skill coverage rules |
| `cases_removed` per review | How many invented cases found? | High → tighten evidence rules in skill |
| `approved` rate | % going through review path | Target > 85% |
| `ac_points_covered / total` | Are we reading tickets correctly? | Low → improve Step 1 parsing |
| Top gap types in `gaps_found` | What does skill consistently miss? | Promote to mandatory trigger in skill |

The `gaps_found` log from every review feeds directly into skill improvement decisions. The system produces its own roadmap for quality enhancement.

---

## Implementation Plan

All v0.2.0 components carry forward. v0.3.0 adds targeted new components and modifies the orchestration layer:

| Component | Change | Description |
|-----------|--------|-------------|
| `app/qa_engine/engine.py` | Modify | Inject skill document into Groq call; parse `_skill_meta` and `confidence` |
| `app/qa_engine/review_engine.py` | **New** | Claude review call: fresh RAG queries, 5-criteria evaluation, gap patching |
| `app/agents/qa_agent.py` | Modify | Orchestrate two-agent flow; confidence routing; full-Claude path for < 0.5 |
| `app/rag/retriever.py` | Modify | Add `retrieve_for_review(skill_meta)` using review-specific query templates |
| `app/db/models.py` | Modify | Add `review_meta` JSON column, `groq_confidence` float column |
| `app/web/templates/tickets/detail.html` | Modify | Show review audit trail: gaps found, cases added/removed, AC coverage % |
| `app/web/templates/dashboard/index.html` | Modify | Add Groq approval rate stat, avg cases added by review |
| `docs/qa_skill_process.md` | **Living doc** | Update as skill evolves — no code changes required |

**Estimated implementation:** 3–4 focused sessions. Architecture fully designed. Remaining work is wiring.

---

## The Upgrade in One View

| | v0.2.0 MVP | v0.3.0 Enhancement |
|-|------------|-------------------|
| **What generates tests** | Claude (one integrated call) | Groq (skill-guided, free) |
| **What reviews tests** | Built-in self-review step | Independent Claude agent |
| **What drives methodology** | System prompt | Versioned skill document |
| **RAG strategy** | Single generation query set | Generation + fresh review queries |
| **Layer completeness** | Prompt-enforced | Skill-enforced minimums, measurable |
| **AC coverage** | Implicit | Tracked per-point, reported |
| **Methodology updates** | Code change + rebuild | Edit one document |
| **Cost per ticket** | ~$0.096 | ~$0.051 (47% reduction) |
| **Jira push gate** | Automatic | Confidence threshold + approval |

v0.3.0 is the natural evolution of a proven platform — more capable, more cost-efficient, and more evolvable, built directly on the v0.2.0 foundation.

See [`POC_v0.2.0.md`](POC_v0.2.0.md) for the current working system.
