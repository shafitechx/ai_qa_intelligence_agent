from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.agents.qa_agent import QAIntelligenceAgent

router = APIRouter()


class QARequest(BaseModel):
    ticket_id: str
    post_to_jira: bool = False   # set True to auto-post the report as a Jira comment


class QAResponse(BaseModel):
    ticket_id: str
    feature_summary: str
    impacted_modules: list[str]
    business_rules: list[str]
    functional_coverage: list[str]
    validation_coverage: list[str]
    ui_coverage: list[str]
    api_coverage: list[str]
    risk_areas: list[str]
    missing_validations: list[str]
    regression_recommendations: list[str]
    related_documentation: list[str]
    jira_comment_id: str = ""    # populated when post_to_jira=True


_agent = QAIntelligenceAgent()   # single instance — heavy objects live inside as singletons


@router.post("/analyze", response_model=QAResponse)
async def analyze_ticket(request: QARequest) -> QAResponse:
    """
    Phase 0.1: Accept a Jira ticket ID and return intelligent QA coverage.
    Set post_to_jira=true to also post the report back as a Jira comment.
    Claude is called exactly once per request inside QAIntelligenceEngine.generate().
    """
    try:
        result = await _agent.analyze(request.ticket_id, post_to_jira=request.post_to_jira)
        return QAResponse(ticket_id=request.ticket_id, **result)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
