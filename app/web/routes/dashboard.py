from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.web.templates_config import render

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    stats = {"total_reports": 0, "reports_today": 0, "jira_pushed": 0, "webhook_events": 0}
    recent_reports: list[dict] = []

    try:
        from sqlalchemy import func, select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QAReport, WebhookEvent

        async with AsyncSessionLocal() as db:
            r = await db.execute(select(func.count()).select_from(QAReport))
            stats["total_reports"] = r.scalar() or 0

            today_start = datetime.combine(date.today(), datetime.min.time())
            r = await db.execute(
                select(func.count()).select_from(QAReport).where(QAReport.created_at >= today_start)
            )
            stats["reports_today"] = r.scalar() or 0

            r = await db.execute(
                select(func.count()).select_from(QAReport).where(QAReport.jira_pushed == True)
            )
            stats["jira_pushed"] = r.scalar() or 0

            r = await db.execute(select(func.count()).select_from(WebhookEvent))
            stats["webhook_events"] = r.scalar() or 0

            r = await db.execute(
                select(QAReport).order_by(QAReport.created_at.desc()).limit(8)
            )
            rows = r.scalars().all()
            recent_reports = [_report_to_dict(row) for row in rows]
    except Exception:
        pass

    if not recent_reports:
        recent_reports = _scan_md_files()

    return await render(request, "dashboard/index.html", {
        "stats": stats,
        "recent_reports": recent_reports,
    })


def _report_to_dict(row) -> dict:
    return {
        "id": row.id,
        "ticket_id": row.ticket_id,
        "parent_ticket_id": row.parent_ticket_id,
        "provider": row.provider,
        "jira_pushed": row.jira_pushed,
        "created_at": row.created_at,
        "duration_seconds": row.duration_seconds,
    }


def _scan_md_files() -> list[dict]:
    reports_dir = Path("docs/qa_reports")
    if not reports_dir.exists():
        return []
    files = sorted(reports_dir.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    result = []
    for f in files[:8]:
        tid = f.stem.replace("_qa_coverage", "")
        result.append({
            "id": tid,
            "ticket_id": tid,
            "parent_ticket_id": None,
            "provider": "—",
            "jira_pushed": False,
            "created_at": datetime.fromtimestamp(f.stat().st_mtime),
            "duration_seconds": None,
        })
    return result
