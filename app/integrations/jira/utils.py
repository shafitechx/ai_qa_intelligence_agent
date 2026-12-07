"""
Jira utility functions — pure REST, no Claude tokens consumed.

Use these for all Jira read/write operations that do not need AI reasoning:
  fetch_ticket(ticket_id)          -> raw ticket dict
  push_comment(ticket_id, body)    -> posted comment id
"""
import os
import httpx
from functools import lru_cache

from app.config import settings


def _headers() -> dict:
    import base64
    token = base64.b64encode(
        f"{settings.jira_email}:{settings.jira_api_token}".encode()
    ).decode()
    return {
        "Authorization": f"Basic {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _base() -> str:
    return f"{settings.jira_url}/rest/api/3"


# ── Fetch ─────────────────────────────────────────────────────────────────────

async def fetch_ticket(ticket_id: str) -> dict:
    """
    Fetch a Jira ticket and return a clean, flat dict.
    No Claude token consumed.
    """
    url = f"{_base()}/issue/{ticket_id}"
    params = {"expand": "renderedFields,names,comment"}

    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(url, headers=_headers(), params=params)
        resp.raise_for_status()

    data = resp.json()
    fields = data.get("fields", {})

    epic = await _fetch_epic(fields)
    # Sibling stories under the same epic (when the epic has no subtasks field).
    sibling_issues = await _fetch_epic_children(epic["id"], ticket_id) if (epic and epic.get("id")) else []

    summary = fields.get("summary", "")
    requirements = _adf_to_text(fields.get("customfield_10960"))
    description  = _adf_to_text(fields.get("description"))
    labels       = fields.get("labels", [])
    issue_type   = fields.get("issuetype", {}).get("name", "")

    # Acceptance criteria: prefer requirements field if it has real content
    _placeholder = "<Define the high level requirements"
    acceptance_criteria = (
        requirements if requirements and not requirements.startswith(_placeholder)
        else description[:800]
    )

    return {
        "id": ticket_id,
        "summary": summary,
        "title": summary,                          # alias — context builder expects "title"
        "description": description,
        "acceptance_criteria": acceptance_criteria,
        "status": fields.get("status", {}).get("name", ""),
        "priority": fields.get("priority", {}).get("name", ""),
        "issue_type": issue_type,
        "assignee": (fields.get("assignee") or {}).get("displayName", ""),
        "reporter": (fields.get("reporter") or {}).get("displayName", ""),
        "labels": labels,
        "created": fields.get("created", ""),
        "updated": fields.get("updated", ""),
        "resolution": (fields.get("resolution") or {}).get("name", ""),
        "pr_status": _extract_pr_status(fields),
        "comments": _extract_comments(fields),
        "parent": _extract_parent(fields),
        "linked_issues": _parse_issue_links(fields),   # regression-risk signal (Phase 2)
        "sibling_issues": sibling_issues,               # sibling stories under the same epic
        "epic": epic,
        "retrieval_query": build_retrieval_query(summary, description, labels, issue_type),
        "risks": _adf_to_text(fields.get("customfield_10963")),
        "mvp_definition": _adf_to_text(fields.get("customfield_10959")),
    }


async def fetch_comments(ticket_id: str) -> list[dict]:
    """Fetch all comments on a ticket. No Claude token consumed."""
    url = f"{_base()}/issue/{ticket_id}/comment"
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(url, headers=_headers())
        resp.raise_for_status()

    return [
        {
            "id": c["id"],
            "author": c.get("author", {}).get("displayName", ""),
            "body": _adf_to_text(c.get("body")),
            "created": c.get("created", ""),
        }
        for c in resp.json().get("comments", [])
    ]


async def _fetch_epic(fields: dict) -> dict | None:
    """Resolve the epic for a ticket from the workspace's epic custom fields.

    customfield_10003 = epic name (string), 10014/10004 = epic link (key). If only a
    key is present, fetch its summary. Best-effort — returns None on any failure.
    """
    name = fields.get("customfield_10003")
    if isinstance(name, str) and name and not name.startswith("http"):
        return {"title": name}
    key = fields.get("customfield_10014") or fields.get("customfield_10004")
    if isinstance(key, str) and key:
        try:
            data = await _raw_issue(key)
            return {"id": key, "title": data.get("fields", {}).get("summary", "")}
        except Exception:
            return {"id": key, "title": ""}
    return None


async def _jql_search(jql: str) -> list[dict]:
    """Run a JQL search, trying the new (/search/jql) then legacy (/search) endpoint.
    Raises if neither endpoint is usable; returns the issues list otherwise."""
    params = {"jql": jql, "fields": "summary,status,issuetype", "maxResults": 20}
    last_exc: Exception | None = None
    for path in ("/search/jql", "/search"):
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get(f"{_base()}{path}", headers=_headers(), params=params)
                resp.raise_for_status()
            return resp.json().get("issues", [])
        except Exception as exc:
            last_exc = exc
            continue
    raise last_exc or RuntimeError("jira search unavailable")


async def _fetch_epic_children(epic_key: str, exclude_id: str) -> list[dict]:
    """Sibling stories under the same epic, via JQL. Tries the classic 'Epic Link'
    field then the next-gen 'parent' field. Best-effort — returns [] on any failure."""
    for clause in (f'"Epic Link" = {epic_key}', f"parent = {epic_key}"):
        jql = f'{clause} AND key != {exclude_id} ORDER BY created ASC'
        try:
            issues = await _jql_search(jql)
        except Exception:
            continue
        if issues:
            return [
                {
                    "key": i["key"],
                    "summary": i.get("fields", {}).get("summary", ""),
                    "status": i.get("fields", {}).get("status", {}).get("name", ""),
                    "type": i.get("fields", {}).get("issuetype", {}).get("name", ""),
                }
                for i in issues
            ]
    return []


def _parse_issue_links(fields: dict) -> list[dict]:
    """Parse the `issuelinks` field into a flat list. Shared by fetch_ticket and
    fetch_issue_links so both fetch paths surface the same regression-risk signal."""
    result = []
    for link in fields.get("issuelinks", []):
        linked = link.get("inwardIssue") or link.get("outwardIssue")
        if linked:
            result.append({
                "key": linked["key"],
                "summary": linked.get("fields", {}).get("summary", ""),
                "status": linked.get("fields", {}).get("status", {}).get("name", ""),
                "type": link.get("type", {}).get("name", ""),
                "direction": "inward" if "inwardIssue" in link else "outward",
            })
    return result


async def fetch_issue_links(ticket_id: str) -> list[dict]:
    """Fetch linked issues (parent, blocks, approvals). No Claude token consumed."""
    data = await _raw_issue(ticket_id)
    return _parse_issue_links(data.get("fields", {}))


# ── Push ──────────────────────────────────────────────────────────────────────

async def push_comment(ticket_id: str, body: str) -> str:
    """
    Post a plain-text comment to a Jira ticket via API v3 ADF.
    Wraps the text in a minimal ADF paragraph so Jira renders it safely.
    No Claude token consumed. Returns the new comment ID.
    """
    adf = {
        "version": 1,
        "type": "doc",
        "content": [{"type": "paragraph", "content": [{"type": "text", "text": body}]}],
    }
    return await _post_adf_comment(ticket_id, adf)


async def push_qa_report(
    ticket_id: str,
    report: "str | dict",
    target_id: "str | None" = None,
) -> str:
    """
    Post a QA Intelligence Report as a Jira comment using ADF (API v3).
    ADF is Jira Cloud's native format — never breaks Checklist or other plugins.
    No Claude token consumed. Returns the new comment ID.

    target_id: the resolved User Story ticket to post to. If None or same as
    ticket_id, posts to ticket_id itself with no child-ticket reference header.
    """
    from app.qa_engine.formatter import format_qa_adf

    actual_target = target_id if target_id else ticket_id
    is_child      = actual_target != ticket_id

    child_ticket_id  = ticket_id if is_child else None
    child_ticket_url = f"{settings.jira_url}/browse/{ticket_id}" if is_child else None

    if isinstance(report, dict):
        adf = format_qa_adf(report, child_ticket_id=child_ticket_id, child_ticket_url=child_ticket_url)
    else:
        # Plain string fallback — wrap in ADF paragraphs split by newline
        paragraphs: list[dict] = []
        if child_ticket_id and child_ticket_url:
            paragraphs.append({
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": "Child ticket reference: "},
                    {"type": "text", "text": child_ticket_id,
                     "marks": [{"type": "strong"}, {"type": "link", "attrs": {"href": child_ticket_url}}]},
                ],
            })
        for line in report.splitlines():
            stripped = line.strip()
            if stripped:
                paragraphs.append({
                    "type": "paragraph",
                    "content": [{"type": "text", "text": stripped}],
                })
        adf = {"version": 1, "type": "doc", "content": paragraphs}

    return await _post_adf_comment(actual_target, adf)


