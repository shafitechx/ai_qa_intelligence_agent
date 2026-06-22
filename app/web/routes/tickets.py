from datetime import datetime
from pathlib import Path

import structlog
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.web.flash import set_flash
from app.web.templates_config import render

log = structlog.get_logger()
router = APIRouter()

_VALID_LAYERS      = {"frontend", "backend"}
_VALID_CATEGORIES  = {"positive", "negative", "edge_cases"}
_VALID_STATUSES    = {"pending", "approved", "needs_clarification", "rejected"}
_VALID_HINTS       = {"api", "ui", "db", "manual"}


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
    except Exception as exc:
        log.warning("tickets.list.db_error", error=str(exc))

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
    except Exception as exc:
        log.warning("tickets.detail.db_error", report_id=report_id, error=str(exc))

    # Fallback: treat report_id as a ticket_id and load the .md file
    if not report:
        safe_id = Path(report_id).name  # strip any directory traversal components
        md_path = Path("docs/qa_reports") / f"{safe_id}_qa_coverage.md"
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


@router.post("/{report_id}/save")
async def save_report(request: Request, report_id: str) -> JSONResponse:
    """Save edited report markdown to the database (local only, no Jira)."""
    body      = await request.json()
    report_md = (body.get("report_md") or "").strip()
    if not report_md:
        return JSONResponse({"success": False, "error": "No content provided"}, status_code=400)

    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QAReport

        async with AsyncSessionLocal() as db:
            r   = await db.execute(select(QAReport).where(QAReport.id == report_id))
            row = r.scalar_one_or_none()
            if not row:
                return JSONResponse({"success": False, "error": "Report not found"}, status_code=404)
            row.report_md = report_md
            await db.commit()
    except Exception as exc:
        return JSONResponse({"success": False, "error": str(exc)}, status_code=500)

    return JSONResponse({"success": True})


@router.post("/{report_id}/push-to-jira")
async def push_report_to_jira(request: Request, report_id: str) -> JSONResponse:
    """Push the saved report to Jira. Always posts to User Story level."""
    # ── Load report from DB ───────────────────────────────────────────────
    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QAReport

        async with AsyncSessionLocal() as db:
            r   = await db.execute(select(QAReport).where(QAReport.id == report_id))
            row = r.scalar_one_or_none()
    except Exception as exc:
        return JSONResponse({"success": False, "error": str(exc)}, status_code=500)

    if not row:
        return JSONResponse({"success": False, "error": "Report not found"}, status_code=404)

    ticket_id = row.ticket_id

    # ── Resolve posting target ────────────────────────────────────────────
    target = row.jira_posted_to
    if not target:
        try:
            from app.integrations.jira.utils import fetch_ticket
            from app.agents.qa_agent import _resolve_post_target
            ticket_data = await fetch_ticket(ticket_id)
            target = _resolve_post_target(
                ticket_id,
                ticket_data.get("issue_type", ""),
                ticket_data.get("parent"),
            )
        except Exception as exc:
            return JSONResponse({"success": False, "error": f"Jira fetch failed: {exc}"}, status_code=500)

    if not target:
        return JSONResponse({
            "success": False,
            "error": "Cannot push: ticket is an Epic or a sub-task with no User Story parent.",
        }, status_code=400)

    # ── Push saved report to Jira ─────────────────────────────────────────
    try:
        from app.integrations.jira.utils import push_qa_report
        report_payload = row.report_json if row.report_json else (row.report_md or "")
        comment_id = await push_qa_report(ticket_id, report_payload, target_id=target)
    except Exception as exc:
        return JSONResponse({"success": False, "error": f"Jira push failed: {exc}"}, status_code=500)

    # ── Update DB ─────────────────────────────────────────────────────────
    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QAReport

        async with AsyncSessionLocal() as db:
            r2  = await db.execute(select(QAReport).where(QAReport.id == report_id))
            rep = r2.scalar_one_or_none()
            if rep:
                rep.jira_pushed     = True
                rep.jira_comment_id = comment_id
                rep.jira_posted_to  = target
                await db.commit()
    except Exception:
        pass

    return JSONResponse({"success": True, "posted_to": target, "comment_id": comment_id})


@router.get("/{report_id}/review")
async def get_review(report_id: str) -> JSONResponse:
    """Return all review decisions for a report."""
    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QATestReview

        async with AsyncSessionLocal() as db:
            r = await db.execute(
                select(QATestReview).where(QATestReview.report_id == report_id)
            )
            rows = r.scalars().all()
            return JSONResponse({
                "reviews": [
                    {
                        "layer":               row.layer,
                        "category":            row.category,
                        "test_index":          row.test_index,
                        "status":              row.status,
                        "automation_candidate": row.automation_candidate,
                        "automation_hint":     row.automation_hint,
                        "clarification_note":  row.clarification_note,
                        "maps_to_ac":          row.maps_to_ac or [],
                        "qmetry_test_id":      row.qmetry_test_id,
                        "qmetry_pushed_at":    row.qmetry_pushed_at.isoformat() if row.qmetry_pushed_at else None,
                    }
                    for row in rows
                ]
            })
    except Exception as exc:
        log.warning("tickets.review.get_error", report_id=report_id, error=str(exc))
        return JSONResponse({"reviews": []})


