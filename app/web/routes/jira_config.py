import time
from pathlib import Path

import structlog
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.web.flash import set_flash
from app.web.templates_config import render

log = structlog.get_logger()
router = APIRouter()


@router.get("/analyze", response_class=HTMLResponse)
async def analyze_page(request: Request) -> HTMLResponse:
    return await render(request, "jira/analyze.html", {"result": None})


@router.post("/analyze")
async def run_analysis(
    request: Request,
    ticket_id: str = Form(...),
    post_to_jira: str = Form("off"),
) -> HTMLResponse:
    ticket_id = ticket_id.strip().upper()
    import re
    match = re.search(r"([A-Z][A-Z0-9]+-\d+)", ticket_id)
    if not match:
        resp = RedirectResponse("/jira/analyze", status_code=302)
        set_flash(resp, f"Invalid ticket ID format: {ticket_id}", "error")
        return resp

    ticket_id = match.group(1)
    push = post_to_jira == "on"

    t0 = time.time()
    error: str | None = None
    result: dict | None = None

    try:
        from app.agents.qa_agent import QAIntelligenceAgent
        agent = QAIntelligenceAgent()
        result = await agent.analyze(ticket_id, post_to_jira=push)
        result["_duration"] = round(time.time() - t0, 1)
        result["_ticket_id"] = ticket_id
        result["_pushed"] = push
    except Exception as exc:
        error = str(exc)
        log.error("jira_config.analyze.failed", ticket=ticket_id, error=error)

    if error:
        return await render(request, "jira/analyze.html", {
            "result": None,
            "error": error,
            "last_ticket": ticket_id,
        })

    # Warn if the report was generated but failed to persist to the database.
    db_warning = None
    if result is not None and result.get("_db_saved") is False:
        db_warning = (
            "Report generated but NOT saved to the database — it will not appear "
            f"in QA Reports. Error: {result.get('_db_error', 'unknown')}"
        )

    return await render(request, "jira/analyze.html", {
        "result": result,
        "last_ticket": ticket_id,
        "db_warning": db_warning,
    })


@router.get("/webhooks", response_class=HTMLResponse)
async def webhooks_page(request: Request) -> HTMLResponse:
    events: list[dict] = []

    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import WebhookEvent

        async with AsyncSessionLocal() as db:
            r = await db.execute(
                select(WebhookEvent).order_by(WebhookEvent.created_at.desc()).limit(50)
            )
            events = [_event_to_dict(row) for row in r.scalars().all()]
    except Exception:
        pass

    from app.config import settings
    webhook_url_hint = f"{settings.jira_url.rstrip('/')}/... → POST {request.base_url}webhooks/jira"

    return await render(request, "jira/webhooks.html", {
        "events": events,
        "trigger_statuses": settings.jira_trigger_statuses,
        "webhook_secret_set": bool(settings.jira_webhook_secret),
        "webhook_url_hint": webhook_url_hint,
        "base_url": str(request.base_url).rstrip("/"),
    })


@router.post("/webhooks/config")
async def save_webhook_config(
    request: Request,
    trigger_statuses: str = Form(...),
    webhook_secret: str = Form(""),
) -> RedirectResponse:
    from dotenv import set_key
    env_file = Path(".env")
    env_file.touch(exist_ok=True)
    set_key(str(env_file), "JIRA_TRIGGER_STATUSES", trigger_statuses)
    if webhook_secret:
        set_key(str(env_file), "JIRA_WEBHOOK_SECRET", webhook_secret)

    resp = RedirectResponse("/jira/webhooks", status_code=302)
    set_flash(resp, "Webhook configuration saved. Restart to apply.", "success")
    return resp


def _event_to_dict(row) -> dict:
    return {
        "id": row.id,
        "ticket_id": row.ticket_id,
        "event_type": row.event_type,
        "ticket_status": row.ticket_status,
        "processed": row.processed,
        "processing_error": row.processing_error,
        "created_at": row.created_at,
    }
