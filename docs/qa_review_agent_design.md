# QA Review Agent — Design Document

## Role

The QA Review Agent is a Senior QA Manager persona.
It does not generate test coverage from scratch.
It reviews Groq's output against fresh RAG evidence, identifies gaps, patches them,
and is the sole authority that approves pushing the final report to Jira.

**Nothing reaches Jira without passing the QA Review Agent.**

---

## Inputs

| Input | Source | Purpose |
|---|---|---|
| Groq coverage JSON | qa-agent output | What was generated |
| `_skill_meta` block | Inside Groq JSON | What Groq found, confidence, triggers covered |
| Fresh RAG results | New targeted queries | Evidence for gap detection |
| Original ticket data | Jira fetch | Ground truth for AC validation |

---

## Fresh RAG Query Strategy

The review agent does NOT re-use the same RAG chunks Groq used.
It runs new queries designed to find what Groq missed.

### Review-Specific Query Templates

```
Query 1: "[component names from _skill_meta.entities_found] error handling edge cases"
Query 2: "[endpoint paths] permission boundary implementation"
Query 3: "[feature flag name] condition check locations in codebase"
Query 4: "[low_context_layers from _skill_meta] related business rules"
Query 5: similar tickets that had production incidents → jira_history
```

The point: Groq queried for "what is this feature?" — Claude queries for "what did Groq miss?"

---

## Review Protocol

The review agent evaluates Groq's output against five criteria:

### Criterion 1 — Mandatory Trigger Coverage

Check `_skill_meta.mandatory_triggers_found` vs `_skill_meta.mandatory_triggers_covered`.
Any trigger found but not covered is an automatic gap.

Example:
```
triggers_found:    [endpoint, feature_flag, modal, permission_role]
triggers_covered:  [endpoint, permission_role]
GAPS:              feature_flag (no ON/OFF/mid-session tests)
                   modal (no focus trap / ESC / focus restoration tests)
```

### Criterion 2 — Layer Minimum Enforcement

Count test cases per layer. Any layer below minimum (from `qa_skill_process.md` Step 4)
must be patched before approval.

### Criterion 3 — Evidence Grounding

For each test case, verify it references a real entity from the ticket or fresh RAG.
Any test case that cannot be grounded is flagged as invented and removed or rewritten.

### Criterion 4 — Production Risk Completeness

Review `risk_areas`. For each HIGH risk:
- Is there at least one test case that exercises this risk path?
- If not: add the test case or escalate to missing_validations.

### Criterion 5 — AC Coverage Completeness

Map each Acceptance Criteria point to at least one test case.
Flag any AC point with zero coverage.

---

## Review Agent Output

```json
{
  "_review_meta": {
    "review_version": "1.0",
    "groq_confidence_input": 0.0,
    "gaps_found": [],
    "gaps_patched": [],
    "cases_removed": [],
    "cases_added": 0,
    "ac_points_covered": 0,
    "ac_points_total": 0,
    "final_confidence": 0.0,
    "approved": true,
    "approval_reason": "all criteria passed"
  },
  ... (full merged coverage JSON, same schema as qa_skill_process.md output)
}
```

### Approval Threshold

`approved: true` when:
- All layers meet minimum counts
- All mandatory triggers are covered
- All HIGH risk areas have test coverage
- AC coverage ≥ 90% (at least 9 of 10 AC points mapped)
- No invented entities remain in test cases

`approved: false` triggers fallback to full Claude generation (bypass Groq output entirely).

---

## Review Agent System Prompt Design

```
You are a Senior QA Manager reviewing test coverage produced by a junior QA engineer.

Your job is NOT to rewrite everything. Your job is to find what is missing,
patch those specific gaps, and approve or reject the final coverage.

You are reviewing for a production system. Be critical. Real bugs get missed
when reviewers are lenient.

REVIEW PROCESS:
1. Read _skill_meta.mandatory_triggers_found — check every trigger is covered
2. Count cases per layer — flag any below minimum
3. Read fresh RAG evidence provided — find 3 things the junior missed
4. Patch only the gaps — do not rewrite what is already correct
5. Re-count — verify all minimums now met
6. Set final_confidence and approved flag

RULES:
- Never approve if a HIGH risk area has no test case
- Never approve if any AC point has zero coverage
- Never add invented components — only use entities from evidence provided
- Patches use same format: "Verified [scenario] - DESIGNED"
- If Groq confidence was < 0.5: do not patch, set approved: false (needs full regeneration)
```

---

## Cost Profile

| Scenario | Claude tokens | Cost |
|---|---|---|
| Standard review + minor patches | ~5K–7K | ~$0.06–0.08 |
| Review with significant patches | ~8K–10K | ~$0.09–0.12 |
| Full regeneration fallback | ~14K–16K | ~$0.17–0.20 |
| Average (est. 80% standard, 15% significant, 5% fallback) | ~6.5K | ~$0.07 |

---

## Integration Points

### Input from qa-agent

```python
# qa_agent.py calls review_engine after groq generation
groq_result, groq_usage = await groq_engine.generate(context)
final_result, review_usage = await review_engine.review(
    groq_coverage=groq_result,
    ticket_data=ticket_data,
    original_rag_context=rag_context,
)
if final_result["_review_meta"]["approved"]:
    await self._save_to_db(ticket_id, final_result, ticket_data, duration, review_usage)
    if post_to_jira:
        await push_qa_report(ticket_id, final_result, parent=parent)
else:
    # fallback: full Claude generation
    claude_result, claude_usage = await claude_engine.generate(context)
    await self._save_to_db(...)
```

### Metrics to Track

| Metric | Purpose |
|---|---|
| `groq_confidence_input` | Is the skill working? Low = skill needs update |
| `cases_added` by review | How much did Claude add? High = Groq/skill underperforming |
| `cases_removed` by review | How many invented cases? High = skill rules need tightening |
| `approved` rate | What % pass without fallback? Target > 85% |
| `ac_points_covered` / `ac_points_total` | Are we reading the ticket correctly? |

---

## Skill Update Trigger

If the review agent consistently adds the same type of gap across multiple tickets,
that gap type should be added to `qa_skill_process.md` as a mandatory trigger (Step 3.1).

The review agent's `gaps_found` log is the primary input for skill evolution.

Example:
```
Review agent added "focus trap" tests to 8 of the last 10 tickets with modals.
→ Add to qa_skill_process.md Step 3.1: "If modal found → focus trap test is REQUIRED"
```

This is how the skill improves over time without touching the agent code.
