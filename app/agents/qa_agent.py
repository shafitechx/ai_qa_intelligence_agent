import time
import structlog

from app.integrations.jira.utils import fetch_ticket, push_qa_report
from app.rag.retriever import RAGRetriever
from app.ai_context_builder.builder import AIContextBuilder
from app.qa_engine.engine import QAIntelligenceEngine

log = structlog.get_logger()

_retriever: RAGRetriever | None = None
_context_builder: AIContextBuilder | None = None
_qa_engine: QAIntelligenceEngine | None = None


def _get_retriever() -> RAGRetriever:
    global _retriever
    if _retriever is None:
        _retriever = RAGRetriever()
    return _retriever


def _get_context_builder() -> AIContextBuilder:
    global _context_builder
    if _context_builder is None:
        _context_builder = AIContextBuilder()
    return _context_builder


def _get_qa_engine() -> QAIntelligenceEngine:
    global _qa_engine
    if _qa_engine is None:
        _qa_engine = QAIntelligenceEngine()
    return _qa_engine


class QAIntelligenceAgent:

    async def analyze(self, ticket_id: str, post_to_jira: bool = False) -> dict:
        log.info("qa_agent.analyze.start", ticket=ticket_id)
        t0 = time.time()

        # Step 1 — Fetch Jira ticket
        ticket_data = await fetch_ticket(ticket_id)
        log.info("qa_agent.jira.fetched", ticket=ticket_id, status=ticket_data["status"])

        # Step 2 — RAG retrieval
        rag_context = await _get_retriever().retrieve(
            query=ticket_data["retrieval_query"],
            ticket=ticket_data,
        )
        log.info("qa_agent.rag.retrieved", ticket=ticket_id, chunks=len(rag_context))

        # Step 3 — Build unified AI context
        from app.qa_engine.engine import _active_provider
        ai_context = await _get_context_builder().build(
            ticket_data, rag_context, provider=_active_provider()
        )

        # Step 4 — Generate QA intelligence (ONE LLM call)
        result, usage = await _get_qa_engine().generate(ai_context)
        duration = round(time.time() - t0, 1)
        log.info(
            "qa_agent.analyze.complete",
            ticket=ticket_id,
            duration=duration,
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            cost_usd=usage["cost_usd"],
        )

        # Step 5 — Persist report to database
        await self._save_to_db(ticket_id, result, ticket_data, duration, usage)

        # Step 6 — Optionally post back to Jira
        if post_to_jira:
            parent = ticket_data.get("parent")
            comment_id = await push_qa_report(ticket_id, result, parent=parent)
            target = parent["id"] if parent else ticket_id
            log.info("qa_agent.comment.posted", ticket=ticket_id, posted_to=target, comment_id=comment_id)
            result["jira_comment_id"] = comment_id
            result["jira_comment_posted_to"] = target
            await self._mark_pushed(ticket_id, comment_id, target)

        result["_duration"] = duration
        return result

    async def _save_to_db(
        self, ticket_id: str, result: dict, ticket_data: dict, duration: float, usage: dict
    ) -> None:
        try:
            from app.db.session import AsyncSessionLocal
            from app.db.models import QAReport
            from app.qa_engine.formatter import format_qa_markdown

            parent = ticket_data.get("parent")
            async with AsyncSessionLocal() as db:
                report = QAReport(
                    ticket_id=ticket_id,
                    parent_ticket_id=parent["id"] if parent else None,
                    report_md=format_qa_markdown(ticket_id, ticket_data, result),
                    report_json=result,
                    provider=usage.get("provider", ""),
                    duration_seconds=duration,
                    input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"),
                    cost_usd=usage.get("cost_usd"),
                )
                db.add(report)
                await db.commit()
            log.info(
                "qa_agent.report.saved",
                ticket=ticket_id,
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
                cost_usd=usage.get("cost_usd"),
            )
        except Exception as exc:
            log.warning("qa_agent.report.db_save_failed", ticket=ticket_id, error=str(exc))

    async def _mark_pushed(self, ticket_id: str, comment_id: str, posted_to: str) -> None:
        try:
            from sqlalchemy import select
            from app.db.session import AsyncSessionLocal
            from app.db.models import QAReport

            async with AsyncSessionLocal() as db:
                r = await db.execute(
                    select(QAReport)
                    .where(QAReport.ticket_id == ticket_id)
                    .order_by(QAReport.created_at.desc())
                    .limit(1)
                )
                report = r.scalar_one_or_none()
                if report:
                    report.jira_pushed = True
                    report.jira_comment_id = comment_id
                    report.jira_posted_to = posted_to
                    await db.commit()
        except Exception as exc:
            log.warning("qa_agent.mark_pushed_failed", ticket=ticket_id, error=str(exc))
