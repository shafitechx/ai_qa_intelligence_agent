from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.web.flash import set_flash
from app.web.templates_config import render

router = APIRouter()


@router.get("", response_class=HTMLResponse)
async def tickets_list(request: Request, q: str = "") -> HTMLResponse:
    reports: list[dict] = []

    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QAReport

        async with AsyncSessionLocal() as db:
            stmt = select(QAReport).order_by(QAReport.created_at.desc())
            if q:
                stmt = stmt.where(QAReport.ticket_id.ilike(f"%{q}%"))
            r = await db.execute(stmt)
            rows = r.scalars().all()
            reports = [_report_to_dict(row) for row in rows]
    except Exception:
        pass

    if not reports:
        reports = _scan_md_files(q)

    return await render(request, "tickets/list.html", {"reports": reports, "q": q})


@router.get("/{report_id}", response_class=HTMLResponse)
async def ticket_detail(request: Request, report_id: str) -> HTMLResponse:
    report: dict | None = None

    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QAReport

        async with AsyncSessionLocal() as db:
            r = await db.execute(select(QAReport).where(QAReport.id == report_id))
            row = r.scalar_one_or_none()
            if row:
                report = _report_to_dict(row, include_md=True)
    except Exception:
        pass

    # Fallback: treat report_id as a ticket_id and load the .md file
    if not report:
        md_path = Path("docs/qa_reports") / f"{report_id}_qa_coverage.md"
        if md_path.exists():
            report = {
                "id":               report_id,
                "ticket_id":        report_id,
                "parent_ticket_id": None,
                "provider":         "—",
                "jira_pushed":      False,
                "created_at":       datetime.fromtimestamp(md_path.stat().st_mtime),
                "duration_seconds": None,
                "input_tokens":     None,
                "output_tokens":    None,
                "cost_usd":         None,
                "report_md":        md_path.read_text(encoding="utf-8"),
            }

    if not report:
        return RedirectResponse("/tickets", status_code=302)

    return await render(request, "tickets/detail.html", {"report": report})


def _report_to_dict(row, include_md: bool = False) -> dict:
    d = {
        "id":               row.id,
        "ticket_id":        row.ticket_id,
        "parent_ticket_id": row.parent_ticket_id,
        "provider":         row.provider,
        "jira_pushed":      row.jira_pushed,
        "jira_posted_to":   row.jira_posted_to,
        "created_at":       row.created_at,
        "duration_seconds": row.duration_seconds,
        "input_tokens":     row.input_tokens,
        "output_tokens":    row.output_tokens,
        "cost_usd":         row.cost_usd,
    }
    if include_md:
        d["report_md"] = row.report_md or ""
    return d


def _scan_md_files(q: str = "") -> list[dict]:
    reports_dir = Path("docs/qa_reports")
    if not reports_dir.exists():
        return []
    files = sorted(reports_dir.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    result = []
    for f in files:
        tid = f.stem.replace("_qa_coverage", "")
        if q and q.lower() not in tid.lower():
            continue
        result.append({
            "id":               tid,
            "ticket_id":        tid,
            "parent_ticket_id": None,
            "provider":         "—",
            "jira_pushed":      False,
            "jira_posted_to":   None,
            "created_at":       datetime.fromtimestamp(f.stat().st_mtime),
            "duration_seconds": None,
            "input_tokens":     None,
            "output_tokens":    None,
            "cost_usd":         None,
        })
    return result
