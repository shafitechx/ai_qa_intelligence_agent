"""
Formats QA results for two targets:
  format_qa_adf()      — Jira ADF (API v3) — posted as ticket comment
  format_qa_markdown() — GitHub-flavoured Markdown — saved to docs/qa_reports/
"""
import datetime


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fa(result: dict) -> dict:
    """Return feature_analysis sub-dict safely."""
    return result.get("feature_analysis") or {}


def _td(result: dict) -> dict:
    """Return test_distribution sub-dict safely."""
    return _fa(result).get("test_distribution") or {}


def _dr(result: dict) -> dict:
    """Return deployment_readiness sub-dict safely."""
    return result.get("deployment_readiness") or {}


def _sr(result: dict) -> dict:
    """Return self_review sub-dict safely."""
    return result.get("self_review") or {}


# ── Jira ADF (Atlassian Document Format) ─────────────────────────────────────

def format_qa_adf(
    result: dict,
    child_ticket_id: str | None = None,
    child_ticket_url: str | None = None,
) -> dict:
    """Build an ADF document for posting via Jira REST API v3."""

    def _text(content: str, bold: bool = False, italic: bool = False, url: str | None = None) -> dict:
        node: dict = {"type": "text", "text": content}
        marks = []
        if bold:   marks.append({"type": "strong"})
        if italic: marks.append({"type": "em"})
        if url:    marks.append({"type": "link", "attrs": {"href": url}})
        if marks:  node["marks"] = marks
        return node

    def _para(*inline) -> dict:
        return {"type": "paragraph", "content": list(inline)}

    def _heading(level: int, label: str) -> dict:
        return {"type": "heading", "attrs": {"level": level}, "content": [_text(label)]}

    def _bullet_list(items: list) -> dict:
        return {
            "type": "bulletList",
            "content": [
                {"type": "listItem", "content": [_para(_text(str(i)))]}
                for i in items if i
            ],
        }

    doc_content: list[dict] = []

    if child_ticket_id and child_ticket_url:
        doc_content.append(_para(
            _text("Child ticket reference: "),
            _text(child_ticket_id, bold=True, url=child_ticket_url),
        ))

    doc_content.append(_heading(2, "AI QA Intelligence Report"))

    fa = _fa(result)
    if fa.get("feature_type"):
        td = _td(result)
        doc_content.append(_para(
            _text(f"Type: {fa['feature_type']}  |  Budget: {fa.get('test_budget','')} tests  |  "
                  f"Risk: {fa.get('risk_score','')}  |  "
                  f"Total: {td.get('total',0)} tests", bold=True),
        ))
        if fa.get("justification"):
            doc_content.append(_para(_text(fa["justification"])))

    fe = result.get("frontend") or {}
    be = result.get("backend") or {}

    for layer_title, layer in [("Frontend Tests", fe), ("Backend Tests", be)]:
        positive   = layer.get("positive", [])
        negative   = layer.get("negative", [])
        edge_cases = layer.get("edge_cases", [])
        if positive or negative or edge_cases:
            doc_content.append(_heading(2, layer_title))
            if positive:
                doc_content.append(_heading(3, "Positive Cases"))
                doc_content.append(_bullet_list(positive))
            if negative:
                doc_content.append(_heading(3, "Negative Cases"))
                doc_content.append(_bullet_list(negative))
            if edge_cases:
                doc_content.append(_heading(3, "Edge Cases"))
                doc_content.append(_bullet_list(edge_cases))

    for title, key in [
        ("Regression Impact",       "regression_impact"),
        ("Risk Areas",              "risk_areas"),
        ("Coverage Gaps",           "coverage_gaps"),
        ("Assumptions",             "assumptions"),
    ]:
        items = result.get(key, [])
        if items:
            doc_content.append(_heading(3, title))
            doc_content.append(_bullet_list(items))

    dr = _dr(result)
    if dr.get("deployment_risk") or dr.get("feature_flag"):
        doc_content.append(_heading(3, "Deployment Readiness"))
        info = []
        if dr.get("feature_flag"):       info.append(f"Feature flag: {dr['feature_flag']}")
        if dr.get("rollback_mechanism"): info.append(f"Rollback: {dr['rollback_mechanism']}")
        if dr.get("deployment_risk"):    info.append(f"Risk: {dr['deployment_risk']}")
        doc_content.append(_bullet_list(info + (dr.get("pre_deployment_checklist") or [])))

    sr = _sr(result)
    if sr.get("final_assessment"):
        doc_content.append(_heading(3, "Self-Review"))
        doc_content.append(_para(_text(sr["final_assessment"])))
        stats = []
        if sr.get("budget_status"):    stats.append(f"Budget: {sr['budget_status']}")
        if sr.get("frontend_count"):   stats.append(f"Frontend: {sr['frontend_count']} tests")
        if sr.get("backend_count"):    stats.append(f"Backend: {sr['backend_count']} tests")
        if stats:
            doc_content.append(_para(_text(" · ".join(stats), italic=True)))

    doc_content.append(_para(_text("Generated by AI QA Intelligence Agent", italic=True)))
    return {"version": 1, "type": "doc", "content": doc_content}


