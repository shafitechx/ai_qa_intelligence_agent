"""Clone all repos and run chunker — no OpenAI key needed for this step."""
import asyncio, sys, os, shutil, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
load_dotenv()

from pathlib import Path
from git import Repo
from app.rag.indexers.github_indexer import REPOS, CodeChunker, REPOS_DIR

PAT = os.getenv("GITHUB_PAT", "")

async def clone_and_chunk():
    chunker = CodeChunker()
    REPOS_DIR.mkdir(exist_ok=True)

    total_chunks = 0
    results = []

    for cfg in REPOS:
        name = cfg["name"]
        url  = cfg["url"].replace("https://", f"https://{PAT}@")
        dest = REPOS_DIR / name
        t0   = time.time()

        if dest.exists():
            print(f"[{name}] already cloned — pulling latest...")
            repo = await asyncio.to_thread(Repo, dest)
            await asyncio.to_thread(repo.remotes.origin.pull)
        else:
            print(f"[{name}] cloning...")
            await asyncio.to_thread(Repo.clone_from, url, dest, depth=1)

        elapsed = time.time() - t0
        print(f"[{name}] done in {elapsed:.1f}s — chunking...")

        # Count files and chunks
        file_count = 0
        chunk_count = 0
        from app.rag.indexers.github_indexer import SKIP_DIRS, CODE_EXTENSIONS, CONFIG_EXTENSIONS, DOC_EXTENSIONS
        for fpath in dest.rglob("*"):
            if fpath.is_file() and not any(s in fpath.parts for s in SKIP_DIRS):
                if fpath.suffix.lower() in CODE_EXTENSIONS | CONFIG_EXTENSIONS | DOC_EXTENSIONS:
                    file_count += 1
                    chunks = chunker.chunk_file(fpath, name, cfg["type"])
                    chunk_count += len(chunks)

        total_chunks += chunk_count
        results.append((name, cfg["lang"], file_count, chunk_count))
        print(f"[{name}] {file_count} files -> {chunk_count} chunks\n")

    print("=" * 55)
    print(f"{'Repo':<20} {'Lang':<12} {'Files':>6} {'Chunks':>7}")
    print("-" * 55)
    for name, lang, files, chunks in results:
        print(f"{name:<20} {lang:<12} {files:>6} {chunks:>7}")
    print("=" * 55)
    print(f"{'TOTAL':<20} {'':<12} {sum(r[2] for r in results):>6} {total_chunks:>7}")
    print("\nCloning + chunking complete. Ready to embed once OpenAI key is added.")

asyncio.run(clone_and_chunk())
