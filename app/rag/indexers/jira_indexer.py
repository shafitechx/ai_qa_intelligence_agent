"""
Jira Historical Indexer — fetches past QA/bug/story tickets via JQL,
chunks by field sections, stores in Qdrant collection: jira_history.

Provides historical context: what was tested before on similar tickets,
known bugs, recurring patterns, regression areas.

Chunking strategy: each ticket becomes one chunk combining title +
description + acceptance criteria + key fields.
"""
import asyncio
import hashlib
from dataclasses import dataclass

import structlog
from fastembed import TextEmbedding
from qdrant_client.models import Distance, VectorParams, PointStruct

from app.config import settings
from app.integrations.jira.client import JiraClient
from app.rag.qdrant_factory import make_qdrant_client

log = structlog.get_logger()

COLLECTION  = "jira_history"
VECTOR_SIZE = settings.fastembed_dimensions
MIN_CONTENT_CHARS = 50
MAX_CONTENT_CHARS = 3000

# JQL queries to pull historically relevant tickets
JQL_QUERIES = [
    "issuetype in (Bug, Story, Task, Sub-task) AND status in (Done, Closed, Resolved) ORDER BY updated DESC",
]
MAX_RESULTS_PER_QUERY = 500


@dataclass
class JiraChunk:
    ticket_id:   str
    ticket_type: str
    title:       str
    status:      str
    project:     str
    content:     str

    @property
    def id(self) -> str:
        key = f"jira:{self.ticket_id}"
        h = hashlib.sha256(key.encode()).hexdigest()
        return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"

    @property
    def payload(self) -> dict:
        return {
            "content": f"[{self.ticket_type}: {self.ticket_id} — {self.title}]\n\n{self.content}",
            "metadata": {
                "ticket_id":   self.ticket_id,
                "ticket_type": self.ticket_type,
                "title":       self.title,
                "status":      self.status,
                "project":     self.project,
                "source":      "jira_history",
            },
        }


def _build_chunk_content(ticket: dict) -> str:
    parts: list[str] = []

    if ticket.get("description"):
        parts.append(f"Description: {ticket['description'][:800]}")
    if ticket.get("acceptance_criteria"):
        ac = ticket["acceptance_criteria"]
        if ac and ac != ticket.get("description", "")[:len(ac)]:
            parts.append(f"Acceptance Criteria: {ac[:600]}")
    if ticket.get("requirements"):
        parts.append(f"Requirements: {ticket['requirements'][:400]}")
    if ticket.get("risks"):
        parts.append(f"Risks: {ticket['risks'][:300]}")
    if ticket.get("labels"):
        parts.append(f"Labels: {', '.join(ticket['labels'])}")

    return "\n\n".join(parts)


class JiraIndexer:
    def __init__(self) -> None:
        self._embedder = TextEmbedding(model_name=settings.fastembed_model)
        self._qdrant   = make_qdrant_client()
        self._jira     = JiraClient()

    async def index_all(self) -> None:
        await self._ensure_collection()
        all_chunks: list[JiraChunk] = []

        for jql in JQL_QUERIES:
            log.info("jira_indexer.fetching", jql=jql[:80])
            try:
                tickets = await self._fetch_jql(jql)
            except Exception as exc:
                log.warning("jira_indexer.fetch_error", error=str(exc))
                continue

            log.info("jira_indexer.fetched", count=len(tickets))
            for t in tickets:
                chunk = self._to_chunk(t)
                if chunk:
                    all_chunks.append(chunk)

        log.info("jira_indexer.chunked", total=len(all_chunks))
        await self._embed_and_upsert(all_chunks)
        log.info("jira_indexer.done", indexed=len(all_chunks))

    async def _fetch_jql(self, jql: str) -> list[dict]:
        import asyncio
        from atlassian import Jira
        client = Jira(
            url=settings.jira_url,
            username=settings.jira_email,
            password=settings.jira_api_token,
            cloud=True,
        )
        raw = await asyncio.to_thread(
            client.jql,
            jql,
            limit=MAX_RESULTS_PER_QUERY,
            fields=[
                "summary", "description", "status", "issuetype",
                "labels", "project", "parent",
                "customfield_10960",  # requirements
                "customfield_10963",  # risks
            ],
        )
        return raw.get("issues", [])

    def _to_chunk(self, issue: dict) -> JiraChunk | None:
        fields = issue.get("fields", {})
        ticket_id = issue.get("key", "")
        title = fields.get("summary", "")

        description = self._clean(fields.get("description") or "")
        ac = self._clean(fields.get("customfield_10960") or "")
        risks = self._clean(fields.get("customfield_10963") or "")
        labels = fields.get("labels", [])

        parts: list[str] = []
        if description:
            parts.append(f"Description: {description[:800]}")
        if ac and ac != description[:len(ac)]:
            parts.append(f"Acceptance Criteria: {ac[:600]}")
        if risks:
            parts.append(f"Risks: {risks[:300]}")
        if labels:
            parts.append(f"Labels: {', '.join(labels)}")

        content = "\n\n".join(parts)
        if len(content) < MIN_CONTENT_CHARS:
            return None

        return JiraChunk(
            ticket_id=ticket_id,
            ticket_type=fields.get("issuetype", {}).get("name", "Issue"),
            title=title,
            status=fields.get("status", {}).get("name", ""),
            project=fields.get("project", {}).get("key", ""),
            content=content[:MAX_CONTENT_CHARS],
        )

    def _clean(self, text: str) -> str:
        if not text:
            return ""
        text = str(text).strip()
        if text.startswith("{") and "content" in text:
            return ""
        return text

    async def _embed_and_upsert(self, chunks: list[JiraChunk]) -> None:
        batch_size = 50
        for i in range(0, len(chunks), batch_size):
            batch = chunks[i:i + batch_size]
            texts = [c.payload["content"] for c in batch]

            embeddings = await asyncio.to_thread(
                lambda t=texts: [e.tolist() for e in self._embedder.embed(t)]
            )

            points = [
                PointStruct(id=c.id, vector=embeddings[j], payload=c.payload)
                for j, c in enumerate(batch)
            ]

            await self._qdrant.upsert(collection_name=COLLECTION, points=points)
            log.info("jira_indexer.upserted", batch=i // batch_size + 1, count=len(points))

    async def _ensure_collection(self) -> None:
        existing = {c.name for c in (await self._qdrant.get_collections()).collections}
        if COLLECTION not in existing:
            await self._qdrant.create_collection(
                collection_name=COLLECTION,
                vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
            )
            log.info("jira_indexer.collection_created", collection=COLLECTION)