# ── Markdown (docs/qa_reports/) ───────────────────────────────────────────────

def format_qa_markdown(ticket_id: str, ticket: dict, result: dict) -> str:
    today = datetime.date.today().isoformat()
    parent = ticket.get("parent")
    fa = _fa(result)
    td = _td(result)
    dr = _dr(result)
    sr = _sr(result)

    header = [
        f"# QA Intelligence Report — {ticket_id}",
        "",
        f"**Ticket:** {ticket_id} — {ticket.get('title', '')}",
        f"**Type:** {ticket.get('issue_type', '')} | **Status:** {ticket.get('status', '')}",
        f"**Priority:** {ticket.get('priority', '')} | **Labels:** {', '.join(ticket.get('labels', [])) or 'None'}",
    ]
    if parent:
        header.append(
            f"**Parent:** {parent['id']} — {parent.get('summary', '')} ({parent.get('status', '')})"
        )
    header += [f"**Generated:** {today} | **Source:** AI QA Intelligence Agent", "", "---", ""]

    body: list[str] = []

    # ── Feature Analysis ──────────────────────────────────────────────────────
    if fa.get("feature_type"):
        rb = fa.get("risk_breakdown") or {}
        br = fa.get("blast_radius") or {}
        body += [
            "## Feature Analysis",
            "",
            f"| Field | Value |",
            f"|---|---|",
            f"| **Feature Type** | {fa.get('feature_type', '')} |",
            f"| **Test Budget** | {fa.get('test_budget', '')} tests |",
            f"| **Risk Score** | {fa.get('risk_score', '')} |",
            f"| **Total Tests** | {td.get('total', 0)} |",
            "",
        ]
        if any(rb.values()):
            body += [
                "**Risk Breakdown:**",
                "",
                f"| Factor | Score |",
                f"|---|---|",
                f"| Data loss potential | {rb.get('data_loss_potential', 0)}/10 |",
                f"| Security impact | {rb.get('security_impact', 0)}/10 |",
                f"| User impact | {rb.get('user_impact_pct', 0)}/10 |",
                f"| Rollback complexity | {rb.get('rollback_complexity', 0)}/10 |",
                f"| Integration complexity | {rb.get('integration_complexity', 0)}/10 |",
                f"| **Total** | **{rb.get('total', '0/50')}** |",
                "",
            ]
        if br.get("services") or br.get("regressions"):
            body += ["**Blast Radius:**", ""]
            if br.get("services"):    body.append(f"- Services: {', '.join(br['services'])}")
            if br.get("regressions"): body.append(f"- Regressions: {', '.join(br['regressions'])}")
            if br.get("users"):       body.append(f"- Users: {br['users']}")
            if br.get("rollback"):    body.append(f"- Rollback: {br['rollback']}")
            body.append("")
        if td.get("total"):
            body += [
                "**Test Distribution:**",
                "",
                f"| Layer | Positive | Negative | Edge Cases | Total |",
                f"|---|---|---|---|---|",
                f"| Frontend | {td.get('frontend_positive',0)} | {td.get('frontend_negative',0)} | {td.get('frontend_edge',0)} | {(td.get('frontend_positive',0)+td.get('frontend_negative',0)+td.get('frontend_edge',0))} |",
                f"| Backend  | {td.get('backend_positive',0)}  | {td.get('backend_negative',0)}  | {td.get('backend_edge',0)}  | {(td.get('backend_positive',0)+td.get('backend_negative',0)+td.get('backend_edge',0))} |",
                f"| **Total** | | | | **{td.get('total',0)}** |",
                "",
            ]
        if fa.get("justification"):
            body += [f"> {fa['justification']}", ""]
        body += ["---", ""]

    # ── Frontend Tests ────────────────────────────────────────────────────────
    fe = result.get("frontend") or {}
    fe_positive   = fe.get("positive", [])
    fe_negative   = fe.get("negative", [])
    fe_edge_cases = fe.get("edge_cases", [])

    if fe_positive or fe_negative or fe_edge_cases:
        body += ["## Frontend Tests", ""]
        if fe_positive:
            body += ["### Positive Cases", ""]
            body += [f"- {i}" for i in fe_positive]
            body.append("")
        if fe_negative:
            body += ["### Negative Cases", ""]
            body += [f"- {i}" for i in fe_negative]
            body.append("")
        if fe_edge_cases:
            body += ["### Edge Cases", ""]
            body += [f"- {i}" for i in fe_edge_cases]
            body.append("")
        body += ["---", ""]

    # ── Backend Tests ─────────────────────────────────────────────────────────
    be = result.get("backend") or {}
    be_positive   = be.get("positive", [])
    be_negative   = be.get("negative", [])
    be_edge_cases = be.get("edge_cases", [])

    if be_positive or be_negative or be_edge_cases:
        body += ["## Backend Tests", ""]
        if be_positive:
            body += ["### Positive Cases", ""]
            body += [f"- {i}" for i in be_positive]
            body.append("")
        if be_negative:
            body += ["### Negative Cases", ""]
            body += [f"- {i}" for i in be_negative]
            body.append("")
        if be_edge_cases:
            body += ["### Edge Cases", ""]
            body += [f"- {i}" for i in be_edge_cases]
            body.append("")
        body += ["---", ""]

    # ── Supporting sections ───────────────────────────────────────────────────
    def plain_section(title: str, items: list) -> list:
        if not items:
            return []
        out = [f"## {title}", ""]
        out += [f"- {i}" for i in items]
        out += ["", "---", ""]
        return out

    body += plain_section("Regression Impact",            result.get("regression_impact", []))
    body += plain_section("Risk Areas",                   result.get("risk_areas", []))
    body += plain_section("Coverage Gaps (Intentional)",  result.get("coverage_gaps", []))
    body += plain_section("Assumptions",                  result.get("assumptions", []))

    # ── Deployment Readiness ──────────────────────────────────────────────────
    if dr.get("deployment_risk") or dr.get("feature_flag"):
        body += ["## Deployment Readiness", ""]
        if dr.get("feature_flag"):       body.append(f"- **Feature flag:** {dr['feature_flag']}")
        if dr.get("rollback_mechanism"): body.append(f"- **Rollback:** {dr['rollback_mechanism']}")
        if dr.get("deployment_risk"):    body.append(f"- **Risk:** {dr['deployment_risk']}")
        checklist = dr.get("pre_deployment_checklist") or []
        if checklist:
            body += ["", "**Pre-Deployment Checklist:**", ""]
            body += [f"- [ ] {c}" for c in checklist]
        body += ["", "---", ""]

    # ── Self-Review ───────────────────────────────────────────────────────────
    if sr.get("final_assessment"):
        body += [
            "## Self-Review",
            "",
            f"**Total:** {sr.get('total_tests', 0)} tests | "
            f"**Frontend:** {sr.get('frontend_count', 0)} | "
            f"**Backend:** {sr.get('backend_count', 0)} | "
            f"**Budget:** {sr.get('budget_status', '')}",
            "",
            f"> {sr['final_assessment']}",
            "", "---", "",
        ]

    footer_parts = [f"Ticket: {ticket_id}"]
    if parent:
        footer_parts.append(f"Parent: {parent['id']}")
    footer = [f"*AI QA Intelligence Agent — {today} — {' | '.join(footer_parts)}*"]

    return "\n".join(header + body + footer)


