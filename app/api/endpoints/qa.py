from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict

from app.agents.qa_agent import QAIntelligenceAgent

router = APIRouter()


class QARequest(BaseModel):
    ticket_id: str
    post_to_jira: bool = False


class TestLayer(BaseModel):
    positive: list[str] = []
    negative: list[str] = []
    edge_cases: list[str] = []


class QAResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ticket_id: str
    frontend: TestLayer = TestLayer()
    backend: TestLayer = TestLayer()
    risk_areas: list[str] = []
    coverage_gaps: list[str] = []
    regression_impact: list[str] = []
    jira_comment_id: str = ""
    jira_comment_posted_to: str | None = None


_agent = QAIntelligenceAgent()


@router.post("/analyze", response_model=QAResponse)
async def analyze_ticket(
    request: QARequest,
    x_api_key: str | None = Header(default=None),
) -> QAResponse:
    """
    Accept a Jira ticket ID and return AI-generated QA coverage.
    Set post_to_jira=true to also post the report as a Jira comment.
    If QA_API_KEY is configured, the X-API-Key header is required.
    """
    from app.config import settings
    if settings.qa_api_key and x_api_key != settings.qa_api_key:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")
    try:
        result = await _agent.analyze(request.ticket_id, post_to_jira=request.post_to_jira)
        return QAResponse(ticket_id=request.ticket_id, **result)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Analysis failed. Check server logs.") from exc
