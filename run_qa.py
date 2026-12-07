#!/usr/bin/env python
"""
AI QA Intelligence Agent — CLI Runner

Usage:
  python run_qa.py BT-8759
  python run_qa.py BLT-0001
  python run_qa.py NLTS-001
  python run_qa.py "#QA ticket: BT-8759"
  python run_qa.py "ticket: NLTS-001"

  Works with any Jira project key format (BT-, BLT-, NLTS-, AIP-, etc.)

What it does:
  1. Fetches the Jira ticket + parent hierarchy
  2. Searches GitHub code + Confluence docs for related context (local RAG)
  3. Builds structured AI context (pure Python — no Claude token)
  4. Calls Claude ONCE to generate QA test coverage
  5. Saves report to docs/qa_reports/{ticket_id}_qa_coverage.md
  6. Posts report to Jira — to parent ticket if sub-task, with child reference link
"""
import re
import sys
import io
import asyncio
import time
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

# Force UTF-8 output on Windows so checkmark/warning symbols render correctly
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


# ── Helpers ───────────────────────────────────────────────────────────────────

def parse_ticket_id(raw: str) -> str:
    """Extract ticket ID from any format: 'BT-8759', '#QA ticket: BT-8759', etc."""
    match = re.search(r'([A-Z][A-Z0-9]+-\d+)', raw.upper())
    if not match:
        _die(f"Could not parse a ticket ID from: {raw!r}\nExpected format: BT-8759")
    return match.group(1)


def _check_llm_key() -> None:
    from app.config import settings
    if settings.groq_api_key:
        return
    if settings.anthropic_api_key and "placeholder" not in settings.anthropic_api_key.lower():
        return
    _die(
        "No LLM API key configured in .env\n"
        "  Option 1 (free): GROQ_API_KEY=gsk_...   → console.groq.com\n"
        "  Option 2:        ANTHROPIC_API_KEY=sk-ant-...  → console.anthropic.com"
    )


def _step(n: int, total: int, msg: str) -> None:
    print(f"\n[{n}/{total}] {msg}")


def _ok(msg: str) -> None:
    print(f"      ✓  {msg}")


def _warn(msg: str) -> None:
    print(f"      ⚠  {msg}")


def _die(msg: str) -> None:
    print(f"\nERROR: {msg}\n")
    sys.exit(1)


# ── Pipeline ──────────────────────────────────────────────────────────────────

async def run(ticket_id: str, post: bool = False) -> None:
    from app.config import settings
    from app.integrations.jira.utils import fetch_ticket, push_qa_report
    from app.rag.retriever import RAGRetriever
    from app.ai_context_builder.builder import AIContextBuilder
    from app.qa_engine.engine import QAIntelligenceEngine
    from app.qa_engine.formatter import format_qa_markdown

    STEPS = 5
    t0 = time.time()

    print()
    print("=" * 60)
    print("  AI QA Intelligence Agent")
    print("=" * 60)
    print(f"  Ticket : {ticket_id}")
    print("=" * 60)

    # ── 1. Fetch Jira ticket ──────────────────────────────────────
    _step(1, STEPS, "Fetching Jira ticket...")
    ticket = await fetch_ticket(ticket_id)
    parent = ticket.get("parent")

    _ok(f"{ticket.get('title', '')[:65]}")
    _ok(f"Type: {ticket.get('issue_type')}  |  Status: {ticket.get('status')}")
    if parent:
        _ok(f"Parent: {parent['id']} — {parent.get('summary', '')[:50]}")
    if ticket.get("labels"):
        _ok(f"Labels: {', '.join(ticket['labels'])}")

    # ── 2. RAG: search GitHub + Confluence ───────────────────────
    _step(2, STEPS, "Searching GitHub + Confluence for related context...")
    rag_chunks: list[dict] = []
    try:
        retriever = RAGRetriever()
        rag_chunks = await retriever.retrieve(ticket["retrieval_query"], ticket)
        if rag_chunks:
            source_counts: dict[str, int] = {}
            for c in rag_chunks:
                source_counts[c["source"]] = source_counts.get(c["source"], 0) + 1
            summary = "  |  ".join(f"{k}: {v}" for k, v in source_counts.items())
            _ok(f"{len(rag_chunks)} chunks retrieved  ({summary})")
        else:
            _warn("No RAG results — Qdrant collections may not be indexed yet")
            _warn("Proceeding with ticket data only (run scripts/index_github.py to index)")
    except Exception as exc:
        _warn(f"RAG unavailable ({type(exc).__name__}: {exc})")
        _warn("Proceeding with ticket data only")

    # ── 3. Build AI context ───────────────────────────────────────
    _step(3, STEPS, "Building AI context...")
    from app.qa_engine.llm_providers import get_active_provider
    provider = await get_active_provider()
    large_ctx = bool(provider and provider.provider_type == "anthropic")
    context = await AIContextBuilder().build(ticket, rag_chunks, large_context=large_ctx)
    business = sum(1 for c in rag_chunks if c["source"] == "confluence_docs")
    technical = sum(1 for c in rag_chunks if c["source"] in ("github_backend", "github_frontend"))
    _ok(f"Context assembled  ({business} Confluence  |  {technical} GitHub  |  ticket fields)")

    # ── 4. Generate QA coverage — ONE LLM call ───────────────────
    _step(4, STEPS, "Generating QA coverage (1 LLM call)...")
    _check_llm_key()
    result, usage = await QAIntelligenceEngine().generate(context)

    fe = result.get("frontend") or {}
    be = result.get("backend") or {}
    fc = len(fe.get("positive", [])) + len(fe.get("negative", [])) + len(fe.get("edge_cases", []))
    bc = len(be.get("positive", [])) + len(be.get("negative", [])) + len(be.get("edge_cases", []))
    rc = len(result.get("risk_areas", []))
    gc = len(result.get("coverage_gaps", []))
    _ok(f"Report generated  —  {fc} frontend  |  {bc} backend  |  {rc} risks  |  {gc} gaps")
    if usage.get("provider"):
        _ok(f"Provider: {usage['provider']} ({usage.get('model', '')})  |  "
            f"tokens in/out: {usage.get('input_tokens', 0)}/{usage.get('output_tokens', 0)}")

    # ── 5. Save report (+ optional Jira post) ─────────────────────
    _step(5, STEPS, "Saving report...")

    report_path = Path("docs/qa_reports") / f"{ticket_id}_qa_coverage.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        format_qa_markdown(ticket_id, ticket, result),
        encoding="utf-8",
    )
    _ok(f"Saved  ->  {report_path}")

    if post:
        target = parent["id"] if parent else ticket_id
        comment_id = await push_qa_report(ticket_id, result, target_id=target)
        _ok(f"Posted to Jira  ->  {target}  (comment: {comment_id})")
        if parent:
            _ok(f"Child reference: {ticket_id} -> parent {target}")
    else:
        _ok("Skipped Jira post  (add --post to publish the comment)")

    elapsed = time.time() - t0
    print()
    print("=" * 60)
    print(f"  Done in {elapsed:.1f}s")
    print("=" * 60)
    print()


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)

    args = [a for a in sys.argv[1:] if a != "--post"]
    post = "--post" in sys.argv[1:]
    if not args:
        print(__doc__)
        sys.exit(0)
    raw = " ".join(args)
    asyncio.run(run(parse_ticket_id(raw), post=post))