# ── Legacy Jira wiki markup (kept for CLI fallback) ───────────────────────────

def format_qa_comment(result: dict) -> str:
    fa = _fa(result)
    td = _td(result)
    lines = ["h2. AI QA Intelligence Report", ""]
    if fa.get("feature_type"):
        lines += [
            f"*Type:* {fa.get('feature_type')}  |  "
            f"*Risk:* {fa.get('risk_score')}  |  "
            f"*Tests:* {td.get('total', 0)}",
            "",
        ]

    def section(title: str, items: list) -> list:
        if not items:
            return []
        out = [f"h3. {title}", ""]
        out += [f"* {i}" for i in items]
        out.append("")
        return out

    fe = result.get("frontend") or {}
    be = result.get("backend") or {}

    lines += section("Frontend — Positive Cases", fe.get("positive", []))
    lines += section("Frontend — Negative Cases", fe.get("negative", []))
    lines += section("Frontend — Edge Cases",     fe.get("edge_cases", []))
    lines += section("Backend — Positive Cases",  be.get("positive", []))
    lines += section("Backend — Negative Cases",  be.get("negative", []))
    lines += section("Backend — Edge Cases",      be.get("edge_cases", []))
    lines += section("Regression Impact",         result.get("regression_impact", []))
    lines += section("Risk Areas",                result.get("risk_areas", []))
    lines += section("Coverage Gaps",             result.get("coverage_gaps", []))
    lines.append("_Generated by AI QA Intelligence Agent_")
    return "\n".join(lines)
