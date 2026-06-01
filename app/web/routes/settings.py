from pathlib import Path

import httpx
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.web.flash import set_flash
from app.web.templates_config import render

router = APIRouter()
ENV_FILE = Path(".env")

_FIELDS = [
    # (env_key, label, section, is_secret, description)
    ("ANTHROPIC_API_KEY",  "Anthropic API Key",   "LLM",        True,  "claude-sonnet-4-6"),
    ("CLAUDE_MODEL",       "Claude Model",        "LLM",        False, ""),
    ("GROQ_API_KEY",       "Groq API Key",        "LLM",        True,  "llama-3.3-70b-versatile (free)"),
    ("GROQ_MODEL",         "Groq Model",          "LLM",        False, ""),
    ("JIRA_URL",           "Jira URL",            "Jira",       False, "https://your-org.atlassian.net"),
    ("JIRA_EMAIL",         "Jira Email",          "Jira",       False, ""),
    ("JIRA_API_TOKEN",     "Jira API Token",      "Jira",       True,  ""),
    ("JIRA_WEBHOOK_SECRET","Webhook Secret",      "Jira",       True,  ""),
    ("JIRA_TRIGGER_STATUSES","Trigger Statuses",  "Jira",       False, "Ready For QA,QA Review"),
    ("CONFLUENCE_URL",     "Confluence URL",      "Confluence", False, "https://your-org.atlassian.net/wiki"),
    ("CONFLUENCE_API_TOKEN","Confluence Token",   "Confluence", True,  "leave empty to reuse Jira token"),
    ("GITHUB_PAT",         "GitHub PAT",          "GitHub",     True,  "repo:read scope"),
    ("QDRANT_PATH",        "Qdrant Local Path",   "Qdrant",     False, "./qdrant_storage"),
    ("QDRANT_URL",         "Qdrant Server URL",   "Qdrant",     False, "http://localhost:6333"),
    ("POSTGRES_URL",       "PostgreSQL URL",      "Database",   True,  ""),
    ("REDIS_URL",          "Redis URL",           "Database",   False, ""),
    ("ADMIN_PASSWORD",     "Dashboard Password",  "App",        True,  ""),
    ("APP_PORT",           "App Port",            "App",        False, "8000"),
    ("LOG_LEVEL",          "Log Level",           "App",        False, "INFO"),
]


def _read_env() -> dict[str, str]:
    if not ENV_FILE.exists():
        return {}
    from dotenv import dotenv_values
    return dict(dotenv_values(str(ENV_FILE)))


def _mask(val: str) -> str:
    if not val or len(val) <= 8:
        return "•" * 8 if val else ""
    return val[:4] + "•" * (len(val) - 8) + val[-4:]


@router.get("", response_class=HTMLResponse)
async def settings_page(request: Request) -> HTMLResponse:
    env_vals = _read_env()
    sections: dict[str, list[dict]] = {}
    for key, label, section, is_secret, desc in _FIELDS:
        raw = env_vals.get(key, "")
        sections.setdefault(section, []).append({
            "key": key,
            "label": label,
            "value": raw,
            "display": _mask(raw) if (is_secret and raw) else raw,
            "is_secret": is_secret,
            "description": desc,
            "is_set": bool(raw),
        })
    return await render(request, "settings/index.html", {"sections": sections})


@router.post("/save")
async def save_settings(request: Request) -> RedirectResponse:
    form = await request.form()
    from dotenv import set_key
    ENV_FILE.touch(exist_ok=True)
    saved = 0
    for key, *_ in _FIELDS:
        val = form.get(key)
        if val is not None:
            set_key(str(ENV_FILE), key, str(val))
            saved += 1

    # Reload settings so changes take effect immediately
    import importlib
    import app.config as cfg_module
    importlib.reload(cfg_module)

    resp = RedirectResponse("/settings", status_code=302)
    set_flash(resp, f"Settings saved ({saved} values updated). Restart the server to apply all changes.", "success")
    return resp


# ── Connection test endpoints (JSON) ─────────────────────────────────────────

