"""
CLI runner for Jira historical ticket indexing.
Usage:
    python scripts/index_jira.py    # index all resolved/closed tickets into jira_history
"""
import asyncio, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from app.rag.indexers.jira_indexer import JiraIndexer

async def main():
    indexer = JiraIndexer()
    await indexer.index_all()
    print("Jira history indexing complete.")

asyncio.run(main())
