"""
QMetry push routes.

POST /qmetry/push/{report_id}   — push all Approved test cases for a report
POST /qmetry/test               — verify QMetry API connectivity
"""
import structlog
from datetime import datetime
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

log = structlog.get_logger()
router = APIRouter()


@router.post("/push/{report_id}", response_class=JSONResponse)
async def push_to_qmetry(report_id: str) -> JSONResponse:
    """
    Batch-push all Approved unpushed test cases for a report to QMetry
    using the Automation Import API (JUnit XML upload).
    """
    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QAReport, QATestReview
        from app.qa_engine.formatter import _test_text
        from app.integrations.qmetry.test_cases import push_test_cases

        async with AsyncSessionLocal() as db:
            # ── Load report ───────────────────────────────────────────────────
            r = await db.execute(select(QAReport).where(QAReport.id == report_id))
            report = r.scalar_one_or_none()
            if not report:
                return JSONResponse({"success": False, "error": "Report not found"}, status_code=404)

            ticket_id    = report.ticket_id
            ticket_title = report.ticket_title or ticket_id

            # ── Determine folder to use ───────────────────────────────────────
            # Use ticket-specific folder if set; otherwise use parent "AI Generated"
            from app.config import settings as cfg
            folder_id   = report.qmetry_folder_id or cfg.qmetry_folder_id
            folder_name = report.qmetry_folder_name or "AI Generated"

            # ── Load approved, not-yet-pushed reviews ─────────────────────────
            rv_q = await db.execute(
                select(QATestReview).where(
                    QATestReview.report_id      == report_id,
                    QATestReview.status         == "approved",
                    QATestReview.qmetry_test_id == None,  # noqa: E711
                )
            )
            reviews = rv_q.scalars().all()

            if not reviews:
                return JSONResponse({
                    "success":       True,
                    "pushed":        0,
                    "folder_id":     folder_id,
                    "folder_name":   folder_name,
                    "message":       "No approved unpushed test cases found.",
                })

            # ── Build test case list for QMetry ───────────────────────────────
            tc_list = []
            for rv in reviews:
                text = rv.test_text
                if not text and report.report_json:
                    rj    = report.report_json
                    layer = rj.get(rv.layer) or {}
                    tests = layer.get(rv.category) or []
                    if rv.test_index < len(tests):
                        text = _test_text(tests[rv.test_index])
                tc_list.append({
                    "text":            text or f"{ticket_id} test case {rv.test_index}",
                    "layer":           rv.layer,
                    "category":        rv.category,
                    "maps_to_ac":      rv.maps_to_ac or [],
                    "automation_hint": rv.automation_hint or "",
                    "_review":         rv,
                })

            # ── Push to QMetry ────────────────────────────────────────────────
            result = await push_test_cases(
                ticket_id=ticket_id,
                ticket_title=ticket_title,
                test_cases=tc_list,
                folder_id=folder_id,
            )

            if result["success"]:
                now         = datetime.utcnow()
                tracking_id = result["tracking_id"]
                for tc in tc_list:
                    tc["_review"].qmetry_test_id   = tracking_id
                    tc["_review"].qmetry_pushed_at = now

                # If no ticket-specific folder set yet, record we used the parent
                if not report.qmetry_folder_id:
                    report.qmetry_folder_id   = folder_id
                    report.qmetry_folder_name = folder_name

                await db.commit()

        log.info("qmetry.push.complete", report=report_id,
                 pushed=len(reviews) if result["success"] else 0,
                 status=result["import_status"])

        return JSONResponse({
            "success":     result["success"],
            "pushed":      len(reviews) if result["success"] else 0,
            "failed":      0 if result["success"] else len(reviews),
            "folder_id":   folder_id,
            "folder_name": folder_name,
            "tracking_id": result["tracking_id"],
            "message":     result["message"],
        })

    except Exception as exc:
        log.error("qmetry.push.error", report=report_id, error=str(exc))
        return JSONResponse({"success": False, "error": str(exc)}, status_code=500)


@router.post("/folder/{report_id}", response_class=JSONResponse)
async def set_qmetry_folder(report_id: str, request: Request) -> JSONResponse:
    """
    Set (or update) the QMetry folder for a specific report.
    Called when user has manually created the ticket sub-folder in QMetry UI
    and wants future pushes to go into that folder.
    Body: {"folder_id": 12345, "folder_name": "BT-9557 [CT] ticket title"}
    """
    body       = await request.json()
    folder_id   = body.get("folder_id")
    folder_name = (body.get("folder_name") or "").strip()

    if not folder_id or not isinstance(folder_id, int):
        return JSONResponse({"success": False, "error": "folder_id must be an integer"}, status_code=400)

    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import QAReport

        async with AsyncSessionLocal() as db:
            r = await db.execute(select(QAReport).where(QAReport.id == report_id))
            report = r.scalar_one_or_none()
            if not report:
                return JSONResponse({"success": False, "error": "Report not found"}, status_code=404)
            report.qmetry_folder_id   = folder_id
            report.qmetry_folder_name = folder_name or f"Folder {folder_id}"
            await db.commit()

        log.info("qmetry.folder.set", report=report_id, folder_id=folder_id, folder_name=folder_name)
        return JSONResponse({"success": True, "folder_id": folder_id, "folder_name": folder_name})
    except Exception as exc:
        return JSONResponse({"success": False, "error": str(exc)}, status_code=500)


@router.post("/test", response_class=JSONResponse)
async def test_qmetry_connection() -> JSONResponse:
    """Quick connectivity check — validates the API key."""
    try:
        from app.integrations.qmetry.client import QMetryClient
        from app.config import settings
        client = QMetryClient()
        await client.ping()
        return JSONResponse({
            "ok":      True,
            "message": f"QMetry connected — project: {settings.qmetry_project_key}",
        })
    except Exception as exc:
        detail = str(exc)
        if hasattr(exc, "response") and exc.response is not None:
            try:
                detail = f"HTTP {exc.response.status_code}: {exc.response.text[:200]}"
            except Exception:
                pass
        return JSONResponse({"ok": False, "message": detail})
