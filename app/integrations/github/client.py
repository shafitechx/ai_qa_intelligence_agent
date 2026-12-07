"""
Live GitHub client — READ-ONLY.

Reads code straight from GitHub's REST API so QA analysis always sees the current
`main` (or configured branch), with no local clone to go stale.

SAFETY: this client issues **HTTP GET only**. There is deliberately no method that
POSTs/PUTs/PATCHes/DELETEs — it cannot create, edit, or delete anything on GitHub.
`_get` is the single request path and asserts the verb, so a future change can't
silently introduce a write.
"""
import asyncio

import httpx
import structlog

from app.config import settings

log = structlog.get_logger()

GITHUB_API = "https://api.github.com"
_TIMEOUT = httpx.Timeout(20.0)
_MAX_RETRIES = 3


def normalize_repo(name: str) -> str:
    """Return the 'org/repo' slug from a full URL or an 'org/repo' string.

    Accepts 'https://github.com/Org/Repo(.git)', 'Org/Repo', with/without trailing
    slash. Returns '' if it can't be parsed.
    """
    n = (name or "").strip().rstrip("/")
    if not n:
        return ""
    if n.startswith("http://") or n.startswith("https://"):
        n = n.split("github.com/", 1)[-1]
    if n.endswith(".git"):
        n = n[:-4]
    parts = [p for p in n.split("/") if p]
    if len(parts) >= 2:
        return f"{parts[-2]}/{parts[-1]}"
    return ""


class LiveGitHubClient:
    """Read-only accessor for GitHub repo content via the REST API."""

    def __init__(self, pat: str | None = None) -> None:
        self._pat = pat or settings.github_pat
        self._headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._pat:
            self._headers["Authorization"] = f"Bearer {self._pat}"
        # cache branch head SHAs for the lifetime of the client (per request cycle)
        self._sha_cache: dict[str, str] = {}
        # GitHub code search enforces a strict *secondary* limit that trips on
        # concurrent/bursty requests. Serialize search calls through a lock and
        # space them out so a multi-repo ticket doesn't get 429'd.
        self._search_lock = asyncio.Lock()

    # ── single request path: GET only ─────────────────────────────────────────
    async def _get(
        self, path: str, *, params: dict | None = None, accept: str | None = None,
        method: str = "GET",
    ) -> httpx.Response:
        assert method == "GET", "LiveGitHubClient is read-only: only GET is permitted"
        url = path if path.startswith("http") else f"{GITHUB_API}{path}"
        headers = dict(self._headers)
        if accept:
            headers["Accept"] = accept

        last_exc: Exception | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
                    resp = await client.get(url, headers=headers, params=params)
                # Rate-limited or transient server error → back off and retry
                if resp.status_code in (403, 429) and \
                        resp.headers.get("X-RateLimit-Remaining") == "0":
                    wait = min(2 ** attempt, 8)
                    log.warning("github.live.rate_limited", url=url, attempt=attempt, wait=wait)
                    await asyncio.sleep(wait)
                    continue
                if resp.status_code >= 500:
                    await asyncio.sleep(min(2 ** attempt, 8))
                    continue
                resp.raise_for_status()
                return resp
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
                if attempt == _MAX_RETRIES - 1:
                    raise
                await asyncio.sleep(min(2 ** attempt, 8))
        if last_exc:
            raise last_exc
        raise RuntimeError("github.live: request failed without exception")

    # ── read helpers ──────────────────────────────────────────────────────────
    async def branch_head_sha(self, repo: str, branch: str = "main") -> str:
        """Head commit SHA of a branch (cached). Used as a freshness/cache key."""
        key = f"{repo}@{branch}"
        if key in self._sha_cache:
            return self._sha_cache[key]
        resp = await self._get(f"/repos/{repo}/branches/{branch}")
        sha = resp.json().get("commit", {}).get("sha", "")
        self._sha_cache[key] = sha
        return sha

    async def search_code(self, repo: str, term: str, per_page: int = 10) -> list[str]:
        """Return file paths in `repo` matching `term` (default-branch code search).

        Serialized + throttled to respect GitHub's secondary search rate limit.
        """
        q = f"{term} repo:{repo}"
        async with self._search_lock:
            resp = await self._get("/search/code", params={"q": q, "per_page": per_page})
            await asyncio.sleep(settings.live_code_search_delay)
        return [it.get("path", "") for it in resp.json().get("items", []) if it.get("path")]

    async def list_tree(self, repo: str, sha: str) -> list[str]:
        """All blob (file) paths at a commit SHA."""
        resp = await self._get(f"/repos/{repo}/git/trees/{sha}", params={"recursive": "1"})
        return [
            e.get("path", "")
            for e in resp.json().get("tree", [])
            if e.get("type") == "blob" and e.get("path")
        ]

    async def get_file_raw(self, repo: str, path: str, ref: str = "main") -> str:
        """Raw file content from a ref. Empty string on any failure (never raises)."""
        try:
            resp = await self._get(
                f"/repos/{repo}/contents/{path}",
                params={"ref": ref},
                accept="application/vnd.github.raw",
            )
            return resp.text
        except Exception as exc:
            log.warning("github.live.file_fetch_failed", repo=repo, path=path, error=str(exc))
            return ""
