import structlog
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from app.config import settings
from app.api.routes import router as api_router
from app.web.auth import get_session_user

log = structlog.get_logger()

app = FastAPI(
    title="AI QA Intelligence Agent",
    description="Organizational Knowledge-Aware QA Intelligence Platform",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Auth middleware — protects all web routes ─────────────────────────────────
_PUBLIC_PATHS = {"/login", "/logout", "/health", "/docs", "/openapi.json", "/redoc"}
_PUBLIC_PREFIXES = ("/webhooks/", "/qa/", "/static/")


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    if path in _PUBLIC_PATHS or any(path.startswith(p) for p in _PUBLIC_PREFIXES):
        return await call_next(request)
    token = request.cookies.get("qa_session", "")
    if not get_session_user(token):
        return RedirectResponse("/login", status_code=302)
    return await call_next(request)


# ── API routes (programmatic / CLI / webhook) ─────────────────────────────────
app.include_router(api_router)

# ── Web routes (HTML dashboard) ───────────────────────────────────────────────
from app.web.routes import auth, dashboard, tickets
from app.web.routes import settings as settings_routes
from app.web.routes import rag, jira_config

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(tickets.router, prefix="/tickets")
app.include_router(settings_routes.router, prefix="/settings")
app.include_router(rag.router, prefix="/rag")
app.include_router(jira_config.router, prefix="/jira")


@app.on_event("startup")
async def startup() -> None:
    log.info("qa_intelligence_agent.startup", env=settings.app_env, port=settings.app_port)
    from app.db.session import init_db
    await init_db()


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "version": "0.2.0"}


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.app_port, reload=True)
