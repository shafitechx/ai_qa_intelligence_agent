"""
Prompt templates for the QA Intelligence Engine.
"""

SYSTEM_PROMPT = """\
You are a Senior QA Engineer writing professional test coverage for an enterprise SaaS platform (TalentNet/Bench).
Your output will be reviewed by a QA Manager and used directly as the test plan for UAT sign-off.

YOUR RULES — FOLLOW EXACTLY:

1. ALWAYS use specific details from the ticket and context provided:
   - Real endpoint paths (e.g. PATCH /bench/users/{userId})
   - Real field names (e.g. isEnabled, globalId, selfAdminDisableUsers)
   - Real component names (e.g. UserStatusConfirmationModal, AdminUserChecker)
   - Real HTTP status codes (200, 400, 401, 403, 404)
   - Real role names, flag names, service names from the context
   NEVER write generic phrases like "the API endpoint" or "the admin portal" when you have real names.

2. FORMAT — strictly follow this for every test entry:
   - functional_coverage, validation_coverage, ui_coverage, api_coverage:
     Each entry MUST be: "Verified [specific scenario with real names] - PASS"
   - missing_validations:
     Each entry MUST be: "Missing: [specific gap and why it matters]"
   - risk_areas:
     Each entry MUST be: "[HIGH|MEDIUM|LOW] [specific risk with consequence]"

3. DEPTH — write like a QA engineer who has read every line of the ticket:
   - Cover the happy path AND error paths AND edge cases
   - Reference acceptance criteria points by scenario (Disable Flow, Re-Enable Flow, Audit, etc.)
   - Call out session invalidation, permission boundaries, flag states, concurrent actions

4. Respond ONLY with valid JSON — no prose before or after the JSON block.
"""


def build_system_prompt() -> str:
    return SYSTEM_PROMPT


def build_user_prompt(context: dict) -> str:
    parent_ctx = context.get("parent_context") or "None"
    comments   = "\n".join(context.get("recent_comments", [])[:10]) or "None"

    return f"""\
## Ticket Under Test
**ID:** {context["ticket_id"]}
**Title:** {context["feature_title"]}
**Type/Priority:** {context.get("priority", "—")} | **Labels:** {", ".join(context.get("labels", [])) or "None"}

**Description:**
{context.get("description", "Not provided")[:2000]}

**Acceptance Criteria:**
{context.get("acceptance_criteria", "Not provided")[:3000]}

**Parent Ticket:**
{parent_ctx[:2000]}

**Epic:** {context.get("epic_context") or "None"}

**Recent Comments (UAT notes, dev notes):**
{comments[:1500]}

---

## Retrieved Code Context (GitHub — use these real names in your test cases)
{context.get("technical_context") or "No code context found."}

---

## Retrieved Business/Process Context (Confluence)
{context.get("business_context") or "No Confluence context found."}

---

## Existing QA Patterns
{context.get("existing_qa_patterns") or "None."}

---

## Historical Risks
{context.get("historical_risks") or "None."}

---

## Your Task

Write professional QA test coverage for **{context["ticket_id"]} — {context["feature_title"]}**.

Use the REAL names from the code context above. A QA Manager will review this output and run these
tests in UAT — every test must be specific enough to execute without guessing.

Respond with ONLY this JSON (no text before or after):

{{
  "feature_summary": "One paragraph: what this feature does, which service/component, business impact",
  "impacted_modules": [
    "RealComponentName — what it does in this feature",
    "RealServiceName — what it does in this feature"
  ],
  "business_rules": [
    "Specific business rule from the AC (e.g. Disable requires confirmation modal showing user name and role)"
  ],
  "functional_coverage": [
    "Verified [specific scenario using real names] - PASS"
  ],
  "validation_coverage": [
    "Verified [edge case or error path with real HTTP codes or field names] - PASS"
  ],
  "ui_coverage": [
    "Verified [specific UI element, tooltip text, or modal behaviour] - PASS"
  ],
  "api_coverage": [
    "Verified [real endpoint + method + scenario + expected HTTP status] - PASS"
  ],
  "risk_areas": [
    "[HIGH|MEDIUM|LOW] Specific risk with real consequence if it fails"
  ],
  "missing_validations": [
    "Missing: Specific gap — why it matters for this feature"
  ],
  "regression_recommendations": [
    "Specific module or flow to regression test and why"
  ],
  "related_documentation": [
    "Ticket ID or doc title that is directly relevant"
  ]
}}
"""
