# QA Intelligence Agent — Architecture Evolution

## Overview

This document records the architectural decisions made for the QA Intelligence Agent,
covering the progression from the initial single-call system through to the planned
Skill + Groq + Claude Review architecture.

---

## Phase 1 — Current System (Implemented)

### Architecture

```
Jira Ticket
    ↓
RAG Retrieval (5 Qdrant collections)
    ↓
Context Builder (code + confluence + ticket + history)
    ↓
ONE LLM call — Claude Sonnet 4.6 (or Groq)
  + 8-layer Principal QA Architect system prompt
    ↓
JSON output (11 coverage sections)
    ↓
Save to PostgreSQL + push to Jira
```

### System Prompt Design

The system prompt encodes a Principal-level QA Architect with:

- 8 mandatory analysis layers (UI/UX, Data/State, Network/Failure, Client vs Server,
  Observability, Accessibility, Deployment Safety, Regression Impact)
- Evidence and assumption control rules (never invent architecture, use real names)
- Domain isolation rules (no cross-contamination between unrelated systems)
- Execution status labels: DESIGNED, READY, PENDING EXECUTION, BLOCKED BY ACCESS,
  REQUIRES DEVOPS, REQUIRES MOCKING, EXECUTED - PASS, EXECUTED - FAIL
- Production incident thinking (stale state, race conditions, modal lifecycle, etc.)

### Jira Ticket Guard

LLM calls are blocked unless the ticket ID matches a real Jira key pattern (`[A-Z]+-\d+`).
No tokens are burned on demo or test runs.

### Token and Cost Tracking

Every report stores:
- `input_tokens` — tokens sent to the model
- `output_tokens` — tokens received
- `cost_usd` — calculated at published Anthropic rates

Anthropic Sonnet 4.6 pricing: $3.00/MTok input · $15.00/MTok output
Groq: $0.00 (free tier)

### Output Structure (11 sections)

| Field | Layer | Description |
|---|---|---|
| `feature_summary` | — | One paragraph feature description |
| `impacted_modules` | — | Real components affected |
| `business_rules` | — | AC-derived rules |
| `functional_coverage` | Core | Happy paths and core flows |
| `ui_coverage` | Layer 1 | UI elements, modals, keyboard, responsive |
| `data_coverage` | Layer 2 | Persistence, cache, concurrency, idempotency |
| `network_coverage` | Layer 3 | HTTP codes, timeouts, race conditions |
| `validation_coverage` | Layer 4 | Malformed payloads, server rejection |
| `api_coverage` | Layer 3 | Endpoint + method + status code tests |
| `observability_coverage` | Layer 5 | Audit logs, analytics, silent failures |
| `accessibility_coverage` | Layer 6 | Screen reader, focus trap, ARIA, keyboard |
| `deployment_coverage` | Layer 7 | Feature flags, rollback, migration safety |
| `risk_areas` | — | HIGH/MEDIUM/LOW risks |
| `missing_validations` | — | Identified gaps |
| `regression_recommendations` | Layer 8 | Modules to regression test |
| `related_documentation` | — | Related tickets and docs |

### Known Limitations

- Single call: all 8 layers compete for the same token budget
- Layer compression on complex tickets: Layers 5–7 get fewer test cases
- No independent review: the model reviews its own output (biases carry forward)
- No iterative refinement: output is final after one pass
- Methodology is embedded in the prompt: updates require redeployment

### Cost Per Ticket

~$0.14 average (Claude Sonnet 4.6, ~12K tokens)
~$0.00 (Groq LLaMA 3.3-70B, free tier)

---

## Phase 2 — Planned: Skill + Groq + Claude Review Architecture

### Decision

Separate methodology from execution from quality assurance:

| Responsibility | Where |
|---|---|
| HOW to do QA (methodology) | OpenClaw Skill (versioned document) |
| EXECUTING the process (generation) | Groq LLaMA 3.3-70B (free) |
| QUALITY ASSURANCE (review + patch) | Claude Sonnet (one focused call) |

### Architecture

