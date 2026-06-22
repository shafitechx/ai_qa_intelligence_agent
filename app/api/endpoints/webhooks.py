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
    body = await request.body()

    if settings.jira_webhook_secret:
        _verify_signature(body, x_hub_signature)

    payload = await request.json()
    event = payload.get("webhookEvent", "")
    issue = payload.get("issue", {})
    status = issue.get("fields", {}).get("status", {}).get("name", "")
    ticket_id = issue.get("key", "")

    # Log every incoming event to the database
    background_tasks.add_task(_log_event, ticket_id, event, status, payload)

    if event == "jira:issue_updated" and status in settings.trigger_statuses:
        log.info("jira_webhook.triggered", ticket=ticket_id, status=status)
        background_tasks.add_task(_process_ticket, ticket_id)

    return {"received": "ok"}


async def _log_event(ticket_id: str, event_type: str, status: str, payload: dict) -> None:
    try:
        from app.db.session import AsyncSessionLocal
        from app.db.models import WebhookEvent

        async with AsyncSessionLocal() as db:
            ev = WebhookEvent(
                ticket_id=ticket_id or "unknown",
                event_type=event_type,
                ticket_status=status,
                payload=payload,
            )
            db.add(ev)
            await db.commit()
    except Exception as exc:
        log.warning("webhook.log_event_failed", error=str(exc))


async def _process_ticket(ticket_id: str) -> None:
    from app.agents.qa_agent import QAIntelligenceAgent

    log.info("webhook.processing", ticket=ticket_id)
    try:
        agent = QAIntelligenceAgent()
        # Generate + save only — no auto-post to Jira. A human reviews the test
        # cases and pushes approved ones to QMetry from the report page.
        await agent.analyze(ticket_id, post_to_jira=False)
        log.info("webhook.generated", ticket=ticket_id)
        await _mark_processed(ticket_id)
    except Exception as exc:
        log.error("webhook.process_failed", ticket=ticket_id, error=str(exc))
        await _mark_processed(ticket_id, error=str(exc))


async def _mark_processed(ticket_id: str, error: str | None = None) -> None:
    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import WebhookEvent

        async with AsyncSessionLocal() as db:
            r = await db.execute(
                select(WebhookEvent)
                .where(WebhookEvent.ticket_id == ticket_id, WebhookEvent.processed == False)
                .order_by(WebhookEvent.created_at.desc())
                .limit(1)
            )
            ev = r.scalar_one_or_none()
            if ev:
                ev.processed = True
                ev.processing_error = error
                await db.commit()
    except Exception as exc:
        log.warning("webhook.mark_processed_failed", error=str(exc))


def _verify_signature(body: bytes, signature: str | None) -> None:
    if not signature:
        raise HTTPException(status_code=401, detail="Missing signature")
    expected = "sha256=" + hmac.new(
        settings.jira_webhook_secret.encode(), body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Invalid signature")
