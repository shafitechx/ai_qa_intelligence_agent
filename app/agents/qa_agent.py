import time
import structlog

from app.integrations.jira.utils import fetch_ticket, push_qa_report
from app.rag.retriever import RAGRetriever
from app.ai_context_builder.builder import AIContextBuilder
from app.qa_engine.engine import QAIntelligenceEngine

log = structlog.get_logger()

# Jira issue type names that count as a User Story (post target)
_STORY_TYPES  = {"story", "user story"}
# Jira issue type names that are Epics (never post here)
_EPIC_TYPES   = {"epic"}


def _resolve_post_target(ticket_id: str, issue_type: str, parent: dict | None) -> str | None:
    """
    Return the Jira ticket ID that should receive the QA comment, or None to skip.

    Rule: QA coverage always lands on a User Story — never on an Epic or sub-task.
      - US ticket               → post to itself
      - Sub-task, US parent     → post to parent US
      - Sub-task, Epic parent   → skip (no US to target)
      - Epic ticket             → skip
      - Unknown type            → post to itself (safe fallback)
    """
    norm_type   = (issue_type or "").strip().lower()
    parent_type = (parent or {}).get("type", "").strip().lower()

    if norm_type in _EPIC_TYPES:
        log.info("qa_agent.post_target.skipped", ticket=ticket_id, reason="ticket_is_epic")
        return None

    if norm_type in _STORY_TYPES:
        return ticket_id

    # Sub-task (or any child issue type)
    if parent_type in _STORY_TYPES:
        return parent["id"]

    if parent_type in _EPIC_TYPES:
        log.info("qa_agent.post_target.skipped", ticket=ticket_id, reason="subtask_parent_is_epic")
        return None

    # Unknown type with no parent — post to itself
    return ticket_id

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

        # Step 3 — Build unified AI context (larger budgets for big-window providers)
        from app.qa_engine.llm_providers import get_active_provider
        _provider = await get_active_provider()
        _large_ctx = bool(_provider and _provider.provider_type == "anthropic")
        ai_context = await _get_context_builder().build(ticket_data, rag_context, large_context=_large_ctx)

        # Step 3.1 — Parse AC and Unleash flags from ticket description
        from app.integrations.jira.ac_parser import parse_ticket_description
        parsed = parse_ticket_description(ticket_data.get("description", ""))
        ai_context["parsed_acceptance_criteria"] = parsed["acceptance_criteria"]
        ai_context["unleash_flags"] = parsed["unleash_flags"]
        if parsed["acceptance_criteria"] or parsed["unleash_flags"]:
            log.info(
                "qa_agent.ac_parser",
                ticket=ticket_id,
                acs=len(parsed["acceptance_criteria"]),
                flags=parsed["unleash_flags"],
            )

        # Step 3.5 — Inject feedback learnings from past ratings
        from app.qa_engine.feedback_learner import get_feedback_examples
        feedback = await get_feedback_examples()
        ai_context["feedback_good_examples"] = feedback["good"]
        ai_context["feedback_bad_examples"]  = feedback["bad"]
        if feedback["good"] or feedback["bad"]:
            log.info(
                "qa_agent.feedback.injected",
                ticket=ticket_id,
                good=len(feedback["good"]),
                bad=len(feedback["bad"]),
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
        await self._save_to_db(ticket_id, result, ticket_data, duration, usage, ai_context)

        # Step 6 — Optionally post back to Jira
        if post_to_jira:
            target = _resolve_post_target(
                ticket_id,
                ticket_data.get("issue_type", ""),
                ticket_data.get("parent"),
            )
            if target is None:
                log.info("qa_agent.comment.skipped", ticket=ticket_id,
                         issue_type=ticket_data.get("issue_type"))
                result["jira_comment_posted_to"] = None
            else:
                comment_id = await push_qa_report(ticket_id, result, target_id=target)
                log.info("qa_agent.comment.posted", ticket=ticket_id, posted_to=target, comment_id=comment_id)
                result["jira_comment_id"] = comment_id
                result["jira_comment_posted_to"] = target
                await self._mark_pushed(ticket_id, comment_id, target)

        result["_duration"] = duration
        return result

    async def _save_to_db(
        self, ticket_id: str, result: dict, ticket_data: dict,
        duration: float, usage: dict, ai_context: dict | None = None,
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
                    ticket_title=ticket_data.get("title", ""),
                    report_md=format_qa_markdown(ticket_id, ticket_data, result),
                    report_json=result,
                    acceptance_criteria_parsed=(ai_context or {}).get("parsed_acceptance_criteria"),
                    unleash_flags=(ai_context or {}).get("unleash_flags") or [],
                    provider=usage.get("provider", ""),
                    duration_seconds=duration,
                    input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"),
                    cost_usd=usage.get("cost_usd"),
                )
                db.add(report)
                await db.commit()
            result["_db_saved"] = True
            log.info(
                "qa_agent.report.saved",
                ticket=ticket_id,
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
                cost_usd=usage.get("cost_usd"),
            )
        except Exception as exc:
            # Do NOT swallow silently — the report exists but was never persisted.
            # Surface it on the result so the UI can warn the user.
            result["_db_saved"] = False
            result["_db_error"] = str(exc)
            log.error("qa_agent.report.db_save_failed", ticket=ticket_id, error=str(exc))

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
