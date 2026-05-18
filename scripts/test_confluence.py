"""
Test Confluence client + chunker against real spaces.
Validates: connection, text extraction, chunking quality.
No OpenAI key needed — stops before embedding.
"""
import asyncio, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
load_dotenv()

from app.integrations.confluence.client import ConfluenceClient
from app.rag.indexers.confluence_indexer import ConfluenceChunker

TEST_SPACES = ["ARCH", "DT", "devops"]

async def main():
    client  = ConfluenceClient()
    chunker = ConfluenceChunker()

    total_pages  = 0
    total_chunks = 0

    for space_key in TEST_SPACES:
        print(f"\n{'='*55}")
        print(f"Space: [{space_key}]")
        print('='*55)

        pages = await client.get_all_pages(space_key, max_pages=10)
        print(f"Pages fetched: {len(pages)}")

        for page in pages[:3]:
            chunks = chunker.chunk_page(page)
            total_chunks += len(chunks)
            print(f"\n  [{page['id']}] {page['title']}")
            print(f"  Body length: {len(page['body'])} chars")
            print(f"  Chunks: {len(chunks)}")
            for ch in chunks[:2]:
                preview = ch.content[:120].replace('\n', ' ')
                print(f"    [{ch.section[:40]}] {preview}...")

        total_pages += len(pages)

    print(f"\n{'='*55}")
    print(f"TOTAL: {total_pages} pages -> {total_chunks} chunks across {len(TEST_SPACES)} spaces")
    print("Confluence client + chunker: OK")
    print("\nReady to index once OpenAI API key is added to .env")

asyncio.run(main())
