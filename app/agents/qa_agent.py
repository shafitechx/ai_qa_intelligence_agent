"""
QA Intelligence Agent — orchestrates multi-source RAG retrieval and Claude reasoning.

Token efficiency:
  - fetch_ticket()     → Jira REST, no Claude
  - RAGRetriever       → fastembed + Qdrant search, no Claude
  - AIContextBuilder   → pure Python assembly, no Claude
  - QAIntelligenceEngine.generate() → ONE Claude call per ticket
  - push_qa_report()   → Jira REST post, no Claude

Heavy objects (RAGRetriever, AIContextBuilder, QAIntelligenceEngine) are
created once at class level and reused across requests.
"""
import structlog

from app.integrations.jira.utils import fetch_ticket, push_qa_report
from app.rag.retriever import RAGRetriever
from app.ai_context_builder.builder import AIContextBuilder
from app.qa_engine.engine import QAIntelligenceEngine

log = structlog.get_logger()

# ── Module-level singletons — instantiated once, reused across all requests ───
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


# ── Agent ─────────────────────────────────────────────────────────────────────

class QAIntelligenceAgent:

    async def analyze(self, ticket_id: str, post_to_jira: bool = False) -> dict:
        log.info("qa_agent.analyze.start", ticket=ticket_id)

        # Step 1 — Fetch Jira ticket via REST utility (no Claude token)
        ticket_data = await fetch_ticket(ticket_id)
        log.info("qa_agent.jira.fetched", ticket=ticket_id, status=ticket_data["status"])

        # Step 2 — RAG: retrieve relevant organizational knowledge (no Claude token)
        rag_context = await _get_retriever().retrieve(
            query=ticket_data["retrieval_query"],
            ticket=ticket_data,
        )
        log.info("qa_agent.rag.retrieved", ticket=ticket_id, chunks=len(rag_context))

        # Step 3 — Build unified AI context (no Claude token)
        ai_context = await _get_context_builder().build(ticket_data, rag_context)

        # Step 4 — Generate QA intelligence (ONE Claude call)
        result = await _get_qa_engine().generate(ai_context)
        log.info("qa_agent.analyze.complete", ticket=ticket_id)

        # Step 5 — Optionally post back to Jira (no Claude token)
        # Posts to parent ticket if one exists, with a child reference link prepended
        if post_to_jira:
            parent = ticket_data.get("parent")
            comment_id = await push_qa_report(ticket_id, result, parent=parent)
            target = parent["id"] if parent else ticket_id
            log.info("qa_agent.comment.posted", ticket=ticket_id, posted_to=target, comment_id=comment_id)
            result["jira_comment_id"] = comment_id
            result["jira_comment_posted_to"] = target

        return result
