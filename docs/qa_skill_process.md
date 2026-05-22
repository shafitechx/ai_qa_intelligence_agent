# OpenClaw QA Skill — Process Design Document

## What This Is

This is the versioned process document for the OpenClaw QA Skill.
It encodes the complete QA methodology as structured, explicit steps.
The skill is injected into Groq LLaMA 3.3-70B at generation time, and
Claude uses it as the review baseline.

Update this document to evolve the QA process — no code redeployment needed.

**Version:** 1.0
**Last updated:** 2026-05-23
**Owner:** QA Intelligence Platform

---

## Design Principle

The skill separates three concerns:

```
METHODOLOGY  →  encoded here (this document, versioned)
EXECUTION    →  Groq LLaMA 3.3-70B (follows the process, free)
REVIEW       →  Claude Sonnet (patches gaps, one focused call)
```

A less capable model following a well-defined process produces better output
than a capable model guessing at process. The skill is the expertise layer.

---

## STEP 1 — TICKET PARSING PROTOCOL

Before writing a single test case, extract and classify the following.
Do not proceed to Step 2 until all entities are identified.

### 1.1 Entity Extraction

Extract every concrete entity mentioned in the ticket, AC, description, and comments:

| Entity Type | Examples | How to Find |
|---|---|---|
| API endpoints | `PATCH /bench/users/{userId}`, `GET /api/v2/jobs` | Look for HTTP methods, URL patterns |
| UI components | `UserStatusConfirmationModal`, `AdminUserChecker` | PascalCase names, "modal", "dialog", "button" |
| Database fields | `isEnabled`, `globalId`, `status` | camelCase fields, DB column names |
| Feature flags | `selfAdminDisableUsers`, `unleash flags` | "flag", "toggle", "feature switch" |
| User roles | `admin`, `tenant admin`, `super admin` | "role", "permission", "access level" |
| HTTP status codes | 200, 400, 401, 403, 404, 422, 500 | Explicit in AC or implied by auth/validation |
| Services | `AuthService`, `UserService`, `bench` | Service names, system boundaries |
| Events | `user.disabled`, `audit.log` | Analytics events, audit entries |

### 1.2 Ticket Classification

Classify the ticket into one primary type. This drives the RAG query strategy in Step 2.

| Type | Signals | Priority Layers |
|---|---|---|
| New feature | "add", "create", "implement", "allow" | UI, Data, API, Deployment |
| Permission change | "role", "access", "permission", "restrict" | API (403), UI visibility, Regression |
| Bug fix | "fix", "broken", "incorrect", "regression" | Network, Validation, Data, Regression |
| Configuration/flag | "flag", "toggle", "enable/disable feature" | Deployment, Data, Regression |
| Integration change | "webhook", "sync", "external API" | Network, Observability, Regression |
| Data migration | "migrate", "backfill", "schema change" | Data, Deployment, Regression |

### 1.3 Risk Scoring

Score the ticket 1–10 before generating. Higher score = more test cases required.

| Factor | Score |
|---|---|
| Touches authentication or permissions | +3 |
| Affects shared component or service | +2 |
| Has external integration (webhook, sync) | +2 |
| Involves database schema change | +2 |
| Has feature flag | +1 |
| Has concurrent user scenario | +1 |
| Affects billing or financial data | +3 |

Score 1–4: standard coverage
Score 5–7: extended coverage (add concurrency, more edge cases)
Score 8–10: maximum coverage (treat as high-risk release)

---

## STEP 2 — RAG QUERY STRATEGY

Run these queries against the Qdrant collections. The query strategy is determined
by the ticket classification from Step 1.

### 2.1 Standard Queries (all ticket types)

```
Query 1: [component names extracted in Step 1]          → github_backend + github_frontend
Query 2: [endpoint paths extracted in Step 1]            → github_backend
Query 3: [business domain keywords from AC title]        → confluence_docs
Query 4: [ticket ID + similar ticket keywords]           → jira_history + qa_docs
```

### 2.2 Classification-Specific Additional Queries

| Ticket Type | Additional Query | Collection |
|---|---|---|
| Permission change | "[role name] permission guard middleware" | github_backend |
| Bug fix | "[component name] error handling" | github_backend + github_frontend |
| Flag/configuration | "[flag name] toggle condition" | github_backend + github_frontend |
| Integration | "[service name] webhook handler" | github_backend |
| Data migration | "[table/model name] schema migration" | github_backend |

### 2.3 Relevance Threshold

Reject RAG chunks with similarity score below 0.72.
If fewer than 3 relevant chunks found: flag as low-context and note in coverage output.
Never invent architecture to fill a low-context gap — mark scenarios as PENDING EXECUTION instead.

---

## STEP 3 — EVIDENCE MAPPING RULES

These are mandatory rules. Every test case must trace back to at least one piece of evidence
(AC point, code chunk, Confluence rule, or historical incident).

### 3.1 Mandatory Test Triggers

If the following is found in ticket or RAG context, the corresponding test cases are REQUIRED:

