import time
import traceback
import structlog
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from app.config import settings
from app.api.routes import router as api_router
from app.web.auth import get_session_user

log = structlog.get_logger()

app = FastAPI(
    title="AI QA Intelligence Agent",
    description="Organizational Knowledge-Aware QA Intelligence Platform",
    version="0.2.0",
    redirect_slashes=False,
)

# CORS: restrict to configured origins; fall back to localhost only
_DEFAULT_ORIGINS = ["http://localhost:8083", "http://127.0.0.1:8083"]
_cors_origins = (
    [o.strip() for o in settings.allowed_origins.split(",") if o.strip()]
    if settings.allowed_origins
    else _DEFAULT_ORIGINS
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type", "X-API-Key"],
)


# ── Request logging middleware ────────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    t0 = time.time()
    try:
        response = await call_next(request)
        log.info(
            "http.request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            ms=round((time.time() - t0) * 1000),
        )
        return response
    except Exception as exc:
        log.error(
            "http.unhandled_exception",
            method=request.method,
            path=request.url.path,
            error=str(exc),
            traceback=traceback.format_exc(),
        )
        return JSONResponse(status_code=500, content={"detail": str(exc)})


# ── Auth middleware ───────────────────────────────────────────────────────────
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


# ── Global exception handler ──────────────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    log.error(
        "unhandled_exception",
        path=request.url.path,
        error=str(exc),
        traceback=traceback.format_exc(),
    )
    return JSONResponse(status_code=500, content={"detail": str(exc)})


# ── Routes ────────────────────────────────────────────────────────────────────
app.include_router(api_router)

from app.web.routes import auth, dashboard, tickets
from app.web.routes import settings as settings_routes
from app.web.routes import rag, jira_config, qmetry as qmetry_routes

app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(tickets.router, prefix="/tickets")
app.include_router(settings_routes.router, prefix="/settings")
app.include_router(rag.router, prefix="/rag")
app.include_router(jira_config.router, prefix="/jira")
app.include_router(qmetry_routes.router, prefix="/qmetry")


# ── Startup ───────────────────────────────────────────────────────────────────
@app.on_event("startup")
async def startup() -> None:
    log.info("startup.begin", port=settings.app_port, env=settings.app_env)

    # ── Security warnings ─────────────────────────────────────────────────────
    if settings.admin_password == "admin":
        log.warning("security.weak_password",
                    msg="ADMIN_PASSWORD is set to the default 'admin' — change it in .env")
    if settings.secret_key == "change-me-in-production":
        log.warning("security.weak_secret_key",
                    msg="SECRET_KEY is using the default value — set a random key in .env")
    if not settings.anthropic_api_key:
        log.warning("security.no_llm_key",
                    msg="ANTHROPIC_API_KEY is not set — QA analysis will fail")

    # Database
    try:
        from app.db.session import init_db
        await init_db()
        log.info("startup.db", status="ok")
    except Exception as exc:
        log.error("startup.db", status="failed", error=str(exc))

    # Tier-2 credentials: seed from .env (once) then overlay onto `settings`.
    # Runs after init_db so the table exists, and before Qdrant/Redis probes
    # so they read the hydrated values.
    try:
        from app.qa_engine.credentials import hydrate_settings
        applied = await hydrate_settings()
        log.info("startup.credentials", status="ok", applied=applied)
    except Exception as exc:
        log.warning("startup.credentials", status="failed", error=str(exc))

    # Webhook-secret warning runs after hydration — it may live in the DB now.
    if not settings.jira_webhook_secret:
        log.warning("security.no_webhook_secret",
                    msg="JIRA_WEBHOOK_SECRET is not set — webhook endpoint accepts unsigned requests")

    # Qdrant
    try:
        from app.rag.qdrant_factory import make_qdrant_client
        client = make_qdrant_client()
        collections = await client.get_collections()
        await client.close()
        log.info("startup.qdrant", status="ok", collections=len(collections.collections))
    except Exception as exc:
        log.warning("startup.qdrant", status="unreachable", error=str(exc))

    # Redis
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.redis_url)
        await r.ping()
        await r.aclose()
        log.info("startup.redis", status="ok")
    except Exception as exc:
        log.warning("startup.redis", status="unreachable", error=str(exc))

    log.info("startup.complete", url=f"http://0.0.0.0:{settings.app_port}")


# ── Health ────────────────────────────────────────────────────────────────────
@app.get("/health")
async def health() -> dict:
    checks: dict = {"app": "ok"}

    try:
        from app.db.session import AsyncSessionLocal
        async with AsyncSessionLocal() as db:
            await db.execute(__import__("sqlalchemy").text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as exc:
        checks["postgres"] = f"error: {exc}"

    try:
        from app.rag.qdrant_factory import make_qdrant_client
        client = make_qdrant_client()
        await client.get_collections()
        await client.close()
        checks["qdrant"] = "ok"
    except Exception as exc:
        checks["qdrant"] = f"error: {exc}"

    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.redis_url)
        await r.ping()
        await r.aclose()
        checks["redis"] = "ok"
    except Exception as exc:
        checks["redis"] = f"error: {exc}"

    status = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": status, "checks": checks, "version": "0.2.0"}


if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.app_port, reload=True)
