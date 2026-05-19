"""
Confluence Indexer — Step 3.

Fetches pages from key Confluence spaces, chunks by heading section,
generates fastembed embeddings (no API key), stores in Qdrant collection: confluence_docs.

Chunking strategy: by heading / section / workflow / business rule group.
Never stores full pages as single vectors.
"""
import asyncio
import hashlib
from dataclasses import dataclass

import structlog
from fastembed import TextEmbedding
from qdrant_client.models import Distance, VectorParams, PointStruct

from app.config import settings
from app.integrations.confluence.client import ConfluenceClient, QA_RELEVANT_SPACES
from app.rag.qdrant_factory import make_qdrant_client

log = structlog.get_logger()

COLLECTION  = "confluence_docs"
VECTOR_SIZE = settings.fastembed_dimensions
MIN_SECTION_CHARS = 100
MAX_SECTION_CHARS = 2500


# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class ConfluenceChunk:
    page_id:     str
    page_title:  str
    space_key:   str
    section:     str   # heading that introduced this section
    content:     str
    url:         str

    @property
    def id(self) -> str:
        key = f"{self.page_id}:{self.section}"
        h = hashlib.sha256(key.encode()).hexdigest()
        return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"

    @property
    def payload(self) -> dict:
        return {
            "content": f"[{self.page_title} — {self.section}]\n\n{self.content}",
            "metadata": {
                "page_id":    self.page_id,
                "page_title": self.page_title,
                "space_key":  self.space_key,
                "section":    self.section,
                "url":        self.url,
                "source":     "confluence",
            },
        }


# ── Chunker ───────────────────────────────────────────────────────────────────

class ConfluenceChunker:
    """Splits a page body into heading-level sections."""

    def chunk_page(self, page: dict) -> list[ConfluenceChunk]:
        body = page["body"]
        lines = body.splitlines()

        chunks: list[ConfluenceChunk] = []
        current_heading = page["title"]
        current_lines: list[str] = []

        for line in lines:
            stripped = line.strip()
            if stripped.startswith("## "):
                # Flush current section
                self._flush(chunks, current_heading, current_lines, page)
                current_heading = stripped[3:].strip()
                current_lines = []
            else:
                current_lines.append(line)

        # Flush final section
        self._flush(chunks, current_heading, current_lines, page)

        # If no headings found, chunk the whole page body in 2500-char windows
        if not chunks:
            chunks = self._sliding_window(page)

        return chunks

    def _flush(
        self,
        chunks: list[ConfluenceChunk],
        heading: str,
        lines: list[str],
        page: dict,
    ) -> None:
        text = "\n".join(lines).strip()
        if len(text) < MIN_SECTION_CHARS:
            return
        chunks.append(ConfluenceChunk(
            page_id=page["id"],
            page_title=page["title"],
            space_key=page["space_key"],
            section=heading,
            content=text[:MAX_SECTION_CHARS],
            url=page["url"],
        ))

    def _sliding_window(self, page: dict) -> list[ConfluenceChunk]:
        body = page["body"]
        chunks: list[ConfluenceChunk] = []
        step = MAX_SECTION_CHARS - 200  # 200-char overlap
        for i, start in enumerate(range(0, len(body), step)):
            chunk_text = body[start:start + MAX_SECTION_CHARS]
            if len(chunk_text) < MIN_SECTION_CHARS:
                break
            chunks.append(ConfluenceChunk(
                page_id=page["id"],
                page_title=page["title"],
                space_key=page["space_key"],
                section=f"{page['title']} (part {i + 1})",
                content=chunk_text,
                url=page["url"],
            ))
        return chunks


# ── Indexer ───────────────────────────────────────────────────────────────────

class ConfluenceIndexer:
    def __init__(self) -> None:
        self._embedder = TextEmbedding(model_name=settings.fastembed_model)
        self._qdrant   = make_qdrant_client()
        self._client   = ConfluenceClient()
        self._chunker  = ConfluenceChunker()

    async def index_all(self, priority: int = 3) -> None:
        """Index all spaces up to the given priority level (1=highest)."""
        await self._ensure_collection()
        spaces = [s for s in QA_RELEVANT_SPACES if s["priority"] <= priority]
        log.info("confluence_indexer.start", spaces=[s["key"] for s in spaces])
        for space in spaces:
            await self.index_space(space["key"], space["name"])

    async def index_space(self, space_key: str, space_name: str = "") -> None:
        log.info("confluence_indexer.space.start", space=space_key)
        try:
            pages = await self._client.get_all_pages(space_key)
        except Exception as exc:
            log.warning("confluence_indexer.space.skip", space=space_key, error=str(exc))
            return

        all_chunks: list[ConfluenceChunk] = []
        for page in pages:
            chunks = self._chunker.chunk_page(page)
            all_chunks.extend(chunks)

        log.info("confluence_indexer.chunked",
                 space=space_key, pages=len(pages), chunks=len(all_chunks))

        await self._embed_and_upsert(all_chunks, space_key)
        log.info("confluence_indexer.space.done",
                 space=space_key, indexed=len(all_chunks))

    async def _embed_and_upsert(
        self, chunks: list[ConfluenceChunk], space: str
    ) -> None:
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
            log.info("confluence_indexer.upserted",
                     space=space, batch=i // batch_size + 1, count=len(points))

    async def _ensure_collection(self) -> None:
        existing = {c.name for c in (await self._qdrant.get_collections()).collections}
        if COLLECTION not in existing:
            await self._qdrant.create_collection(
                collection_name=COLLECTION,
                vectors_config=VectorParams(
                    size=VECTOR_SIZE, distance=Distance.COSINE
                ),
            )
            log.info("confluence_indexer.collection_created", collection=COLLECTION)
