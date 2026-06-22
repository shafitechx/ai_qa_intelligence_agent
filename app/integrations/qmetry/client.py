"""
QMetry Cloud — Automation Import API client.

Flow for creating test cases:
  Step 1: POST /rest/api/automation/importresult  → get pre-signed S3 URL + trackingId
  Step 2: PUT {s3_url} with JUnit XML content     → upload the test file
  Step 3: GET /rest/api/automation/importresult/track?trackingId={id}  → poll until SUCCESS

Auth: apiKey header (from QMetry → Automation & CI/CD → Settings → Generate)
"""
import asyncio
import httpx
import structlog

from app.config import settings

log = structlog.get_logger()

QMETRY_BASE     = "https://qtmcloud.qmetry.com"
IMPORT_ENDPOINT = "/rest/api/automation/importresult"
TRACK_ENDPOINT  = "/rest/api/automation/importresult/track"


class QMetryClient:

    def __init__(self) -> None:
        self._headers = {
            "apiKey":       settings.qmetry_api_key,
            "Content-Type": "application/json",
        }

    async def request_upload_url(self, body: dict) -> dict:
        """Step 1 — request a pre-signed S3 upload URL. Returns {url, trackingId}."""
        import json as _json
        url = f"{QMETRY_BASE}{IMPORT_ENDPOINT}"
        log.info("qmetry.step1.request", url=url, body=_json.dumps(body))
        async with httpx.AsyncClient(timeout=20) as c:
            r = await c.post(url, json=body, headers=self._headers)
            log.info("qmetry.step1.response", status=r.status_code, body=r.text[:500])
            r.raise_for_status()
            return r.json()

    async def upload_to_s3(self, s3_url: str, xml_bytes: bytes) -> None:
        """Step 2 — PUT the JUnit XML to the pre-signed S3 URL."""
        log.info("qmetry.step2.upload", bytes=len(xml_bytes), xml_preview=xml_bytes[:200].decode("utf-8", errors="replace"))
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.put(s3_url, content=xml_bytes, headers={"Content-Type": "multipart/form-data"})
            log.info("qmetry.step2.response", status=r.status_code, body=r.text[:200] if r.status_code != 200 else "OK")
            r.raise_for_status()

    async def track_import(self, tracking_id: str, max_polls: int = 12, delay: float = 3.0) -> dict:
        """Step 3 — poll until importStatus is SUCCESS or FAILED."""
        url = f"{QMETRY_BASE}{TRACK_ENDPOINT}"
        async with httpx.AsyncClient(timeout=15) as c:
            for attempt in range(max_polls):
                await asyncio.sleep(delay)
                r = await c.get(url, headers=self._headers, params={"trackingId": tracking_id})
                data = r.json()
                status = data.get("importStatus", "")
                log.info("qmetry.step3.track", attempt=attempt + 1, tracking_id=tracking_id,
                         status=status, process_status=data.get("processStatus", ""),
                         detail=data.get("detailedMessage", ""))
                if status in ("SUCCESS", "FAILED"):
                    return data
        log.warning("qmetry.step3.timeout", tracking_id=tracking_id)
        return {"importStatus": "TIMEOUT", "trackingId": tracking_id}

    async def ping(self) -> dict:
        """Connectivity check — request upload URL with minimal body."""
        return await self.request_upload_url({
            "format": "junit",
            "matchTestSteps": False,
            "automationHierarchy": 3,
            "fields": {"testCycle": {"summary": "ping-test"}},
        })
