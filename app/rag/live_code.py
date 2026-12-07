"""
Live code retrieval — READ-ONLY.

Replaces the Qdrant `github_backend`/`github_frontend` vector search with a live
read from GitHub, so QA analysis always reasons over the current code.

Flow per ticket, per configured code repo:
  1. Build search terms from the ticket (identifiers + title tokens).
  2. GitHub Code Search on those terms  → candidate file paths.
  3. Score every file path in the tree against the ticket keywords (path match).
  4. Merge + rank; take the top N files.
  5. Fetch those files live from the branch head.

Output chunks use the SAME shape as the Qdrant retriever
(`{source, score, content, metadata}`) with `source` = "github_backend" /
"github_frontend", so the AI context builder and prompts need no changes.
"""
import asyncio

import structlog

from app.config import settings
from app.integrations.github.client import LiveGitHubClient, normalize_repo
from app.rag.query_utils import extract_identifiers, search_terms

log = structlog.get_logger()

BACKEND_COLLECTION = "github_backend"
FRONTEND_COLLECTION = "github_frontend"

# Last-resort defaults (parity with the old GitHubIndexer.REPOS list) so live mode
# works even when no DB rows and no .env repos are configured. DB/.env take priority.
DEFAULT_CODE_REPOS = [
    {"name": "TalentNet/ssr-community", "collection": FRONTEND_COLLECTION, "branch": "main"},
    {"name": "TalentNet/ssr-bench",     "collection": BACKEND_COLLECTION,  "branch": "main"},
    {"name": "TalentNet/deadpool",      "collection": BACKEND_COLLECTION,  "branch": "main"},
    {"name": "TalentNet/the-batman",    "collection": BACKEND_COLLECTION,  "branch": "main"},
    {"name": "TalentNet/green-lantern", "collection": BACKEND_COLLECTION,  "branch": "main"},
]

# Only these file types are worth reading for QA context.
_CODE_EXT = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".vue",
    ".php", ".rb", ".java", ".go", ".cs",
}
_EXT_LANG = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".vue": "vue",
    ".php": "php", ".rb": "ruby", ".java": "java", ".go": "go", ".cs": "csharp",
}
_SKIP_PATH_PARTS = {
    "node_modules", "dist", "build", ".next", "vendor", "coverage",
    "__tests__", "__mocks__", ".git",
}


class LiveCodeRetriever:
    def __init__(self, client: LiveGitHubClient | None = None) -> None:
        self._gh = client or LiveGitHubClient()

    async def retrieve(self, ticket: dict, repos: list[dict]) -> list[dict]:
        """Retrieve live code chunks across all configured code repos."""
        if not settings.github_pat:
            log.warning("live_code.no_pat")
            return []
        results = await asyncio.gather(
            *(self._retrieve_one(ticket, r) for r in repos),
            return_exceptions=True,
        )
        chunks: list[dict] = []
        for r in results:
            if isinstance(r, Exception):
                log.warning("live_code.repo_failed", error=str(r))
                continue
            chunks.extend(r)
        log.info("live_code.done", repos=len(repos), chunks=len(chunks))
        return chunks

    async def _retrieve_one(self, ticket: dict, repo_cfg: dict) -> list[dict]:
        repo = normalize_repo(repo_cfg.get("name", ""))
        if not repo:
            log.warning("live_code.bad_repo", name=repo_cfg.get("name"))
            return []
        collection = repo_cfg.get("collection") or BACKEND_COLLECTION
        repo_type = "frontend" if collection == FRONTEND_COLLECTION else "backend"
        branch = (repo_cfg.get("branch") or "main").strip() or "main"

        terms = search_terms(ticket, settings.live_code_max_searches)
        keywords = {k.lower() for k in extract_identifiers(ticket)} | {t.lower() for t in terms}

        # 1+2. Code search across terms
        scores: dict[str, float] = {}
        search_results = await asyncio.gather(
            *(self._gh.search_code(repo, t) for t in terms),
            return_exceptions=True,
        )
        for res in search_results:
            if isinstance(res, Exception):
                log.warning("live_code.search_failed", repo=repo, error=str(res))
                continue
            for path in res:
                if self._skip(path):
                    continue
                # base weight for a search hit, +bonus for being hit by >1 term
                scores[path] = min(scores.get(path, 0.0) + 0.5, 0.95)

        # 3. Path-name match. The tree adds recall when the token can read it;
        #    either way the keyword bonus also applies to the code-search hits, so
        #    ranking stays multi-signal even when the tree endpoint is unavailable.
        tree: list[str] = []
        try:
            sha = await self._gh.branch_head_sha(repo, branch)
            tree = await self._gh.list_tree(repo, sha)
        except Exception as exc:
            log.info("live_code.tree_unavailable", repo=repo, error=str(exc))

        candidates = set(scores) | {p for p in tree if not self._skip(p)}
        for path in candidates:
            low = path.lower()
            hits = sum(1 for k in keywords if k and k in low)
            if hits:
                scores[path] = min(scores.get(path, 0.0) + 0.15 * hits, 0.95)

        if not scores:
            log.info("live_code.no_candidates", repo=repo)
            return []

        # 4. Rank + cap
        top = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[: settings.live_code_max_files]
        log.info("live_code.ranked", repo=repo, candidates=len(scores), taken=len(top))

        # 5. Fetch content live
        contents = await asyncio.gather(
            *(self._gh.get_file_raw(repo, path, branch) for path, _ in top),
            return_exceptions=True,
        )

        chunks: list[dict] = []
        for (path, score), content in zip(top, contents):
            if isinstance(content, Exception) or not content:
                continue
            ext = _dot_ext(path)
            chunks.append({
                "source": collection,
                "score": round(float(score), 2),
                "content": content[: settings.live_code_file_char_limit],
                "metadata": {
                    "repo": repo,
                    "repo_type": repo_type,
                    "file": path,
                    "chunk_type": "file",
                    "name": path.rsplit("/", 1)[-1],
                    "language": _EXT_LANG.get(ext, ext.lstrip(".") or "text"),
                    "line_start": 1,
                    "ref": branch,
                },
            })
        return chunks

    @staticmethod
    def _skip(path: str) -> bool:
        parts = set(path.split("/"))
        if parts & _SKIP_PATH_PARTS:
            return True
        return _dot_ext(path) not in _CODE_EXT


def _dot_ext(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    return name[name.rfind("."):].lower() if "." in name else ""
