"""
CLI runner for Confluence indexing.
Usage:
    python scripts/index_confluence.py              # index all priority spaces
    python scripts/index_confluence.py ARCH         # index one space
    python scripts/index_confluence.py --priority 1 # index only priority-1 spaces
"""
import asyncio, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
load_dotenv()

from app.rag.indexers.confluence_indexer import ConfluenceIndexer

async def main():
    args = sys.argv[1:]
    priority = 3
    space_key = None

    for i, a in enumerate(args):
        if a == "--priority" and i + 1 < len(args):
            priority = int(args[i + 1])
        elif not a.startswith("--"):
            space_key = a

    indexer = ConfluenceIndexer()

    if space_key:
        await indexer.index_space(space_key)
    else:
        await indexer.index_all(priority=priority)

    print("Confluence indexing complete.")

asyncio.run(main())
