import hashlib
import hmac

import structlog
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request

from app.config import settings

log = structlog.get_logger()
router = APIRouter()


@router.post("/jira")
async def jira_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature: str | None = Header(default=None),
) -> dict[str, str]:
    """Phase 0.2: Receive Jira status-change webhooks and trigger QA generation."""
    body = await request.body()

    if settings.jira_webhook_secret:
        _verify_signature(body, x_hub_signature)

    payload = await request.json()
    event = payload.get("webhookEvent", "")
    issue = payload.get("issue", {})
    status = issue.get("fields", {}).get("status", {}).get("name", "")
    ticket_id = issue.get("key", "")

    if event == "jira:issue_updated" and status in settings.trigger_statuses:
        log.info("jira_webhook.triggered", ticket=ticket_id, status=status)
        # Phase 0.2: enqueue background QA generation task
        background_tasks.add_task(_process_ticket, ticket_id)

    return {"received": "ok"}


async def _process_ticket(ticket_id: str) -> None:
    """Background task: run QA analysis and post result back to Jira. No extra Claude tokens."""
    from app.agents.qa_agent import QAIntelligenceAgent

    log.info("webhook.processing", ticket=ticket_id)
    agent = QAIntelligenceAgent()
    # post_to_jira=True — push_qa_report() handles the Jira comment, no Claude involved
    await agent.analyze(ticket_id, post_to_jira=True)
    log.info("webhook.posted", ticket=ticket_id)


def _verify_signature(body: bytes, signature: str | None) -> None:
    if not signature:
        raise HTTPException(status_code=401, detail="Missing signature")
    expected = "sha256=" + hmac.new(
        settings.jira_webhook_secret.encode(), body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Invalid signature")