@router.post("/{report_id}/review")
async def save_review(request: Request, report_id: str) -> JSONResponse:
    """Upsert a review decision for a single test case."""
    from app.web.auth import get_session_user
    body       = await request.json()
    layer      = (body.get("layer") or "").strip()
    category   = (body.get("category") or "").strip()
    test_index = body.get("test_index")
    test_text  = (body.get("test_text") or "").strip()
    status     = (body.get("status") or "pending").strip()
    auto_cand  = bool(body.get("automation_candidate", False))
    auto_hint  = (body.get("automation_hint") or "").strip()
    note       = (body.get("clarification_note") or "").strip()
    maps_to_ac = body.get("maps_to_ac") or []

    if (
        layer not in _VALID_LAYERS
        or category not in _VALID_CATEGORIES
        or test_index is None
        or not isinstance(test_index, int)
        or status not in _VALID_STATUSES
    ):
        return JSONResponse({"success": False, "error": "Invalid payload"}, status_code=400)

    if auto_hint and auto_hint not in _VALID_HINTS:
        auto_hint = ""

    token       = request.cookies.get("qa_session", "")
    reviewer    = get_session_user(token) or "admin"

    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QATestReview
        from datetime import datetime

        async with AsyncSessionLocal() as db:
            r = await db.execute(
                select(QATestReview).where(
                    QATestReview.report_id == report_id,
                    QATestReview.layer     == layer,
                    QATestReview.category  == category,
                    QATestReview.test_index == test_index,
                )
            )
            existing = r.scalar_one_or_none()
            if existing:
                existing.status               = status
                existing.test_text            = test_text or existing.test_text
                existing.automation_candidate = auto_cand
                existing.automation_hint      = auto_hint
                existing.clarification_note   = note or None
                existing.maps_to_ac           = maps_to_ac or existing.maps_to_ac
                existing.reviewed_by          = reviewer
                existing.reviewed_at          = datetime.utcnow()
            else:
                db.add(QATestReview(
                    report_id             = report_id,
                    layer                 = layer,
                    category              = category,
                    test_index            = test_index,
                    test_text             = test_text,
                    maps_to_ac            = maps_to_ac,
                    status                = status,
                    automation_candidate  = auto_cand,
                    automation_hint       = auto_hint,
                    clarification_note    = note or None,
                    reviewed_by           = reviewer,
                    reviewed_at           = datetime.utcnow(),
                ))
            await db.commit()
        return JSONResponse({"success": True})
    except Exception as exc:
        log.warning("tickets.review.save_error", report_id=report_id, error=str(exc))
        return JSONResponse({"success": False, "error": str(exc)}, status_code=500)


@router.post("/{report_id}/review/bulk")
async def bulk_approve(request: Request, report_id: str) -> JSONResponse:
    """Approve all pending test cases in a report at once."""
    from app.web.auth import get_session_user
    token    = request.cookies.get("qa_session", "")
    reviewer = get_session_user(token) or "admin"

    try:
        from sqlalchemy import select, update
        from app.db.session import AsyncSessionLocal
        from app.db.models import QATestReview, QAReport
        from app.qa_engine.formatter import _test_text as extract_text
        from datetime import datetime

        async with AsyncSessionLocal() as db:
            # Load the report to get all test cases
            r = await db.execute(select(QAReport).where(QAReport.id == report_id))
            report = r.scalar_one_or_none()
            if not report or not report.report_json:
                return JSONResponse({"success": False, "error": "Report not found"}, status_code=404)

            rj  = report.report_json
            now = datetime.utcnow()
            added = 0

            for layer_key in ("frontend", "backend"):
                layer = rj.get(layer_key) or {}
                for cat_key in ("positive", "negative", "edge_cases"):
                    tests = layer.get(cat_key) or []
                    for idx, test in enumerate(tests):
                        # Skip if already reviewed
                        chk = await db.execute(
                            select(QATestReview).where(
                                QATestReview.report_id  == report_id,
                                QATestReview.layer      == layer_key,
                                QATestReview.category   == cat_key,
                                QATestReview.test_index == idx,
                            )
                        )
                        if chk.scalar_one_or_none():
                            continue
                        t_text   = extract_text(test)
                        ac_list  = test.get("maps_to_ac", []) if isinstance(test, dict) else []
                        hint     = test.get("automation_hint", "") if isinstance(test, dict) else ""
                        db.add(QATestReview(
                            report_id            = report_id,
                            layer                = layer_key,
                            category             = cat_key,
                            test_index           = idx,
                            test_text            = t_text,
                            maps_to_ac           = ac_list,
                            status               = "approved",
                            automation_candidate = hint in ("api", "ui", "db"),
                            automation_hint      = hint,
                            reviewed_by          = reviewer,
                            reviewed_at          = now,
                        ))
                        added += 1

            await db.commit()
        return JSONResponse({"success": True, "approved": added})
    except Exception as exc:
        log.warning("tickets.review.bulk_error", report_id=report_id, error=str(exc))
        return JSONResponse({"success": False, "error": str(exc)}, status_code=500)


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
        d["report_md"]                  = row.report_md or ""
        d["report_json"]                = row.report_json or {}
        d["acceptance_criteria_parsed"] = row.acceptance_criteria_parsed or []
        d["unleash_flags"]              = row.unleash_flags or []
    d["ticket_title"]       = row.ticket_title or ""
    d["qmetry_folder_id"]   = row.qmetry_folder_id
    d["qmetry_folder_name"] = row.qmetry_folder_name or ""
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
