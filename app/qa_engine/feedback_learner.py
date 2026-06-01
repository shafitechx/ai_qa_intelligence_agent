"""
Queries QATestFeedback to build good/bad example sets for prompt injection.

On every analysis run, the top-voted and top-downvoted test cases are fetched
and injected into the user prompt so the LLM learns from team feedback without
any extra LLM calls or manual prompt editing.
"""
import structlog

log = structlog.get_logger()

_GOOD_LIMIT = 6
_BAD_LIMIT  = 6


async def get_feedback_examples() -> dict[str, list[str]]:
    """
    Return {"good": [...], "bad": [...]}.
    Most-frequently-upvoted / downvoted distinct test texts, ranked by count.
    Returns empty lists silently if no feedback exists or DB is unavailable.
    """
    try:
        from sqlalchemy import select, func
        from app.db.session import AsyncSessionLocal
        from app.db.models import QATestFeedback

        async with AsyncSessionLocal() as db:
            r_up = await db.execute(
                select(QATestFeedback.test_text, func.count().label("cnt"))
                .where(QATestFeedback.rating == "up")
                .where(QATestFeedback.test_text != "")
                .group_by(QATestFeedback.test_text)
                .order_by(func.count().desc())
                .limit(_GOOD_LIMIT)
            )
            good = [row.test_text for row in r_up.all()]

            r_down = await db.execute(
                select(QATestFeedback.test_text, func.count().label("cnt"))
                .where(QATestFeedback.rating == "down")
                .where(QATestFeedback.test_text != "")
                .group_by(QATestFeedback.test_text)
                .order_by(func.count().desc())
                .limit(_BAD_LIMIT)
            )
            bad = [row.test_text for row in r_down.all()]

        log.debug("feedback_learner.loaded", good=len(good), bad=len(bad))
        return {"good": good, "bad": bad}

    except Exception as exc:
        log.warning("feedback_learner.error", error=str(exc))
        return {"good": [], "bad": []}


async def get_feedback_stats() -> dict:
    """
    Return aggregate stats for the Settings UI.
    {"total_up", "total_down", "total_rated", "top_good": [...], "top_bad": [...]}
    """
    try:
        from sqlalchemy import select, func
        from app.db.session import AsyncSessionLocal
        from app.db.models import QATestFeedback

        async with AsyncSessionLocal() as db:
            total_up = (await db.execute(
                select(func.count()).where(QATestFeedback.rating == "up")
            )).scalar_one()

            total_down = (await db.execute(
                select(func.count()).where(QATestFeedback.rating == "down")
            )).scalar_one()

            r_good = await db.execute(
                select(QATestFeedback.test_text, func.count().label("cnt"))
                .where(QATestFeedback.rating == "up")
                .where(QATestFeedback.test_text != "")
                .group_by(QATestFeedback.test_text)
                .order_by(func.count().desc())
                .limit(5)
            )
            top_good = [{"text": r.test_text, "count": r.cnt} for r in r_good.all()]

            r_bad = await db.execute(
                select(QATestFeedback.test_text, func.count().label("cnt"))
                .where(QATestFeedback.rating == "down")
                .where(QATestFeedback.test_text != "")
                .group_by(QATestFeedback.test_text)
                .order_by(func.count().desc())
                .limit(5)
            )
            top_bad = [{"text": r.test_text, "count": r.cnt} for r in r_bad.all()]

        return {
            "total_up":    total_up,
            "total_down":  total_down,
            "total_rated": total_up + total_down,
            "top_good":    top_good,
            "top_bad":     top_bad,
            "active":      (total_up + total_down) > 0,
        }

    except Exception as exc:
        log.warning("feedback_learner.stats_error", error=str(exc))
        return {
            "total_up": 0, "total_down": 0, "total_rated": 0,
            "top_good": [], "top_bad": [], "active": False,
        }
