import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.db.models import Base

log = structlog.get_logger()

engine = create_async_engine(settings.postgres_url, echo=False, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


async def init_db() -> None:
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # Add new columns to existing tables without losing data
            for stmt in [
                "ALTER TABLE qa_reports ADD COLUMN IF NOT EXISTS input_tokens INTEGER",
                "ALTER TABLE qa_reports ADD COLUMN IF NOT EXISTS output_tokens INTEGER",
                "ALTER TABLE qa_reports ADD COLUMN IF NOT EXISTS cost_usd DOUBLE PRECISION",
                "ALTER TABLE qa_reports ADD COLUMN IF NOT EXISTS acceptance_criteria_parsed JSON",
                "ALTER TABLE qa_reports ADD COLUMN IF NOT EXISTS unleash_flags JSON",
                "ALTER TABLE qa_reports ADD COLUMN IF NOT EXISTS ticket_title VARCHAR(500)",
                "ALTER TABLE qa_reports ADD COLUMN IF NOT EXISTS qmetry_folder_id INTEGER",
                "ALTER TABLE qa_reports ADD COLUMN IF NOT EXISTS qmetry_folder_name VARCHAR(400)",
            ]:
                await conn.execute(__import__("sqlalchemy").text(stmt))
        log.info("db.initialized")
    except Exception as exc:
        log.warning("db.init_failed", error=str(exc))
