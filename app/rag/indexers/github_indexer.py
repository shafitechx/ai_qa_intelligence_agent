"""
GitHub Repository Indexer — Step 2.

Clones repos, chunks code by semantic unit (class/function/route/component),
generates fastembed embeddings (no API key), stores in Qdrant.

Chunking strategy:
  - Python/JS/TS: by function or class block
  - PHP/Ruby:     by method/class
  - Config/YAML:  by top-level key block
  - Markdown/txt: by heading section
  Never uses random token chunking.
"""
import os
import re
import asyncio
import hashlib
import shutil
import stat
from pathlib import Path
from dataclasses import dataclass

import structlog
from fastembed import TextEmbedding
from git import Repo
from qdrant_client.models import Distance, VectorParams, PointStruct

from app.config import settings
from app.rag.qdrant_factory import make_qdrant_client

log = structlog.get_logger()


def _force_remove(func, path, exc_info):
    """onerror handler for shutil.rmtree — clears read-only bit on Windows git objects."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        pass


# ── Config ────────────────────────────────────────────────────────────────────

REPOS_DIR = Path("repos")          # local clone directory (git-ignored)
BACKEND_COLLECTION  = "github_backend"
FRONTEND_COLLECTION = "github_frontend"
VECTOR_SIZE = settings.fastembed_dimensions


def _collection_for(repo_cfg: dict) -> str:
    return FRONTEND_COLLECTION if repo_cfg.get("type") == "frontend" else BACKEND_COLLECTION


def _parse_repo_name(name: str) -> tuple[str, str]:
    """From a stored repo identifier (full URL or 'org/repo') return (clone_url, slug).

    Accepts e.g. 'https://github.com/TalentNet/ssr-community.git', that same URL
    without '.git', or 'TalentNet/ssr-community'. The slug is the bare repo name,
    used for the local clone dir and chunk metadata.
    """
    n = (name or "").strip().rstrip("/")
    if n.startswith("http://") or n.startswith("https://"):
        clone_url = n if n.endswith(".git") else n + ".git"
    elif n.endswith(".git"):
        clone_url = n
    else:
        clone_url = f"https://github.com/{n}.git"
    slug = clone_url.rstrip("/").split("/")[-1]
    if slug.endswith(".git"):
        slug = slug[:-4]
    return clone_url, slug
MAX_CHUNK_TOKENS = 400             # max tokens per chunk
MIN_CHUNK_CHARS = 80               # skip trivially small chunks

# File extensions to index per category
CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx",
    ".php", ".rb", ".java", ".go", ".cs",
    ".vue", ".blade.php",
}
CONFIG_EXTENSIONS = {".yaml", ".yml", ".json", ".env.example"}
DOC_EXTENSIONS = {".md", ".txt", ".rst"}

# Directories to skip entirely
SKIP_DIRS = {
    "node_modules", ".git", "dist", "build", ".next",
    "coverage", "__pycache__", ".venv", "vendor",
    "migrations", ".mypy_cache",
}

REPOS: list[dict] = [
    {"name": "ssr-community",  "url": "https://github.com/TalentNet/ssr-community.git",  "type": "frontend",  "lang": "typescript"},
    {"name": "ssr-bench",      "url": "https://github.com/TalentNet/ssr-bench.git",      "type": "backend",   "lang": "typescript"},
    {"name": "deadpool",       "url": "https://github.com/TalentNet/deadpool.git",       "type": "backend",   "lang": "php"},
    {"name": "the-batman",     "url": "https://github.com/TalentNet/the-batman.git",     "type": "backend",   "lang": "php"},
    {"name": "green-lantern",  "url": "https://github.com/TalentNet/green-lantern.git",  "type": "backend",   "lang": "php"},
]


# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class CodeChunk:
    repo: str
    repo_type: str
    file_path: str
    chunk_type: str      # "function" | "class" | "component" | "section" | "block"
    name: str            # function/class name or heading
    content: str
    language: str
    line_start: int = 0

    @property
    def id(self) -> str:
        key = f"{self.repo}:{self.file_path}:{self.name}:{self.line_start}"
        h = hashlib.sha256(key.encode()).hexdigest()
        # Format as UUID so Qdrant accepts it
        return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"

    @property
    def payload(self) -> dict:
        return {
            "content": self.content,
            "metadata": {
                "repo": self.repo,
                "repo_type": self.repo_type,
                "file": self.file_path,
                "chunk_type": self.chunk_type,
                "name": self.name,
                "language": self.language,
                "line_start": self.line_start,
            },
        }


# ── Chunker ───────────────────────────────────────────────────────────────────

class CodeChunker:
    """Chunks source files by semantic unit — never random tokens."""

    def chunk_file(self, path: Path, repo: str, repo_type: str) -> list[CodeChunk]:
        ext = path.suffix.lower()
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return []

        if len(content.strip()) < MIN_CHUNK_CHARS:
            return []

        if ext in {".py"}:
            return self._chunk_python(content, path, repo, repo_type)
        elif ext in {".js", ".ts", ".jsx", ".tsx", ".vue"}:
            return self._chunk_js_ts(content, path, repo, repo_type)
        elif ext in {".php"}:
            return self._chunk_php(content, path, repo, repo_type)
        elif ext in {".md", ".rst"}:
            return self._chunk_markdown(content, path, repo, repo_type)
        elif ext in {".yaml", ".yml"}:
            return self._chunk_yaml(content, path, repo, repo_type)
        else:
            return self._chunk_as_block(content, path, repo, repo_type, ext)

    def _chunk_python(self, content: str, path: Path, repo: str, repo_type: str) -> list[CodeChunk]:
        chunks: list[CodeChunk] = []
        lines = content.splitlines()
        # Match top-level and class-level def/class
        pattern = re.compile(r"^(class|def|async def)\s+(\w+)", re.MULTILINE)
        matches = list(pattern.finditer(content))

        for i, m in enumerate(matches):
            start_line = content[:m.start()].count("\n")
            end_pos = matches[i + 1].start() if i + 1 < len(matches) else len(content)
            block = content[m.start():end_pos].strip()
            if len(block) < MIN_CHUNK_CHARS:
                continue
            chunk_type = "class" if m.group(1) == "class" else "function"
            chunks.append(CodeChunk(
                repo=repo, repo_type=repo_type,
                file_path=str(path), chunk_type=chunk_type,
                name=m.group(2), content=block[:3000],
                language="python", line_start=start_line,
            ))

        if not chunks:
            chunks.append(self._whole_file_chunk(content, path, repo, repo_type, "python"))
        return chunks

    def _chunk_js_ts(self, content: str, path: Path, repo: str, repo_type: str) -> list[CodeChunk]:
        chunks: list[CodeChunk] = []
        # Match functions, arrow functions, React components, classes
        pattern = re.compile(
            r"(?:^|\n)(?:export\s+)?(?:default\s+)?(?:async\s+)?"
            r"(?:function\s+(\w+)|class\s+(\w+)|const\s+(\w+)\s*=\s*(?:async\s*)?\(?)",
            re.MULTILINE,
        )
        matches = list(pattern.finditer(content))

        for i, m in enumerate(matches):
            name = m.group(1) or m.group(2) or m.group(3) or "anonymous"
            start_line = content[:m.start()].count("\n")
            end_pos = matches[i + 1].start() if i + 1 < len(matches) else len(content)
            block = content[m.start():end_pos].strip()
            if len(block) < MIN_CHUNK_CHARS:
                continue
            lang = "typescript" if path.suffix in {".ts", ".tsx"} else "javascript"
            chunk_type = "class" if m.group(2) else "component" if name[0].isupper() else "function"
            chunks.append(CodeChunk(
                repo=repo, repo_type=repo_type,
                file_path=str(path), chunk_type=chunk_type,
                name=name, content=block[:3000],
                language=lang, line_start=start_line,
            ))

        if not chunks:
            chunks.append(self._whole_file_chunk(content, path, repo, repo_type, "javascript"))
        return chunks

    def _chunk_php(self, content: str, path: Path, repo: str, repo_type: str) -> list[CodeChunk]:
        chunks: list[CodeChunk] = []
        # Match classes, interfaces, traits, functions
        pattern = re.compile(
            r"(?:^|\n)(?:(?:abstract|final)\s+)?(?:class|interface|trait|function)\s+(\w+)",
            re.MULTILINE,
        )
        matches = list(pattern.finditer(content))
        for i, m in enumerate(matches):
            start_line = content[:m.start()].count("\n")
            end_pos = matches[i + 1].start() if i + 1 < len(matches) else len(content)
            block = content[m.start():end_pos].strip()
            if len(block) < MIN_CHUNK_CHARS:
                continue
            keyword = m.group(0).strip().split()[0]
            chunk_type = "class" if keyword in {"class", "interface", "trait"} else "function"
            chunks.append(CodeChunk(
                repo=repo, repo_type=repo_type,
                file_path=str(path), chunk_type=chunk_type,
                name=m.group(1), content=block[:3000],
                language="php", line_start=start_line,
            ))
        if not chunks:
            chunks.append(self._whole_file_chunk(content, path, repo, repo_type, "php"))
        return chunks

    def _chunk_markdown(self, content: str, path: Path, repo: str, repo_type: str) -> list[CodeChunk]:
        chunks: list[CodeChunk] = []
        sections = re.split(r"(?m)^#{1,3}\s+", content)
        headings = ["intro"] + re.findall(r"(?m)^#{1,3}\s+(.+)", content)

        for heading, section in zip(headings, sections):
            if len(section.strip()) < MIN_CHUNK_CHARS:
                continue
            chunks.append(CodeChunk(
                repo=repo, repo_type=repo_type,
                file_path=str(path), chunk_type="section",
                name=heading.strip()[:80], content=section.strip()[:3000],
                language="markdown",
            ))
        return chunks

    def _chunk_yaml(self, content: str, path: Path, repo: str, repo_type: str) -> list[CodeChunk]:
        # Keep YAML files as single blocks (usually config — small enough)
        return [self._whole_file_chunk(content, path, repo, repo_type, "yaml")]

    def _chunk_as_block(self, content: str, path: Path, repo: str, repo_type: str, ext: str) -> list[CodeChunk]:
        lang = ext.lstrip(".") or "text"
        return [self._whole_file_chunk(content, path, repo, repo_type, lang)]

    def _whole_file_chunk(self, content: str, path: Path, repo: str, repo_type: str, lang: str) -> CodeChunk:
        return CodeChunk(
            repo=repo, repo_type=repo_type,
            file_path=str(path), chunk_type="block",
            name=path.name, content=content[:3000],
            language=lang,
        )


# ── Indexer ───────────────────────────────────────────────────────────────────

class GitHubIndexer:
    def __init__(self) -> None:
        self._embedder = TextEmbedding(model_name=settings.fastembed_model)
        self._qdrant   = make_qdrant_client()
        self._chunker  = CodeChunker()
        self._pat      = settings.github_pat
        self._ensure_git_safe()

    @staticmethod
    def _ensure_git_safe() -> None:
        """Trust bind-mounted clone dirs.

        `repos/` is a Docker bind-mount, so clones are owned by the host UID while
        git runs as a different user in the container — git then aborts with
        'detected dubious ownership'. Marking the paths safe avoids that.
        """
        try:
            from git import Git
            Git().config("--global", "--add", "safe.directory", "*")
        except Exception as exc:
            log.warning("github_indexer.git_safe_failed", error=str(exc))

    async def index_all(self, force_reclone: bool = False, clean: bool = False) -> int:
        if clean:
            await self._drop_collections()
        await self._ensure_collections()
        total = 0
        for repo_cfg in REPOS:
            total += await self.index_repo(repo_cfg, force_reclone=force_reclone) or 0
        return total

    async def index_repo(self, repo_cfg: dict, force_reclone: bool = False) -> int:
        """Index one repo and return the number of chunks indexed.

        Accepts either a built-in REPOS entry (name=slug, url, type) or a
        DB-backed repo (name = URL or 'org/repo', explicit `collection`, `branch`).
        """
        # Resolve clone URL, slug, and collection from whichever shape we got.
        if repo_cfg.get("url") and repo_cfg.get("type"):          # built-in REPOS entry
            url = repo_cfg["url"]
            slug = repo_cfg["name"]
            collection = _collection_for(repo_cfg)
        else:                                                      # DB-backed repo
            url, slug = _parse_repo_name(repo_cfg.get("name", ""))
            collection = repo_cfg.get("collection") or BACKEND_COLLECTION

        repo_type = "frontend" if collection == FRONTEND_COLLECTION else "backend"
        branch = (repo_cfg.get("branch") or "main").strip() or "main"
        clone_dir = REPOS_DIR / slug

        await self._ensure_collections()
        log.info("github_indexer.start", repo=slug, collection=collection, branch=branch)

        # Clone or pull
        clone_url = self._inject_pat(url)
        if force_reclone and clone_dir.exists():
            shutil.rmtree(clone_dir, onexc=_force_remove)

        if not clone_dir.exists():
            log.info("github_indexer.cloning", repo=slug, branch=branch)
            try:
                await asyncio.to_thread(lambda: Repo.clone_from(clone_url, clone_dir, branch=branch))
            except Exception as exc:
                # Requested branch may not exist — fall back to the repo's default branch.
                log.warning("github_indexer.branch_fallback", repo=slug, branch=branch, error=str(exc))
                if clone_dir.exists():
                    shutil.rmtree(clone_dir, onexc=_force_remove)
                await asyncio.to_thread(Repo.clone_from, clone_url, clone_dir)
        else:
            log.info("github_indexer.pulling", repo=slug)
            try:
                repo = await asyncio.to_thread(Repo, clone_dir)
                # Bind-mounted clones often pick up working-tree noise (CRLF/LF,
                # file-mode flips) that makes `git pull` refuse. These are
                # throwaway read-only clones, so discard local changes first.
                await asyncio.to_thread(lambda: repo.git.reset("--hard"))
                await asyncio.to_thread(lambda: repo.git.clean("-fd"))
                await asyncio.to_thread(repo.remotes.origin.pull)
            except Exception as exc:
                # Last resort — wipe and re-clone for a guaranteed clean tree.
                log.warning("github_indexer.pull_failed_reclone", repo=slug, error=str(exc))
                shutil.rmtree(clone_dir, onexc=_force_remove)
                try:
                    await asyncio.to_thread(lambda: Repo.clone_from(clone_url, clone_dir, branch=branch))
                except Exception:
                    await asyncio.to_thread(Repo.clone_from, clone_url, clone_dir)

        # Walk files and chunk
        chunks: list[CodeChunk] = []
        for file_path in self._walk_files(clone_dir):
            file_chunks = self._chunker.chunk_file(file_path, slug, repo_type)
            chunks.extend(file_chunks)

        log.info("github_indexer.chunked", repo=slug, total_chunks=len(chunks))

        # Embed and upsert in batches
        await self._embed_and_upsert(chunks, repo=slug, collection=collection)
        log.info("github_indexer.done", repo=slug, collection=collection, indexed=len(chunks))
        return len(chunks)

    async def _embed_and_upsert(self, chunks: list[CodeChunk], repo: str, collection: str) -> None:
        batch_size = 50
        for i in range(0, len(chunks), batch_size):
            batch = chunks[i:i + batch_size]
            texts = [c.content for c in batch]

            embeddings = await asyncio.to_thread(
                lambda t=texts: [e.tolist() for e in self._embedder.embed(t)]
            )

            points = [
                PointStruct(id=c.id, vector=embeddings[j], payload=c.payload)
                for j, c in enumerate(batch)
            ]

            await self._qdrant.upsert(collection_name=collection, points=points)
            log.info("github_indexer.upserted", repo=repo, collection=collection, batch=i // batch_size + 1, count=len(points))

    async def _drop_collections(self) -> None:
        existing = {c.name for c in (await self._qdrant.get_collections()).collections}
        for collection in (BACKEND_COLLECTION, FRONTEND_COLLECTION):
            if collection in existing:
                await self._qdrant.delete_collection(collection)
                log.info("github_indexer.collection_dropped", collection=collection)

    async def _ensure_collections(self) -> None:
        existing = {c.name for c in (await self._qdrant.get_collections()).collections}
        for collection in (BACKEND_COLLECTION, FRONTEND_COLLECTION):
            if collection not in existing:
                await self._qdrant.create_collection(
                    collection_name=collection,
                    vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
                )
                log.info("github_indexer.collection_created", collection=collection)

    def _walk_files(self, root: Path):
        for path in root.rglob("*"):
            if path.is_file() and not any(skip in path.parts for skip in SKIP_DIRS):
                ext = path.suffix.lower()
                if ext in CODE_EXTENSIONS | CONFIG_EXTENSIONS | DOC_EXTENSIONS:
                    yield path

    def _inject_pat(self, url: str) -> str:
        """Inject GitHub PAT into clone URL for private repos."""
        if self._pat and "github.com" in url:
            return url.replace("https://", f"https://{self._pat}@")
        return url
