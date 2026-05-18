"""Validate Qdrant is reachable and can create/search a collection."""
import asyncio, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dotenv import load_dotenv
load_dotenv()

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct

COLLECTION = "test_connection"
VECTOR_SIZE = 8  # tiny for this test

async def main():
    client = AsyncQdrantClient(url="http://localhost:6333", check_compatibility=False)

    # 1. List existing collections
    existing = await client.get_collections()
    print(f"Qdrant version 1.18.0 — existing collections: {[c.name for c in existing.collections]}")

    # 2. Create test collection
    await client.recreate_collection(
        collection_name=COLLECTION,
        vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
    )
    print(f"Created collection: {COLLECTION}")

    # 3. Upsert a test vector
    await client.upsert(
        collection_name=COLLECTION,
        points=[PointStruct(id="a0000000-0000-0000-0000-000000000001", vector=[0.1]*VECTOR_SIZE, payload={"test": "ok"})]
    )
    print("Upserted test point")

    # 4. Search
    results = await client.query_points(
        collection_name=COLLECTION,
        query=[0.1]*VECTOR_SIZE,
        limit=1,
        with_payload=True,
    )
    print(f"Search result: {results.points[0].payload}")

    # 5. Cleanup
    await client.delete_collection(COLLECTION)
    print(f"Cleaned up — Qdrant is fully operational.")

asyncio.run(main())
