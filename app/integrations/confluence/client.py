"""
Confluence integration: fetches pages from key spaces, extracts clean text.
"""
import asyncio
import re
import structlog
from atlassian import Confluence

from app.config import settings

log = structlog.get_logger()

# Global spaces most relevant for QA intelligence
QA_RELEVANT_SPACES = [
    {"key": "ARCH", "name": "Architecture",              "priority": 1},
    {"key": "DT",   "name": "Development Team",          "priority": 1},
    {"key": "devops","name": "DevOps",                   "priority": 2},
    {"key": "DEP",  "name": "Deployments",               "priority": 2},
    {"key": "AD",   "name": "Agile Delivery",            "priority": 3},
    {"key": "CB",   "name": "Code Brigade",              "priority": 3},
]


class ConfluenceClient:
    def __init__(self) -> None:
        self._client = Confluence(
            url=settings.jira_url,
            username=settings.jira_email,
            password=settings.effective_confluence_token,
            cloud=True,
        )

    async def get_all_pages(self, space_key: str, max_pages: int = 200) -> list[dict]:
        """Fetch all pages from a space with body content."""
        pages: list[dict] = []
        start = 0
        limit = 25

        while len(pages) < max_pages:
            batch = await asyncio.to_thread(
                self._client.get_all_pages_from_space,
                space_key,
                start=start,
                limit=limit,
                expand="body.storage,version,ancestors",
            )
            if not batch:
                break

            for page in batch:
                body_html = (
                    page.get("body", {})
                    .get("storage", {})
                    .get("value", "")
                )
                clean = self._extract_text(body_html)
                if len(clean.strip()) < 50:  # skip near-empty pages
                    continue

                ancestors = page.get("ancestors", [])
                parent_title = ancestors[-1].get("title", "") if ancestors else ""

                pages.append({
                    "id":           page.get("id", ""),
                    "title":        page.get("title", ""),
                    "space_key":    space_key,
                    "body":         clean,
                    "parent_title": parent_title,
                    "url":          f"{settings.jira_url}/wiki/spaces/{space_key}/pages/{page.get('id','')}",
                })

            if len(batch) < limit:
                break
            start += limit

        log.info("confluence.fetched", space=space_key, pages=len(pages))
        return pages

    async def get_page_by_id(self, page_id: str) -> dict | None:
        """Fetch a single page by ID."""
        try:
            page = await asyncio.to_thread(
                self._client.get_page_by_id,
                page_id,
                expand="body.storage",
            )
            body_html = page.get("body", {}).get("storage", {}).get("value", "")
            return {
                "id":    page.get("id", ""),
                "title": page.get("title", ""),
                "body":  self._extract_text(body_html),
                "url":   f"{settings.jira_url}/wiki/pages/{page_id}",
            }
        except Exception as exc:
            log.warning("confluence.page_fetch_failed", id=page_id, error=str(exc))
            return None

    def _extract_text(self, html: str) -> str:
        """Strip Atlassian storage XML/HTML to clean plain text."""
        if not html:
            return ""

        # Remove Confluence macros entirely
        text = re.sub(r"<ac:structured-macro[^>]*>.*?</ac:structured-macro>",
                      "", html, flags=re.DOTALL)

        # Remove CDATA sections
        text = re.sub(r"<!\[CDATA\[.*?\]\]>", "", text, flags=re.DOTALL)

        # Preserve heading text with a newline marker
        text = re.sub(r"<h[1-6][^>]*>(.*?)</h[1-6]>",
                      r"\n## \1\n", text, flags=re.DOTALL | re.IGNORECASE)

        # Preserve list items
        text = re.sub(r"<li[^>]*>(.*?)</li>",
                      r"\n- \1", text, flags=re.DOTALL | re.IGNORECASE)

        # Preserve table cells as text
        text = re.sub(r"<t[dh][^>]*>(.*?)</t[dh]>",
                      r" \1 |", text, flags=re.DOTALL | re.IGNORECASE)

        # Strip all remaining tags
        text = re.sub(r"<[^>]+>", " ", text)

        # Decode common HTML entities
        text = (text
                .replace("&amp;", "&")
                .replace("&lt;", "<")
                .replace("&gt;", ">")
                .replace("&nbsp;", " ")
                .replace("&quot;", '"')
                .replace("&#39;", "'"))

        # Collapse whitespace
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r" {2,}", " ", text)

        return text.strip()