```
Jira Ticket
    ↓
RAG Retrieval (5 Qdrant collections)
    ↓
Groq LLaMA 3.3-70B
  + OpenClaw QA Skill (structured 5-step process)
  + RAG context (code + confluence + history)
  → Initial coverage JSON  (fast, free, process-guided)
    ↓
Claude Sonnet (ONE focused review call)
  + Groq's coverage as input
  + FRESH targeted RAG (new queries based on Groq's output — not same chunks)
  + Review instruction: find what code/confluence proves is missing, patch only gaps
  → Final patched coverage + confidence score
    ↓
Push to Jira (only if Claude confidence ≥ threshold)
```

### Why Groq + Skill Produces Good Output

LLaMA 3.3-70B is excellent at following structured explicit processes.
It struggles with open-ended expert judgment.
The skill removes the "figure out how to do QA" burden — Groq only needs to follow steps.

This is the difference between:
- Asking Groq: "be a QA architect and test this feature" (requires strong expert reasoning)
- Asking Groq: "follow Step 1: extract these entities. Step 2: apply these rules. Step 3..." (reliable)

### Why Claude as Reviewer, Not Generator

Reviewing a complete structured document is a fundamentally easier task than generating one.
Claude's error rate as a reviewer is much lower than as a generator.
Claude's superior reasoning is used exactly where it adds most value: catching what Groq missed.
Output tokens from Claude are ~40% of generation tokens — review is cheaper than generation.

### Why Fresh RAG for Claude Is Critical

Claude queries with "what did Groq miss about this component?" rather than the original ticket query.
This is more targeted and evidence-grounded.
Claude sees different chunks than Groq — new queries based on gaps it identifies.

### Cost Per Ticket

| Scenario | Groq | Claude tokens | Claude cost | Total |
|---|---|---|---|---|
| Standard | Free | ~6K (review only) | ~$0.07 | ~$0.07 |
| Complex ticket | Free | ~9K | ~$0.10 | ~$0.10 |

vs Current: ~$0.14 average
Result: ~50% cost reduction with higher quality output.

### Quality Improvement

Three compounding factors:

1. Skill removes methodology burden from LLM — Groq follows explicit rules reliably
2. Claude as reviewer sees a complete structured document — easier to spot gaps
3. Fresh RAG for review — Claude finds evidence for things Groq didn't look for

Expected production-readiness: ~90%+ vs ~70% current

### Risk Mitigation

If the skill is too rigid for unusual tickets, Groq confidence falls below threshold.
Fallback: if Groq confidence < threshold, route directly to full Claude generation (current system).
Track metric: "how much did Claude change vs what Groq produced?" — that's the skill quality score.

---

## Architecture Comparison — All Options

| Dimension | Current | Option A (3-call) | 2-Agent (both Claude) | Phase 2 (Skill+Groq+Claude) |
|---|---|---|---|---|
| Architecture | 1 call, Claude | 3 calls, Claude | 2 agents, Claude | Skill + Groq + Claude patch |
| Methodology location | Inside prompt | Inside prompt | Inside prompts | Skill file (versioned) |
| Who generates | Claude | Claude | Claude | Groq (free) |
| Who reviews | Nobody | Same Claude | Second Claude | Claude (focused reviewer) |
| RAG in review | No | No | Yes | Yes — fresh targeted queries |
| Iteration | None | None | Up to 2 loops | Single pass (skill-guided first pass) |
| Push gate | Automatic | Automatic | Review agent approves | Claude confidence threshold |
| Layer compression | Yes | Reduced | Eliminated | Eliminated (skill enforces minimums) |
| Methodology updates | Redeploy prompt | Redeploy prompts | Redeploy prompts | Update skill file only |
| Cost per ticket | $0.14 | $0.23 | $0.46 avg | $0.07 avg |
| Coverage depth | Good | Better | Best | Best |
| False confidence | High | Medium | Low | Lowest |
| Production-readiness | ~70% | ~80% | ~90% | ~90%+ |

---

## Implementation Order for Phase 2

1. Design and finalize the OpenClaw QA Skill document (see `qa_skill_process.md`)
2. Modify `engine.py` — wire Groq to use the skill
3. Create `review_engine.py` — Claude review call with fresh RAG
4. Add confidence score to push gate logic
5. Add fallback: Groq confidence < threshold → full Claude generation
6. Add metrics: track Groq delta (how much Claude changed) per ticket