@router.post("/test/jira", response_class=JSONResponse)
async def test_jira() -> JSONResponse:
    try:
        from app.config import settings
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                f"{settings.jira_url}/rest/api/3/myself",
                auth=(settings.jira_email, settings.jira_api_token),
            )
        r.raise_for_status()
        data = r.json()
        return JSONResponse({"ok": True, "message": f"Connected as {data.get('displayName', 'unknown')}"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/test/confluence", response_class=JSONResponse)
async def test_confluence() -> JSONResponse:
    try:
        from app.config import settings
        token = settings.effective_confluence_token
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                f"{settings.confluence_url}/rest/api/space?limit=1",
                auth=(settings.jira_email, token),
            )
        r.raise_for_status()
        return JSONResponse({"ok": True, "message": "Confluence connection successful"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/test/github", response_class=JSONResponse)
async def test_github() -> JSONResponse:
    try:
        from app.config import settings
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                "https://api.github.com/user",
                headers={"Authorization": f"token {settings.github_pat}"},
            )
        r.raise_for_status()
        data = r.json()
        return JSONResponse({"ok": True, "message": f"GitHub connected as {data.get('login', 'unknown')}"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/test/groq", response_class=JSONResponse)
async def test_groq() -> JSONResponse:
    try:
        from app.config import settings
        from groq import AsyncGroq
        client = AsyncGroq(api_key=settings.groq_api_key)
        resp = await client.chat.completions.create(
            model=settings.groq_model,
            messages=[{"role": "user", "content": "ping"}],
            max_tokens=5,
        )
        return JSONResponse({"ok": True, "message": f"Groq connected — model: {settings.groq_model}"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/test/anthropic", response_class=JSONResponse)
async def test_anthropic() -> JSONResponse:
    try:
        from app.config import settings
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
        await client.messages.create(
            model=settings.claude_model,
            max_tokens=5,
            messages=[{"role": "user", "content": "ping"}],
        )
        return JSONResponse({"ok": True, "message": f"Anthropic connected — model: {settings.claude_model}"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


# ── QA System Prompt endpoints ────────────────────────────────────────────────

@router.get("/prompt", response_class=JSONResponse)
async def get_prompt() -> JSONResponse:
    from app.qa_engine.prompts import get_current_prompt, is_custom_prompt_active
    return JSONResponse({
        "prompt": get_current_prompt(),
        "is_custom": is_custom_prompt_active(),
    })


@router.post("/prompt", response_class=JSONResponse)
async def save_prompt(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        text = (body.get("prompt") or "").strip()
        if not text:
            return JSONResponse({"ok": False, "message": "Prompt cannot be empty."})
        from app.qa_engine.prompts import save_custom_prompt
        save_custom_prompt(text)
        return JSONResponse({"ok": True, "message": "Custom prompt saved. Active immediately."})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/prompt/reset", response_class=JSONResponse)
async def reset_prompt() -> JSONResponse:
    try:
        from app.qa_engine.prompts import reset_prompt_to_default, DEFAULT_SYSTEM_PROMPT
        reset_prompt_to_default()
        return JSONResponse({
            "ok": True,
            "message": "Reset to default prompt.",
            "prompt": DEFAULT_SYSTEM_PROMPT,
        })
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.get("/feedback", response_class=JSONResponse)
async def get_feedback_stats() -> JSONResponse:
    from app.qa_engine.feedback_learner import get_feedback_stats
    return JSONResponse(await get_feedback_stats())


@router.post("/test/qdrant", response_class=JSONResponse)
async def test_qdrant() -> JSONResponse:
    try:
        from app.config import settings
        if settings.qdrant_path:
            from pathlib import Path
            exists = Path(settings.qdrant_path).exists()
            return JSONResponse({
                "ok": True,
                "message": f"Local mode — path {'exists' if exists else 'will be created on first index'}",
            })
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(f"{settings.qdrant_url}/healthz")
        r.raise_for_status()
        return JSONResponse({"ok": True, "message": f"Qdrant server reachable at {settings.qdrant_url}"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})
