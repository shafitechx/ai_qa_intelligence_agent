"""
RAG Retriever: queries Qdrant collections for relevant organizational knowledge.
Retrieves ONLY focused, relevant chunks — never full repos or full Confluence spaces.
"""
import asyncio
import structlog
from fastembed import TextEmbedding
from qdrant_client.models import ScoredPoint

from app.config import settings
from app.rag.qdrant_factory import make_qdrant_client

log = structlog.get_logger()

COLLECTIONS = [
    "github_backend",
    "github_frontend",
    "qa_docs",
    "confluence_docs",
    "jira_history",
]

TOP_K_PER_COLLECTION = 8

# Module-level singleton — model loads once, reused across all requests
_embedder: TextEmbedding | None = None


def _get_embedder() -> TextEmbedding:
    global _embedder
    if _embedder is None:
        _embedder = TextEmbedding(model_name=settings.fastembed_model)
    return _embedder


class RAGRetriever:
    def __init__(self) -> None:
        self._qdrant = make_qdrant_client()

    async def retrieve(self, query: str, ticket: dict) -> list[dict]:
        """Embed the query and retrieve relevant chunks from all collections."""
        embedding = await self._embed(query)
        chunks: list[dict] = []

        for collection in COLLECTIONS:
            try:
                results = await self._search(collection, embedding)
                for r in results:
                    chunks.append({
                        "source": collection,
                        "score": r.score,
                        "content": r.payload.get("content", ""),
                        "metadata": r.payload.get("metadata", {}),
                    })
            except Exception as exc:
                log.warning("rag.retriever.collection_error", collection=collection, error=str(exc))

        chunks.sort(key=lambda x: x["score"], reverse=True)
        log.info("rag.retriever.done", total_chunks=len(chunks))
        return chunks

    async def _embed(self, text: str) -> list[float]:
        embedder = _get_embedder()
        truncated = text[:8000]
        result = await asyncio.to_thread(
            lambda: list(embedder.embed([truncated]))[0].tolist()
        )
        return result

    async def _search(self, collection: str, embedding: list[float]) -> list[ScoredPoint]:
        result = await self._qdrant.query_points(
            collection_name=collection,
            query=embedding,
            limit=TOP_K_PER_COLLECTION,
            with_payload=True,
        )
        return result.points
