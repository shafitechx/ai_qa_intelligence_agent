"""
CLI runner for GitHub indexing.
Usage:
    python scripts/index_github.py              # index all repos
    python scripts/index_github.py ssr-bench    # index one repo
    python scripts/index_github.py --reclone    # force fresh clone
    python scripts/index_github.py --clean      # drop collections and re-index from scratch
"""
import asyncio, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from app.rag.indexers.github_indexer import GitHubIndexer, REPOS

async def main():
    args = sys.argv[1:]
    force_reclone = "--reclone" in args or "--clean" in args
    clean = "--clean" in args
    target = next((a for a in args if not a.startswith("--")), None)

    indexer = GitHubIndexer()

    if target:
        repo_cfg = next((r for r in REPOS if r["name"] == target), None)
        if not repo_cfg:
            print(f"Unknown repo: {target}. Available: {[r['name'] for r in REPOS]}")
            sys.exit(1)
        await indexer.index_repo(repo_cfg, force_reclone=force_reclone)
    else:
        await indexer.index_all(force_reclone=force_reclone, clean=clean)

    print("Indexing complete.")

asyncio.run(main())
