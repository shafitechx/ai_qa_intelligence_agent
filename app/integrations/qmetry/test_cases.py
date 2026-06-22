"""
Push approved test cases to QMetry via the Automation Import API.

Creates a Test Cycle + Test Cases in QMetry using JUnit XML upload.
Each test case from our review panel becomes a JUnit <testcase> element.
QMetry creates or reuses matching test cases and links them to the cycle.
"""
import xml.etree.ElementTree as ET
import structlog

from app.config import settings
from app.integrations.qmetry.client import QMetryClient

log = structlog.get_logger()


def _build_junit_xml(ticket_id: str, test_cases: list[dict]) -> bytes:
    """
    Build a JUnit XML file from a list of test case dicts.

    test_cases items:
        {"text": "Verify ...", "layer": "frontend", "category": "positive",
         "maps_to_ac": ["AC 1"], "automation_hint": "ui"}

    automationHierarchy=3 means:
        testsuite name  → Test Cycle summary (ignored, we pass it in fields)
        testcase name   → QMetry Test Case summary (each becomes a TC)
    """
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", name=f"{ticket_id} AI QA Coverage")

    for tc in test_cases:
        text      = tc.get("text", "")[:255]
        layer     = tc.get("layer", "")
        category  = tc.get("category", "")
        ac_refs   = ",".join(tc.get("maps_to_ac") or [])
        hint      = tc.get("automation_hint", "")

        # classname used as QMetry label context
        classname = f"{layer.title()}.{category.replace('_', ' ').title()}"
        if hint:
            classname += f".{hint.upper()}"

        elem = ET.SubElement(root.find("testsuite"), "testcase",
                             name=text, classname=classname)
        if ac_refs:
            # Store AC refs as a system-out comment for traceability
            sys_out = ET.SubElement(elem, "system-out")
            sys_out.text = f"Maps to: {ac_refs}"

    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


async def push_test_cases(
    ticket_id:    str,
    test_cases:   list[dict],
    ticket_title: str = "",
    folder_id:    int = 0,
) -> dict:
    """
    Upload approved test cases to QMetry as a JUnit XML import.

    Returns:
        {"success": bool, "tracking_id": str, "import_status": str, "message": str}

    Raises nothing — all exceptions are caught and returned in the dict.
    """
    client = QMetryClient()

    try:
        xml_bytes = _build_junit_xml(ticket_id, test_cases)

        # Test cycle: named as "BT-9557 - Full Ticket Title" for easy finding in QMetry
        short_title = ticket_title[:150].strip() if ticket_title else ""
        cycle_name  = f"{ticket_id} - {short_title}" if short_title else ticket_id

        # Resolve folder: use per-ticket folder if provided, else parent "AI Generated"
        effective_folder = folder_id or settings.qmetry_folder_id

        # Step 1 — request pre-signed S3 URL
        body: dict = {
            "format":              "junit",
            "matchTestSteps":      False,
            "automationHierarchy": 3,
            "fields": {
                "testCycle": {
                    "summary": cycle_name,
                },
                "testCase": {
                    "issueLinks": [ticket_id],
                    **({"folderId": effective_folder} if effective_folder else {}),
                },
            },
        }

        log.info("qmetry.request_body", ticket=ticket_id, cycle=cycle_name,
                 folder=effective_folder, body=str(body))
        upload_info  = await client.request_upload_url(body)
        s3_url       = upload_info["url"]
        tracking_id  = upload_info["trackingId"]
        log.info("qmetry.upload_url_obtained", ticket=ticket_id, tracking=tracking_id,
                 cycle=cycle_name, folder=effective_folder)

        # Step 2 — upload JUnit XML to S3
        await client.upload_to_s3(s3_url, xml_bytes)
        log.info("qmetry.xml_uploaded", ticket=ticket_id, bytes=len(xml_bytes))

        # Step 3 — poll until QMetry processes the file
        result = await client.track_import(tracking_id)
        status = result.get("importStatus", "UNKNOWN")
        log.info("qmetry.import_complete", ticket=ticket_id, status=status, tracking=tracking_id)

        return {
            "success":      status == "SUCCESS",
            "tracking_id":  tracking_id,
            "import_status": status,
            "message":      f"QMetry import {status.lower()} — trackingId: {tracking_id}",
        }

    except Exception as exc:
        detail = str(exc)
        if hasattr(exc, "response") and exc.response is not None:
            try:
                detail = f"HTTP {exc.response.status_code}: {exc.response.text[:300]}"
            except Exception:
                pass
        log.error("qmetry.push_failed", ticket=ticket_id, error=detail)
        return {
            "success":      False,
            "tracking_id":  "",
            "import_status": "ERROR",
            "message":      detail,
        }
