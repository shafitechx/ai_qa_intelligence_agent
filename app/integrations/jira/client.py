"""
Jira integration: retrieves ticket hierarchy and posts QA comments.
Field mappings confirmed against teamtalentnet.atlassian.net workspace.
"""
import asyncio
from functools import partial
import structlog
from atlassian import Jira

from app.config import settings

log = structlog.get_logger()

# Custom field mappings confirmed for this workspace
CF_EPIC_NAME       = "customfield_10003"   # Epic name (string)
CF_EPIC_LINK       = "customfield_10004"   # Epic link object
CF_EPIC_LINK_ALT   = "customfield_10014"   # Next-gen epic link
CF_REQUIREMENTS    = "customfield_10960"   # Requirements / Acceptance Criteria
CF_RISKS           = "customfield_10963"   # Business/technical risks
CF_ABSTRACT        = "customfield_10950"   # Abstract/brief description
CF_MVP             = "customfield_10959"   # MVP definition
CF_CONSIDERATIONS  = "customfield_10962"   # Business/IT considerations


class JiraClient:
    def __init__(self) -> None:
        self._client = Jira(
            url=settings.jira_url,
            username=settings.jira_email,
            password=settings.jira_api_token,
            cloud=True,
        )

    async def get_ticket_with_hierarchy(self, ticket_id: str) -> dict:
        """Retrieve ticket + parent + epic + comments + acceptance criteria."""
        issue = await asyncio.to_thread(
            self._client.issue, ticket_id, expand="renderedFields,names"
        )
        fields = issue.get("fields", {})

        parent   = self._get_parent(fields)
        epic     = await self._get_epic(fields)
        comments = self._get_comments(fields)
        ac       = self._extract_acceptance_criteria(fields)

        return {
            "id": ticket_id,
            "title": fields.get("summary", ""),
            "description": self._clean_text(fields.get("description") or ""),
            "status": fields.get("status", {}).get("name", ""),
            "priority": fields.get("priority", {}).get("name", ""),
            "issue_type": fields.get("issuetype", {}).get("name", ""),
            "labels": fields.get("labels", []),
            "acceptance_criteria": ac,
            "requirements": self._clean_text(fields.get(CF_REQUIREMENTS) or ""),
            "risks": self._clean_text(fields.get(CF_RISKS) or ""),
            "mvp_definition": self._clean_text(fields.get(CF_MVP) or ""),
            "comments": comments,
            "parent": parent,
            "linked_issues": self._linked_issues(fields),
            "children": self._children(fields),
            "epic": epic,
            "retrieval_query": self._build_retrieval_query(fields),
        }

    @staticmethod
    def _linked_issues(fields: dict) -> list[dict]:
        from app.integrations.jira.utils import _parse_issue_links
        return _parse_issue_links(fields)

    @staticmethod
    def _children(fields: dict) -> list[dict]:
        """Direct sub-tasks of this issue (used to surface a ticket's siblings)."""
        out = []
        for s in (fields.get("subtasks") or []):
            sf = s.get("fields", {})
            out.append({
                "id": s.get("key"),
                "title": sf.get("summary", ""),
                "status": sf.get("status", {}).get("name", ""),
            })
        return out

    async def get_projects(self) -> list[dict]:
        projects = await asyncio.to_thread(self._client.projects)
        return [{"key": p["key"], "name": p["name"]} for p in projects]

    # ── Private helpers ──────────────────────────────────────────────

    def _get_parent(self, fields: dict) -> dict | None:
        parent = fields.get("parent")
        if not parent:
            return None
        return {
            "id": parent.get("key"),
            "title": parent.get("fields", {}).get("summary", ""),
            "type": parent.get("fields", {}).get("issuetype", {}).get("name", ""),
            "status": parent.get("fields", {}).get("status", {}).get("name", ""),
        }

    async def _get_epic(self, fields: dict) -> dict | None:
        epic_name = fields.get(CF_EPIC_NAME)
        epic_obj  = fields.get(CF_EPIC_LINK) or fields.get(CF_EPIC_LINK_ALT)

        if epic_name and isinstance(epic_name, str) and not epic_name.startswith("http"):
            return {"title": epic_name}

        if isinstance(epic_obj, str):
            try:
                epic_issue = await asyncio.to_thread(self._client.issue, epic_obj)
                return {
                    "id": epic_obj,
                    "title": epic_issue.get("fields", {}).get("summary", ""),
                }
            except Exception:
                return {"id": epic_obj, "title": ""}

        return None

    def _get_comments(self, fields: dict) -> list[str]:
        comments_data = fields.get("comment", {}).get("comments", [])
        return [
            f"{c.get('author', {}).get('displayName', 'Unknown')}: {self._clean_text(c.get('body', ''))[:300]}"
            for c in comments_data[-10:]
        ]

    def _extract_acceptance_criteria(self, fields: dict) -> str:
        # 1. Dedicated requirements custom field
        req = fields.get(CF_REQUIREMENTS)
        if req and str(req).strip() not in ("", "<Define the high level requirements / conditions that must b"):
            return self._clean_text(str(req))

        # 2. Parse "Acceptance Criteria" section out of description
        desc = fields.get("description") or ""
        desc_str = str(desc)
        lower = desc_str.lower()
        if "acceptance criteria" in lower:
            idx = lower.index("acceptance criteria")
            return self._clean_text(desc_str[idx:idx + 1000])

        # 3. Fall back to full description
        return self._clean_text(desc_str)[:800]

    def _clean_text(self, text: str) -> str:
        """Strip Jira markup noise for cleaner AI context."""
        if not text:
            return ""
        # Remove raw Atlassian Document Format JSON if present
        if text.strip().startswith("{") and "content" in text:
            return "[structured content — see ticket]"
        return text.strip()

    def _build_retrieval_query(self, fields: dict) -> str:
        parts = [
            fields.get("summary", ""),
            self._clean_text(fields.get("description") or "")[:300],
            " ".join(fields.get("labels", [])),
            fields.get("issuetype", {}).get("name", ""),
        ]
        return " ".join(filter(None, parts))[:500]
