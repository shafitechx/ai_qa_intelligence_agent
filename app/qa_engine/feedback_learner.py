"""
Builds good/bad example sets from QA review decisions for prompt injection.

Reads the QATestReview table (the v1.0 review workflow):
  - status == "approved"  → "good" examples the LLM should follow
  - status == "rejected"  → "bad"  examples the LLM should avoid

On every analysis run the most-frequent approved/rejected test texts are injected
into the user prompt so the LLM learns from review decisions — no extra LLM calls,
no manual prompt editing.

(Replaces the old thumbs-up/down `qa_test_feedback` source, which the review
workflow superseded in Phase A.)
"""
import structlog

log = structlog.get_logger()

_GOOD_LIMIT = 6
_BAD_LIMIT  = 6


async def get_feedback_examples() -> dict[str, list[str]]:
    """
    Return {"good": [...], "bad": [...]}.
    Most-frequent distinct approved / rejected test texts, ranked by count.
    Returns empty lists silently if no reviews exist or DB is unavailable.
    """
    try:
        from sqlalchemy import select, func
        from app.db.session import AsyncSessionLocal
        from app.db.models import QATestReview

        async with AsyncSessionLocal() as db:
            r_good = await db.execute(
                select(QATestReview.test_text, func.count().label("cnt"))
                .where(QATestReview.status == "approved")
                .where(QATestReview.test_text != "")
                .group_by(QATestReview.test_text)
                .order_by(func.count().desc())
                .limit(_GOOD_LIMIT)
            )
            good = [row.test_text for row in r_good.all()]

            r_bad = await db.execute(
                select(QATestReview.test_text, func.count().label("cnt"))
                .where(QATestReview.status == "rejected")
                .where(QATestReview.test_text != "")
                .group_by(QATestReview.test_text)
                .order_by(func.count().desc())
                .limit(_BAD_LIMIT)
            )
            bad = [row.test_text for row in r_bad.all()]

        log.debug("feedback_learner.loaded", good=len(good), bad=len(bad))
        return {"good": good, "bad": bad}

    except Exception as exc:
        log.warning("feedback_learner.error", error=str(exc))
        return {"good": [], "bad": []}


async def get_feedback_stats() -> dict:
    """
    Aggregate stats for the Settings UI.
    {"total_approved", "total_rejected", "total_rated", "top_good", "top_bad", "active"}
    """
    try:
        from sqlalchemy import select, func
        from app.db.session import AsyncSessionLocal
        from app.db.models import QATestReview

        async with AsyncSessionLocal() as db:
            total_approved = (await db.execute(
                select(func.count()).where(QATestReview.status == "approved")
            )).scalar_one()

            total_rejected = (await db.execute(
                select(func.count()).where(QATestReview.status == "rejected")
            )).scalar_one()

            r_good = await db.execute(
                select(QATestReview.test_text, func.count().label("cnt"))
                .where(QATestReview.status == "approved")
                .where(QATestReview.test_text != "")
                .group_by(QATestReview.test_text)
                .order_by(func.count().desc())
                .limit(5)
            )
            top_good = [{"text": r.test_text, "count": r.cnt} for r in r_good.all()]

            r_bad = await db.execute(
                select(QATestReview.test_text, func.count().label("cnt"))
                .where(QATestReview.status == "rejected")
                .where(QATestReview.test_text != "")
                .group_by(QATestReview.test_text)
                .order_by(func.count().desc())
                .limit(5)
            )
            top_bad = [{"text": r.test_text, "count": r.cnt} for r in r_bad.all()]

        return {
            "total_approved": total_approved,
            "total_rejected": total_rejected,
            "total_rated":    total_approved + total_rejected,
            "top_good":       top_good,
            "top_bad":        top_bad,
            "active":         (total_approved + total_rejected) > 0,
        }

    except Exception as exc:
        log.warning("feedback_learner.stats_error", error=str(exc))
        return {
            "total_approved": 0, "total_rejected": 0, "total_rated": 0,
            "top_good": [], "top_bad": [], "active": False,
        }