async def _post_adf_comment(ticket_id: str, adf_body: dict) -> str:
    """POST a structured ADF body to Jira REST API v3. Returns comment ID."""
    url = f"{settings.jira_url}/rest/api/3/issue/{ticket_id}/comment"
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(
            url,
            headers=_headers(),
            json={"body": adf_body},
        )
        resp.raise_for_status()
    return resp.json().get("id", "")


def build_retrieval_query(
    summary: str,
    description: str = "",
    labels: list[str] | None = None,
    issue_type: str = "",
) -> str:
    """Build a focused RAG search query from ticket fields. No Claude token consumed."""
    parts = [summary, (description or "")[:300], " ".join(labels or []), issue_type]
    return " ".join(filter(None, parts))[:500]


# ── Status / Transition ───────────────────────────────────────────────────────

async def fetch_transitions(ticket_id: str) -> list[dict]:
    """Fetch available workflow transitions for a ticket. No Claude token consumed."""
    url = f"{_base()}/issue/{ticket_id}/transitions"
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(url, headers=_headers())
        resp.raise_for_status()
    return [
        {"id": t["id"], "name": t["to"]["name"]}
        for t in resp.json().get("transitions", [])
    ]


async def transition_ticket(ticket_id: str, transition_name: str) -> bool:
    """
    Move a ticket to a new status by transition name.
    No Claude token consumed. Returns True on success.
    """
    transitions = await fetch_transitions(ticket_id)
    match = next((t for t in transitions if t["name"].lower() == transition_name.lower()), None)
    if not match:
        raise ValueError(f"Transition '{transition_name}' not found. Available: {[t['name'] for t in transitions]}")

    url = f"{_base()}/issue/{ticket_id}/transitions"
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(url, headers=_headers(), json={"transition": {"id": match["id"]}})
        resp.raise_for_status()
    return True


