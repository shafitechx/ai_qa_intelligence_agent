"""
QA Docs Indexer — indexes QA coverage reports from docs/qa_reports/*.md into Qdrant.

Provides a feedback loop: past QA reports inform future test generation,
so the AI doesn't repeat work already done on similar tickets.

Chunking strategy: by heading section (h2/h3), same as Confluence.
"""
import asyncio
import hashlib
import re
from pathlib import Path
from dataclasses import dataclass

import structlog
from fastembed import TextEmbedding
from qdrant_client.models import Distance, VectorParams, PointStruct

from app.config import settings
from app.rag.qdrant_factory import make_qdrant_client

log = structlog.get_logger()

COLLECTION  = "qa_docs"
VECTOR_SIZE = settings.fastembed_dimensions
QA_REPORTS_DIR = Path("docs/qa_reports")
MIN_SECTION_CHARS = 80
MAX_SECTION_CHARS = 3000

TICKET_RE = re.compile(r"([A-Z][A-Z0-9]+-\d+)")


@dataclass
class QADocChunk:
    file_name: str
    ticket_id: str
    section: str
    content: str

    @property
    def id(self) -> str:
        key = f"{self.file_name}:{self.section}"
        h = hashlib.sha256(key.encode()).hexdigest()
        return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"

    @property
    def payload(self) -> dict:
        return {
            "content": f"[QA Report: {self.ticket_id} — {self.section}]\n\n{self.content}",
            "metadata": {
                "file": self.file_name,
                "ticket_id": self.ticket_id,
                "section": self.section,
                "source": "qa_docs",
            },
        }


def _chunk_report(path: Path) -> list[QADocChunk]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    ticket_match = TICKET_RE.search(path.stem)
    ticket_id = ticket_match.group(1) if ticket_match else path.stem

    chunks: list[QADocChunk] = []
    current_heading = ticket_id
    current_lines: list[str] = []

    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^#{1,3}\s+", stripped):
            _flush(chunks, current_heading, current_lines, path.name, ticket_id)
            current_heading = re.sub(r"^#{1,3}\s+", "", stripped).strip()
            current_lines = []
        else:
            current_lines.append(line)

    _flush(chunks, current_heading, current_lines, path.name, ticket_id)
    return chunks


def _flush(
    chunks: list[QADocChunk],
    heading: str,
    lines: list[str],
    file_name: str,
    ticket_id: str,
) -> None:
    text = "\n".join(lines).strip()
    if len(text) < MIN_SECTION_CHARS:
        return
    chunks.append(QADocChunk(
        file_name=file_name,
        ticket_id=ticket_id,
        section=heading[:80],
        content=text[:MAX_SECTION_CHARS],
    ))


class QADocsIndexer:
    def __init__(self) -> None:
        self._embedder = TextEmbedding(model_name=settings.fastembed_model)
        self._qdrant   = make_qdrant_client()

    async def index_all(self) -> None:
        await self._ensure_collection()
        reports = sorted(QA_REPORTS_DIR.glob("*.md"))
        if not reports:
            log.info("qa_docs_indexer.no_reports", dir=str(QA_REPORTS_DIR))
            return

        log.info("qa_docs_indexer.start", count=len(reports))
        all_chunks: list[QADocChunk] = []
        for path in reports:
            chunks = _chunk_report(path)
            log.info("qa_docs_indexer.chunked", file=path.name, chunks=len(chunks))
            all_chunks.extend(chunks)

        await self._embed_and_upsert(all_chunks)
        log.info("qa_docs_indexer.done", total=len(all_chunks))

    async def _embed_and_upsert(self, chunks: list[QADocChunk]) -> None:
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
            log.info("qa_docs_indexer.upserted", batch=i // batch_size + 1, count=len(points))

    async def _ensure_collection(self) -> None:
        existing = {c.name for c in (await self._qdrant.get_collections()).collections}
        if COLLECTION not in existing:
            await self._qdrant.create_collection(
                collection_name=COLLECTION,
                vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
            )
            log.info("qa_docs_indexer.collection_created", collection=COLLECTION)
