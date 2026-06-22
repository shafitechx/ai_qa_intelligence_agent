"""
Prompt version history (DB-backed).

The `qa_prompt_version` table is the timeline of every system prompt that has been
deployed. Exactly one row is `is_active`, and its text is mirrored to
`config/system_prompt.txt` (which the engine reads on every analysis).

- ensure_baseline: lazily captures the current live prompt as version 1 the first
  time the history is touched, so there is always an active version.
- create_version: deploy a new prompt — new row, activated, written to the live file.
- restore_version: re-activate an existing version and write it to the live file.
"""
import structlog
from datetime import datetime

log = structlog.get_logger()


async def _ensure_baseline(db) -> None:
    """If the table is empty, seed the current live prompt as version 1 (active)."""
    from sqlalchemy import select, func
    from app.db.models import QAPromptVersion

    count = (await db.execute(select(func.count()).select_from(QAPromptVersion))).scalar_one()
    if count:
        return
    from app.qa_engine.prompts import get_current_prompt
    db.add(QAPromptVersion(
        version_no=1,
        prompt_text=get_current_prompt(),
        note="Baseline — imported from the prompt that was live when versioning was enabled.",
        is_active=True,
        created_by="system",
    ))
    await db.commit()
    log.info("prompt_versions.baseline_seeded")


def _to_summary(v) -> dict:
    return {
        "id":         v.id,
        "version_no": v.version_no,
        "note":       v.note or "",
        "created_by": v.created_by or "",
        "created_at": v.created_at.isoformat() if v.created_at else None,
        "is_active":  v.is_active,
        "char_count": len(v.prompt_text or ""),
    }


async def list_versions() -> list[dict]:
    """All versions, newest first (summaries — no full text)."""
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import QAPromptVersion

    async with AsyncSessionLocal() as db:
        await _ensure_baseline(db)
        # Active version pinned to the top, then everything else newest-first.
        r = await db.execute(
            select(QAPromptVersion).order_by(
                QAPromptVersion.is_active.desc(),
                QAPromptVersion.version_no.desc(),
            )
        )
        return [_to_summary(v) for v in r.scalars().all()]


async def get_version(version_id: str):
    """Full version row (incl. prompt_text) or None."""
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import QAPromptVersion

    async with AsyncSessionLocal() as db:
        await _ensure_baseline(db)
        r = await db.execute(select(QAPromptVersion).where(QAPromptVersion.id == version_id))
        return r.scalar_one_or_none()


async def get_active_version_no() -> int | None:
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import QAPromptVersion

    async with AsyncSessionLocal() as db:
        await _ensure_baseline(db)
        r = await db.execute(select(QAPromptVersion).where(QAPromptVersion.is_active == True))  # noqa: E712
        v = r.scalar_one_or_none()
        return v.version_no if v else None


async def create_version(prompt_text: str, note: str, created_by: str) -> int:
    """Deploy a new prompt: new active row + write to the live file. Returns version_no."""
    from sqlalchemy import select, func
    from app.db.session import AsyncSessionLocal
    from app.db.models import QAPromptVersion

    text = (prompt_text or "").strip()
    if not text:
        raise ValueError("Prompt cannot be empty.")

    async with AsyncSessionLocal() as db:
        await _ensure_baseline(db)
        # Deactivate every existing version (small table — ORM iteration is fine)
        rows = (await db.execute(select(QAPromptVersion))).scalars().all()
        for row in rows:
            row.is_active = False
        next_no = ((await db.execute(select(func.max(QAPromptVersion.version_no)))).scalar_one() or 0) + 1
        db.add(QAPromptVersion(
            version_no=next_no,
            prompt_text=text,
            note=(note or "").strip(),
            is_active=True,
            created_by=created_by or "",
        ))
        await db.commit()

    # Mirror to the live file the engine reads
    from app.qa_engine.prompts import save_custom_prompt
    save_custom_prompt(text)
    log.info("prompt_versions.created", version_no=next_no, by=created_by)
    return next_no


async def deactivate_all_versions() -> None:
    """Mark every version inactive — used when resetting to the built-in default."""
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import QAPromptVersion

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(QAPromptVersion))).scalars().all()
        for row in rows:
            row.is_active = False
        await db.commit()


async def restore_version(version_id: str) -> dict | None:
    """Re-activate an existing version and write it to the live file."""
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import QAPromptVersion

    async with AsyncSessionLocal() as db:
        await _ensure_baseline(db)
        rows = (await db.execute(select(QAPromptVersion))).scalars().all()
        target = None
        for row in rows:
            row.is_active = (row.id == version_id)
            if row.id == version_id:
                target = row
        if target is None:
            return None
        await db.commit()
        result = _to_summary(target)
        text = target.prompt_text

    from app.qa_engine.prompts import save_custom_prompt
    save_custom_prompt(text)
    log.info("prompt_versions.restored", version_no=result["version_no"])
    return result
