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
from app.rag.query_utils import extract_identifiers, build_code_query

log = structlog.get_logger()

COLLECTIONS = [
    "github_backend",
    "github_frontend",
    "qa_docs",
    "confluence_docs",
    "jira_history",
]

# Intent-aware retrieval (Phase 3): code collections are searched with a query built
# from the ticket's code-ish identifiers; everything else with a feature/business query.
CODE_COLLECTIONS = {"github_backend", "github_frontend"}

TOP_K_PER_COLLECTION = 8

# Relevance gate (Phase 1). Cosine scores below MIN_SCORE are treated as noise and
# dropped, so loosely-related chunks don't dilute the LLM context. FLOOR_PER_COLLECTION
# always keeps each source's top-N as a guard against a mistuned threshold (a source is
# never silently emptied). Tune MIN_SCORE against the eval set in evals/.
MIN_SCORE = 0.30
FLOOR_PER_COLLECTION = 1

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
        """Retrieve relevant chunks using intent-aware queries per collection group.

        Code collections get a query built from the ticket's identifiers; business/process
        collections get a feature query (title + AC + epic/parent titles + labels). Falls
        back to the precomputed `query` if a ticket-derived query comes out empty.
        """
        feature_q = self._feature_query(ticket) or query
        code_q    = self._code_query(ticket) or query
        feature_emb = await self._embed(feature_q)

        chunks: list[dict] = []

        # In "live" mode, code comes straight from GitHub (see below); skip the
        # pre-indexed code collections in Qdrant. In "qdrant" mode, keep them.
        live_code = settings.code_retrieval_mode == "live"
        active_collections = (
            [c for c in COLLECTIONS if c not in CODE_COLLECTIONS] if live_code else COLLECTIONS
        )
        code_emb = None if live_code else await self._embed(code_q)
        log.info(
            "rag.retriever.queries",
            mode=settings.code_retrieval_mode, feature=feature_q[:160], code=code_q[:160],
        )

        for collection in active_collections:
            embedding = code_emb if collection in CODE_COLLECTIONS else feature_emb
            try:
                results = sorted(
                    await self._search(collection, embedding),
                    key=lambda r: r.score, reverse=True,
                )
                # Relevance gate: keep hits at/above MIN_SCORE; always keep the top
                # FLOOR_PER_COLLECTION so a source is never silently empty.
                kept = [r for r in results if r.score >= MIN_SCORE]
                if len(kept) < FLOOR_PER_COLLECTION:
                    kept = results[:FLOOR_PER_COLLECTION]
                if len(kept) != len(results):
                    log.info(
                        "rag.retriever.filtered",
                        collection=collection,
                        kept=len(kept),
                        dropped=len(results) - len(kept),
                        min_score=MIN_SCORE,
                    )
                for r in kept:
                    chunks.append({
                        "source": collection,
                        "score": r.score,
                        "content": r.payload.get("content", ""),
                        "metadata": r.payload.get("metadata", {}),
                    })
            except Exception as exc:
                log.warning("rag.retriever.collection_error", collection=collection, error=str(exc))

        # Live code retrieval (read-only) — replaces the github_* Qdrant collections.
        if live_code:
            try:
                code_chunks = await self._retrieve_live_code(ticket)
                chunks.extend(code_chunks)
            except Exception as exc:
                log.warning("rag.retriever.live_code_error", error=str(exc))

        chunks.sort(key=lambda x: x["score"], reverse=True)
        log.info("rag.retriever.done", total_chunks=len(chunks), min_score=MIN_SCORE)
        return chunks

    async def _retrieve_live_code(self, ticket: dict) -> list[dict]:
        """Read relevant code straight from GitHub (never touches local clones)."""
        from app.rag.live_code import LiveCodeRetriever

        repos = await self._load_code_repos()
        if not repos:
            log.info("rag.retriever.no_code_repos")
            return []
        return await LiveCodeRetriever().retrieve(ticket, repos)

    @staticmethod
    async def _load_code_repos() -> list[dict]:
        """Code repos to read live: DB-managed rows first, then .env fallback.

        Returns dicts of {name, collection, branch}. Only github_backend /
        github_frontend collections are treated as code.
        """
        repos: list[dict] = []
        try:
            from sqlalchemy import select
            from app.db.session import AsyncSessionLocal
            from app.db.models import GitHubRepo

            async with AsyncSessionLocal() as db:
                r = await db.execute(
                    select(GitHubRepo).where(
                        GitHubRepo.collection.in_(("github_backend", "github_frontend"))
                    )
                )
                for row in r.scalars().all():
                    repos.append({
                        "name": row.name,
                        "collection": row.collection,
                        "branch": row.branch or "main",
                    })
        except Exception as exc:
            log.warning("rag.retriever.code_repos_db_error", error=str(exc))

        if not repos:  # .env fallback
            if settings.github_backend_repo:
                repos.append({"name": settings.github_backend_repo,
                              "collection": "github_backend", "branch": "main"})
            if settings.github_frontend_repo:
                repos.append({"name": settings.github_frontend_repo,
                              "collection": "github_frontend", "branch": "main"})

        if not repos:  # last-resort built-in defaults (parity with old indexer)
            from app.rag.live_code import DEFAULT_CODE_REPOS
            repos = list(DEFAULT_CODE_REPOS)
        return repos

    # ── Intent-aware query builders (Phase 3) ──────────────────────────────────

    @staticmethod
    def _epic_title(ticket: dict) -> str:
        e = ticket.get("epic")
        if isinstance(e, dict):
            return e.get("title", "") or ""
        return str(e) if e else ""

    @staticmethod
    def _parent_title(ticket: dict) -> str:
        p = ticket.get("parent")
        if isinstance(p, dict):
            return p.get("title") or p.get("summary") or ""
        return ""

    def _feature_query(self, ticket: dict) -> str:
        """Business/process query: what the feature IS (→ confluence/qa/jira)."""
        parts = [
            ticket.get("title", ""),
            (ticket.get("acceptance_criteria", "") or "")[:400],
            self._epic_title(ticket),
            self._parent_title(ticket),
            " ".join(ticket.get("labels", []) or []),
        ]
        return " ".join(p for p in parts if p).strip()[:600]

    def _code_query(self, ticket: dict) -> str:
        """Code query: what implements it — title + labels + identifiers (shared logic)."""
        return build_code_query(ticket)

    @staticmethod
    def _extract_identifiers(ticket: dict) -> list[str]:
        """Pull code-ish tokens from the ticket (shared logic)."""
        return extract_identifiers(ticket)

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