# ── JQL Search ────────────────────────────────────────────────────────────────

async def search_tickets(jql: str, max_results: int = 50) -> list[dict]:
    """
    Run a JQL search and return a list of ticket summaries.
    No Claude token consumed.

    Example:
        search_tickets('project = BLT AND status = "Ready For QA"')
    """
    url = f"{_base()}/search"
    payload = {
        "jql": jql,
        "maxResults": max_results,
        "fields": ["summary", "status", "priority", "assignee", "labels", "issuetype"],
    }
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(url, headers=_headers(), json=payload)
        resp.raise_for_status()

    return [
        {
            "id": issue["key"],
            "summary": issue["fields"].get("summary", ""),
            "status": issue["fields"].get("status", {}).get("name", ""),
            "priority": issue["fields"].get("priority", {}).get("name", ""),
            "assignee": (issue["fields"].get("assignee") or {}).get("displayName", ""),
            "labels": issue["fields"].get("labels", []),
            "type": issue["fields"].get("issuetype", {}).get("name", ""),
        }
        for issue in resp.json().get("issues", [])
    ]


# ── Private helpers ───────────────────────────────────────────────────────────

async def _raw_issue(ticket_id: str) -> dict:
    url = f"{_base()}/issue/{ticket_id}"
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(url, headers=_headers())
        resp.raise_for_status()
    return resp.json()


def _adf_to_text(node) -> str:
    """Recursively extract plain text from Atlassian Document Format (ADF) JSON."""
    if not node:
        return ""
    if isinstance(node, str):
        return node.strip()
    if isinstance(node, dict):
        if node.get("type") == "text":
            return node.get("text", "")
        parts = [_adf_to_text(child) for child in node.get("content", [])]
        return " ".join(p for p in parts if p).strip()
    if isinstance(node, list):
        return " ".join(_adf_to_text(item) for item in node).strip()
    return ""


def _extract_comments(fields: dict) -> list[dict]:
    comments = fields.get("comment", {}).get("comments", [])
    return [
        {
            "author": c.get("author", {}).get("displayName", ""),
            "body": _adf_to_text(c.get("body")),
            "created": c.get("created", ""),
        }
        for c in comments
    ]


def _extract_parent(fields: dict) -> dict | None:
    parent = fields.get("parent")
    if not parent:
        return None
    return {
        "id": parent.get("key"),
        "summary": parent.get("fields", {}).get("summary", ""),
        "type": parent.get("fields", {}).get("issuetype", {}).get("name", ""),
        "status": parent.get("fields", {}).get("status", {}).get("name", ""),
    }


def _extract_pr_status(fields: dict) -> str:
    raw = fields.get("customfield_10000", "")
    if "MERGED" in raw:
        return "MERGED"
    if "OPEN" in raw:
        return "OPEN"
    if "DECLINED" in raw:
        return "DECLINED"
    return ""
