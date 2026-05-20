"""
CLI runner for QA Docs indexing.
Usage:
    python scripts/index_qa_docs.py    # index all docs/qa_reports/*.md
"""
import asyncio, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

from app.rag.indexers.qa_docs_indexer import QADocsIndexer

async def main():
    indexer = QADocsIndexer()
    await indexer.index_all()
    print("QA docs indexing complete.")

asyncio.run(main())
