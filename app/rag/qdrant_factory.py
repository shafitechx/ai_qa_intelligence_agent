"""
Returns the right AsyncQdrantClient based on config:
  QDRANT_PATH set  → local file mode  (no server, no Docker needed)
  QDRANT_PATH empty → server mode     (uses QDRANT_URL)
"""
from qdrant_client import AsyncQdrantClient
from app.config import settings


def make_qdrant_client() -> AsyncQdrantClient:
    if settings.qdrant_path:
        return AsyncQdrantClient(path=settings.qdrant_path)
    return AsyncQdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key or None,
        check_compatibility=False,
    )