| Found | Required Test Cases |
|---|---|
| Any API endpoint | 401 (no auth), 403 (wrong role), 404 (not found), 500 (server error) |
| Any feature flag | Flag ON behavior, Flag OFF behavior, mid-session toggle |
| Any DB write operation | Concurrent write from two sessions, rollback on failure |
| Any modal component | Focus trap (Tab key), ESC to close, focus restoration after close |
| Any permission role | Test boundary: role has access, role does NOT have access |
| Any async operation | Loading state, success state, error state, timeout state |
| Any form | Submit with valid data, submit with invalid data, submit while loading (double-click) |
| Any data list/table | Empty state, single item, large dataset (pagination boundary) |
| Any external service call | Service unreachable (500/timeout), partial failure |

### 3.2 Evidence Citation Format

Each generated test case must internally reference its evidence source.
Format: `Verified [X] - DESIGNED  // evidence: [AC-3 / code: UserService.disable() / confluence: User Management SOP]`

The evidence citation is for traceability — it appears in the raw JSON, not in the final output.

### 3.3 Forbidden Patterns

Never write these — they indicate a weak test case:

- "Verified the API works correctly" (no specific scenario)
- "Verified the UI displays properly" (no specific element or state)
- "Verified error handling works" (no specific error path or HTTP code)
- "Verified the feature behaves as expected" (not a test case)
- Any scenario that invents a component, service, or endpoint not found in evidence

---

## STEP 4 — COVERAGE LAYER MINIMUMS

These are floor values per layer. Exceed them when risk score (Step 1.3) is high.

| Layer | Field | Minimum | Risk score 8-10 minimum |
|---|---|---|---|
| Functional | `functional_coverage` | 5 | 8 |
| UI / UX | `ui_coverage` | 3 | 5 |
| Data / State | `data_coverage` | 3 | 5 |
| Network / Failure | `network_coverage` | 4 | 6 |
| Client vs Server | `validation_coverage` | 3 | 5 |
| API | `api_coverage` | 4 | 6 |
| Observability | `observability_coverage` | 2 | 3 |
| Accessibility | `accessibility_coverage` | 2 | 4 |
| Deployment Safety | `deployment_coverage` | 2 | 4 |
| Risk Areas | `risk_areas` | 2 | 4 |
| Missing Validations | `missing_validations` | 2 | 3 |
| Regression | `regression_recommendations` | 2 | 4 |

### Layer Priority When Context Is Limited

If context is low and you must prioritize, cover layers in this order:
1. API coverage (auth boundaries are always testable without deep context)
2. Functional coverage (AC points are explicit)
3. Network/Failure (HTTP status codes are derivable from endpoint existence)
4. Validation coverage (boundary conditions are explicit in AC)
5. UI coverage (requires component knowledge from RAG)
6. Data coverage (requires implementation knowledge)
7. Deployment, Observability, Accessibility (require specific implementation knowledge)

---

## STEP 5 — PRE-OUTPUT VALIDATION CHECKLIST

Before returning JSON output, verify every item in this checklist.
If any check fails, fix the output before returning.

```
□ All layers meet minimum case counts (Step 4)
□ Every test case references a real name from the ticket or RAG (Step 3.3)
□ No two test cases describe the same scenario
□ Every HIGH risk area has at least one corresponding test case in functional or API coverage
□ All mandatory test triggers from Step 3.1 are present (check each trigger found in Step 1)
□ No forbidden patterns from Step 3.3 appear in any test case
□ All test cases use DESIGNED status (not PASS — these are designed, not executed)
□ feature_summary is one paragraph, mentions service/component, and has a business impact statement
□ impacted_modules lists only real names found in evidence, not invented ones
□ business_rules are derived from explicit AC points, not inferred
```

---

## Confidence Score

After completing Step 5, output a confidence score (0.0–1.0) alongside the coverage JSON.

| Score | Meaning |
|---|---|
| 0.9–1.0 | All checks passed, strong RAG context, mandatory triggers covered |
| 0.7–0.89 | Minor gaps (1–2 layers below minimum, low-context note added) |
| 0.5–0.69 | Significant gaps (multiple layers below minimum, low RAG context) |
| < 0.5 | Insufficient context — fallback to full Claude generation recommended |

The confidence score is used by the system to decide whether Claude review is a "patch"
or a full re-generation.

---

## Output Format

```json
{
  "_skill_meta": {
    "skill_version": "1.0",
    "ticket_type": "[classification from Step 1.2]",
    "risk_score": 0,
    "entities_found": [],
    "rag_chunks_used": 0,
    "confidence": 0.0,
    "low_context_layers": [],
    "mandatory_triggers_found": [],
    "mandatory_triggers_covered": []
  },
  "feature_summary": "...",
  "impacted_modules": [],
  "business_rules": [],
  "functional_coverage": [],
  "ui_coverage": [],
  "data_coverage": [],
  "network_coverage": [],
  "validation_coverage": [],
  "api_coverage": [],
  "observability_coverage": [],
  "accessibility_coverage": [],
  "deployment_coverage": [],
  "risk_areas": [],
  "missing_validations": [],
  "regression_recommendations": [],
  "related_documentation": []
}
```

The `_skill_meta` block is used by the Claude review engine to know exactly what
Groq found, what it covered, and where it flagged low confidence.
Claude's review starts from the meta block, not from re-reading the ticket.

---

## Skill Update Log

| Version | Date | Change | Reason |
|---|---|---|---|
| 1.0 | 2026-05-23 | Initial design | Baseline skill for Groq generation |
