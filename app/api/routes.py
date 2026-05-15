from fastapi import APIRouter

from app.api.endpoints import qa, webhooks

router = APIRouter()
router.include_router(qa.router, prefix="/qa", tags=["QA Intelligence"])
router.include_router(webhooks.router, prefix="/webhooks", tags=["Webhooks"])
